import os, json, time
import numpy as np
import faiss
from pymongo import MongoClient

# ====== 配置 ======
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
DB_NAME = "tc"
COLL_NAME = "images"
EMBED_FIELD = "embedding"

D = 3072
BATCH_SIZE = 1000

INDEX_PATH = "tc_images_hnsw_cosine_d3072.index"
META_PATH = "tc_images_metadata.jsonl"

# HNSW 参数
HNSW_M = 32
EF_CONSTRUCTION = 200

# ====== 工具函数 ======
def l2_normalize(x: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(x, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return x / norms

# ====== 连接 Mongo ======
print("🔌 Connecting to MongoDB...")
client = MongoClient(MONGO_URI)
col = client[DB_NAME][COLL_NAME]
total_docs = col.count_documents({EMBED_FIELD: {"$exists": True}})
print(f"📦 Documents with embedding: {total_docs}")

# ====== 建 FAISS index ======
print("🧠 Building FAISS HNSW index...")
base = faiss.IndexHNSWFlat(D, HNSW_M, faiss.METRIC_INNER_PRODUCT)
base.hnsw.efConstruction = EF_CONSTRUCTION
index = faiss.IndexIDMap2(base)

# ====== 扫 Mongo 写入 ======
cursor = col.find(
    {EMBED_FIELD: {"$exists": True}},
    {
        "_id": 1,
        "color": 1,
        "entity": 1,
        "shape": 1,
        "icon_url": 1,
        "src": 1,
        "tags": 1,
        EMBED_FIELD: 1,
    }
)

start_time = time.time()

next_id = 0
processed = 0
skipped = 0
batch_no = 0

batch_vecs, batch_ids = [], []

print("🚀 Start indexing...\n")

with open(META_PATH, "w", encoding="utf-8") as fmeta:
    for doc in cursor:
        emb = doc.get(EMBED_FIELD)
        if emb is None or len(emb) != D:
            skipped += 1
            continue

        faiss_id = next_id
        next_id += 1

        batch_vecs.append(emb)
        batch_ids.append(faiss_id)

        meta = {
            "faiss_id": faiss_id,
            "mongo_id": str(doc["_id"]),
            "color": doc.get("color"),
            "entity": doc.get("entity"),
            "shape": doc.get("shape"),
            "icon_url": doc.get("icon_url"),
            "src": doc.get("src"),
            "tags": doc.get("tags", []),
        }
        fmeta.write(json.dumps(meta, ensure_ascii=False) + "\n")

        processed += 1

        if len(batch_vecs) >= BATCH_SIZE:
            batch_no += 1
            x = np.asarray(batch_vecs, dtype=np.float32)
            x = l2_normalize(x)
            ids = np.asarray(batch_ids, dtype=np.int64)
            index.add_with_ids(x, ids)

            elapsed = time.time() - start_time
            speed = processed / elapsed if elapsed > 0 else 0

            print(
                f"✅ Batch {batch_no:03d} | "
                f"indexed: {processed}/{total_docs} | "
                f"skipped: {skipped} | "
                f"elapsed: {elapsed:.1f}s | "
                f"speed: {speed:.1f} vec/s"
            )

            batch_vecs.clear()
            batch_ids.clear()

# 最后一批
if batch_vecs:
    batch_no += 1
    x = np.asarray(batch_vecs, dtype=np.float32)
    x = l2_normalize(x)
    ids = np.asarray(batch_ids, dtype=np.int64)
    index.add_with_ids(x, ids)

    elapsed = time.time() - start_time
    speed = processed / elapsed if elapsed > 0 else 0
    print(
        f"✅ Batch {batch_no:03d} (final) | "
        f"indexed: {processed}/{total_docs} | "
        f"skipped: {skipped} | "
        f"elapsed: {elapsed:.1f}s | "
        f"speed: {speed:.1f} vec/s"
    )

# ====== 完成 ======
total_time = time.time() - start_time

print("\n🎉 Indexing completed!")
print(f"📊 Total indexed vectors : {index.ntotal}")
print(f"⚠️  Skipped documents     : {skipped}")
print(f"⏱️  Total time            : {total_time:.1f}s")
print(f"🚀 Avg speed              : {index.ntotal / total_time:.1f} vec/s")

print("\n💾 Saving FAISS index...")
faiss.write_index(index, INDEX_PATH)

print("✅ Saved files:")
print(f"   - {INDEX_PATH}")
print(f"   - {META_PATH}")
