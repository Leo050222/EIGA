from __future__ import annotations

import http.client
import json
import os
import socket
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
import faiss
from bson import ObjectId
from pymongo import MongoClient


@dataclass(frozen=True)
class RetrieverConfig:
	index_path: Path
	meta_path: Path
	mongo_uri: str
	mongo_db: str
	mongo_collection: str
	embed_host: str
	embed_port: int
	embed_path: str
	embed_model: str
	embed_api_key: str | None
	http_timeout_seconds: float
	max_retries: int
	retry_backoff_base_seconds: float
	hnsw_ef_search: int | None


def _default_repo_root() -> Path:
	# .../tc/embedding/retieve.py -> repo root is .../tc
	return Path(__file__).resolve().parents[1]


def load_config(
	index_path: str | os.PathLike[str] | None = None,
	meta_path: str | os.PathLike[str] | None = None,
) -> RetrieverConfig:
	repo_root = _default_repo_root()

	index_p = Path(index_path) if index_path else repo_root / "tc_images_hnsw_cosine_d3072.index"
	meta_p = Path(meta_path) if meta_path else repo_root / "tc_images_metadata.jsonl"

	embed_api_key = "sk-jsLJQv8d6emYkwMdlB9eghVO9R8QgSZldW5GMoPmY6SA5ohc"
	if embed_api_key is not None and embed_api_key.strip() == "":
		embed_api_key = None

	hnsw_ef_search_env = os.getenv("FAISS_HNSW_EF_SEARCH")
	hnsw_ef_search = int(hnsw_ef_search_env) if hnsw_ef_search_env else None

	return RetrieverConfig(
		index_path=index_p,
		meta_path=meta_p,
		mongo_uri=os.getenv("MONGODB_URI", "mongodb://localhost:27017/"),
		mongo_db=os.getenv("MONGO_DB", "tc"),
		mongo_collection=os.getenv("MONGO_COLLECTION", "images"),
		embed_host=os.getenv("EMBEDDING_HOST", "152.53.208.62"),
		embed_port=int(os.getenv("EMBEDDING_PORT", "9000")),
		embed_path=os.getenv("EMBEDDING_PATH", "/v1/embeddings"),
		embed_model=os.getenv("EMBEDDING_MODEL", "text-embedding-3-large"),
		embed_api_key=embed_api_key,
		http_timeout_seconds=float(os.getenv("EMBEDDING_HTTP_TIMEOUT", "300")),
		max_retries=int(os.getenv("EMBEDDING_MAX_RETRIES", "6")),
		retry_backoff_base_seconds=float(os.getenv("EMBEDDING_RETRY_BACKOFF", "2")),
		hnsw_ef_search=hnsw_ef_search,
	)


def _l2_normalize(x: np.ndarray) -> np.ndarray:
	if x.ndim == 1:
		x = x.reshape(1, -1)
	norms = np.linalg.norm(x, axis=1, keepdims=True)
	norms[norms == 0] = 1.0
	return x / norms


def _embed_texts(cfg: RetrieverConfig, texts: list[str]) -> list[list[float]]:
	payload = json.dumps(
		{
			"input": texts,
			"model": cfg.embed_model,
			"encoding_format": "float",
		}
	)

	headers = {"Content-Type": "application/json"}
	if cfg.embed_api_key:
		headers["Authorization"] = f"Bearer {cfg.embed_api_key}"

	last_exc: Exception | None = None
	for attempt in range(cfg.max_retries + 1):
		conn: http.client.HTTPConnection | None = None
		try:
			conn = http.client.HTTPConnection(cfg.embed_host, cfg.embed_port, timeout=cfg.http_timeout_seconds)
			conn.request("POST", cfg.embed_path, payload, headers)
			res = conn.getresponse()
			raw = res.read()

			try:
				body = json.loads(raw.decode("utf-8"))
			except Exception as exc:
				raise RuntimeError(
					f"Non-JSON response (status={res.status}): {raw[:200]!r}"
				) from exc

			if res.status >= 400 or "data" not in body:
				raise RuntimeError(f"Embedding API error (status={res.status}): {body}")

			data_sorted = sorted(body["data"], key=lambda item: item.get("index", 0))
			embeddings = [item["embedding"] for item in data_sorted]
			if len(embeddings) != len(texts):
				raise RuntimeError(
					f"Embedding count mismatch: got {len(embeddings)} for {len(texts)} inputs"
				)
			return embeddings
		except (
			TimeoutError,
			socket.timeout,
			ConnectionError,
			OSError,
			http.client.RemoteDisconnected,
			http.client.CannotSendRequest,
			http.client.ResponseNotReady,
		) as exc:
			last_exc = exc
			if attempt >= cfg.max_retries:
				break
			sleep_seconds = cfg.retry_backoff_base_seconds * (2**attempt)
			time.sleep(sleep_seconds)
		finally:
			if conn is not None:
				try:
					conn.close()
				except Exception:
					pass

	raise TimeoutError(
		f"Embedding request failed after {cfg.max_retries + 1} attempts (timeout={cfg.http_timeout_seconds}s). "
		f"Last error: {last_exc}"
	)


def _load_faiss_id_to_mongo_id(meta_path: Path) -> dict[int, ObjectId]:
	mapping: dict[int, ObjectId] = {}
	with meta_path.open("r", encoding="utf-8") as f:
		for line in f:
			line = line.strip()
			if not line:
				continue
			obj = json.loads(line)
			faiss_id = obj.get("faiss_id")
			mongo_id = obj.get("mongo_id")
			if faiss_id is None or mongo_id is None:
				continue
			try:
				mapping[int(faiss_id)] = ObjectId(str(mongo_id))
			except Exception:
				continue
	return mapping


def _maybe_set_hnsw_ef_search(index: faiss.Index, ef_search: int | None) -> None:
	if ef_search is None:
		return

	base = index
	# Unwrap IndexIDMap2 -> underlying HNSW
	for _ in range(4):
		inner = getattr(base, "index", None)
		if inner is None:
			break
		base = inner

	hnsw = getattr(base, "hnsw", None)
	if hnsw is not None:
		try:
			hnsw.efSearch = int(ef_search)
		except Exception:
			pass


class FaissMongoRetriever:
	def __init__(self, cfg: RetrieverConfig):
		self._cfg = cfg

		if not cfg.index_path.exists():
			raise FileNotFoundError(f"FAISS index not found: {cfg.index_path}")
		if not cfg.meta_path.exists():
			raise FileNotFoundError(f"Metadata jsonl not found: {cfg.meta_path}")

		self._index = faiss.read_index(str(cfg.index_path))
		_maybe_set_hnsw_ef_search(self._index, cfg.hnsw_ef_search)

		self._faiss_to_mongo = _load_faiss_id_to_mongo_id(cfg.meta_path)
		self._mongo = MongoClient(cfg.mongo_uri)
		self._col = self._mongo[cfg.mongo_db][cfg.mongo_collection]

		# Infer dimension from index when possible
		self._dim = getattr(self._index, "d", None)

	@property
	def dim(self) -> int | None:
		return self._dim

	def _query_to_vector(self, query: str | Sequence[float] | np.ndarray) -> np.ndarray:
		if isinstance(query, str):
			vec = _embed_texts(self._cfg, [query])[0]
			x = np.asarray(vec, dtype=np.float32)
		else:
			x = np.asarray(query, dtype=np.float32)

		if x.ndim != 1:
			x = x.reshape(-1)

		if self._dim is not None and x.shape[0] != int(self._dim):
			raise ValueError(f"Query vector dim mismatch: got {x.shape[0]}, expected {self._dim}")

		x = _l2_normalize(x)[0].astype(np.float32)
		return x

	def retrieve_urls(self, query: str | Sequence[float] | np.ndarray, topk: int = 10) -> list[str]:
		if topk <= 0:
			return []

		q = self._query_to_vector(query)

		# Oversample so missing mongo/src doesn't shrink output too much.
		search_k = max(topk, min(topk * 5, topk + 200))
		scores, ids = self._index.search(q.reshape(1, -1), int(search_k))

		id_list = [int(i) for i in ids[0].tolist() if int(i) >= 0]
		if not id_list:
			return []

		# Map to mongo ObjectIds preserving rank order
		ranked_mongo_ids: list[ObjectId] = []
		seen: set[ObjectId] = set()
		for faiss_id in id_list:
			mongo_id = self._faiss_to_mongo.get(faiss_id)
			if mongo_id is None or mongo_id in seen:
				continue
			ranked_mongo_ids.append(mongo_id)
			seen.add(mongo_id)
			if len(ranked_mongo_ids) >= search_k:
				break

		if not ranked_mongo_ids:
			return []

		docs = self._col.find(
			{"_id": {"$in": ranked_mongo_ids}},
			{"src": 1},
		)

		mongo_to_src: dict[ObjectId, str] = {}
		for doc in docs:
			src = doc.get("src")
			if isinstance(src, str) and src:
				mongo_to_src[doc["_id"]] = src
			elif isinstance(src, list) and src:
				# If src is a list, pick the first usable string
				for item in src:
					if isinstance(item, str) and item:
						mongo_to_src[doc["_id"]] = item
						break

		out: list[str] = []
		for mongo_id in ranked_mongo_ids:
			src = mongo_to_src.get(mongo_id)
			if not src:
				continue
			out.append(src)
			if len(out) >= topk:
				break

		return out


_DEFAULT_RETRIEVER: FaissMongoRetriever | None = None


def get_default_retriever() -> FaissMongoRetriever:
	global _DEFAULT_RETRIEVER
	if _DEFAULT_RETRIEVER is None:
		_DEFAULT_RETRIEVER = FaissMongoRetriever(load_config())
	return _DEFAULT_RETRIEVER


def retrieve_urls(query: str | Sequence[float] | np.ndarray, topk: int = 10) -> list[str]:
	"""Convenience wrapper: uses default config + singleton retriever."""
	return get_default_retriever().retrieve_urls(query=query, topk=topk)


if __name__ == "__main__":
	import argparse

	parser = argparse.ArgumentParser(description="Retrieve top-k src URLs from FAISS + MongoDB")
	parser.add_argument("query", type=str, help="Text query to embed and search")
	parser.add_argument("--topk", type=int, default=10)
	parser.add_argument("--index", type=str, default=None)
	parser.add_argument("--meta", type=str, default=None)
	args = parser.parse_args()

	retriever = FaissMongoRetriever(load_config(index_path=args.index, meta_path=args.meta))
	urls = retriever.retrieve_urls(args.query, topk=args.topk)
	print(json.dumps(urls, ensure_ascii=False, indent=2))
