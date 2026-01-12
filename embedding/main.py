import http.client
import json
import os
import socket
import time

import pymongo
from tqdm import tqdm


HOST = os.getenv("EMBEDDING_HOST", "152.53.208.62")
PORT = int(os.getenv("EMBEDDING_PORT", "9000"))
PATH = os.getenv("EMBEDDING_PATH", "/v1/embeddings")
MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-large")
API_KEY = r"sk-jsLJQv8d6emYkwMdlB9eghVO9R8QgSZldW5GMoPmY6SA5ohc"
BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", "32"))
HTTP_TIMEOUT_SECONDS = float(os.getenv("EMBEDDING_HTTP_TIMEOUT", "300"))
MAX_RETRIES = int(os.getenv("EMBEDDING_MAX_RETRIES", "6"))
RETRY_BACKOFF_BASE_SECONDS = float(os.getenv("EMBEDDING_RETRY_BACKOFF", "2"))

MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017/")
MONGO_DB = os.getenv("MONGO_DB", "tc")
MONGO_COLLECTION = os.getenv("MONGO_COLLECTION", "images")


def embed_batch(texts: list[str]) -> list[list[float]]:
    payload = json.dumps(
        {
            "input": texts,
            "model": MODEL,
            "encoding_format": "float",
        }
    )

    headers = {"Content-Type": "application/json"}
    if API_KEY:
        headers["Authorization"] = f"Bearer {API_KEY}"

    last_exc: Exception | None = None
    for attempt in range(MAX_RETRIES + 1):
        conn: http.client.HTTPConnection | None = None
        try:
            conn = http.client.HTTPConnection(HOST, PORT, timeout=HTTP_TIMEOUT_SECONDS)
            conn.request("POST", PATH, payload, headers)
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
            if attempt >= MAX_RETRIES:
                break
            sleep_seconds = RETRY_BACKOFF_BASE_SECONDS * (2**attempt)
            print(
                f"[embedding] request failed (attempt {attempt + 1}/{MAX_RETRIES + 1}): {exc}; "
                f"sleep {sleep_seconds:.1f}s and retry"
            )
            time.sleep(sleep_seconds)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    raise TimeoutError(
        f"Embedding request failed after {MAX_RETRIES + 1} attempts (timeout={HTTP_TIMEOUT_SECONDS}s). "
        f"Last error: {last_exc}"
    )


def doc_to_text(doc: dict) -> str:
    tags = doc.get("tags", [])
    entity = doc.get("entity", "")
    color = doc.get("color", "")
    shape = doc.get("shape", "")
    return f"{entity} ({color}, {shape}, {', '.join(tags)})"


def main() -> None:
    mongo_client = pymongo.MongoClient(MONGODB_URI)
    collection = mongo_client[MONGO_DB][MONGO_COLLECTION]

    total = collection.count_documents({})
    cursor = collection.find({})

    pending_docs: list[dict] = []
    pending_texts: list[str] = []

    for doc in tqdm(cursor, total=total):
        if doc.get("embedding"):
            continue

        pending_docs.append(doc)
        pending_texts.append(doc_to_text(doc))

        if len(pending_docs) < BATCH_SIZE:
            continue

        embeddings = embed_batch(pending_texts)
        for doc_item, embedding in zip(pending_docs, embeddings):
            collection.update_one({"_id": doc_item["_id"]}, {"$set": {"embedding": embedding}})

        pending_docs.clear()
        pending_texts.clear()

    if pending_docs:
        embeddings = embed_batch(pending_texts)
        for doc_item, embedding in zip(pending_docs, embeddings):
            collection.update_one({"_id": doc_item["_id"]}, {"$set": {"embedding": embedding}})


if __name__ == "__main__":
    main()
import http.client
import json
import os
import socket
import time

import pymongo
from tqdm import tqdm

client = pymongo.MongoClient("mongodb://localhost:27017/")
db = client["tc"]
collection = db["images"]

HOST = os.getenv("EMBEDDING_HOST", "152.53.208.62")
PORT = int(os.getenv("EMBEDDING_PORT", "9000"))
PATH = os.getenv("EMBEDDING_PATH", "/v1/embeddings")
MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-large")
API_KEY = "sk-jsLJQv8d6emYkwMdlB9eghVO9R8QgSZldW5GMoPmY6SA5ohc"
BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", "32"))
HTTP_TIMEOUT_SECONDS = float(os.getenv("EMBEDDING_HTTP_TIMEOUT", "300"))
MAX_RETRIES = int(os.getenv("EMBEDDING_MAX_RETRIES", "6"))
RETRY_BACKOFF_BASE_SECONDS = float(os.getenv("EMBEDDING_RETRY_BACKOFF", "2"))

def embed_batch(texts: list[str]) -> list[list[float]]:
    payload = json.dumps(
        {
            "input": texts,
            "model": MODEL,
            "encoding_format": "float",
        }
    )

    headers = {"Content-Type": "application/json"}
    if API_KEY:
        headers["Authorization"] = f"Bearer {API_KEY}"

    last_exc: Exception | None = None
    for attempt in range(MAX_RETRIES + 1):
        conn: http.client.HTTPConnection | None = None
        try:
            conn = http.client.HTTPConnection(HOST, PORT, timeout=HTTP_TIMEOUT_SECONDS)
            conn.request("POST", PATH, payload, headers)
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
            if attempt >= MAX_RETRIES:
                break
            sleep_seconds = RETRY_BACKOFF_BASE_SECONDS * (2**attempt)
            print(
                f"[embedding] request failed (attempt {attempt + 1}/{MAX_RETRIES + 1}): {exc}; "
                f"sleep {sleep_seconds:.1f}s and retry"
            )
            time.sleep(sleep_seconds)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    raise TimeoutError(
        f"Embedding request failed after {MAX_RETRIES + 1} attempts (timeout={HTTP_TIMEOUT_SECONDS}s). "
        f"Last error: {last_exc}"
    )
    
total = collection.count_documents({})
cursor = collection.find({})

pending_docs: list[dict] = []
pending_texts: list[str] = []

def doc_to_text(docs: dict) -> str:
    tags = docs.get("tags", [])
    entity = docs.get("entity", "")
    color = docs.get("color", "")
    shape = docs.get("shape", "")
    return f"{entity} ({color}, {shape}, {', '.join(tags)})"


for docs in tqdm(cursor, total=total):
    if docs.get("embedding"):
        continue

    pending_docs.append(docs)
    pending_texts.append(doc_to_text(docs))

    if len(pending_docs) < BATCH_SIZE:
        continue

    embeddings = embed_batch(pending_texts)
    for docs_item, embedding in zip(pending_docs, embeddings):
        collection.update_one({"_id": docs_item["_id"]}, {"$set": {"embedding": embedding}})

    pending_docs.clear()
    pending_texts.clear()

if pending_docs:
    embeddings = embed_batch(pending_texts)
    for docs_item, embedding in zip(pending_docs, embeddings):
        collection.update_one({"_id": docs_item["_id"]}, {"$set": {"embedding": embedding}})
    