import os
import json
import random
from datetime import datetime
from typing import List
import pdb
# Reuse model call and prompt from concurrent pipeline
from .tag import (
    REMOTE_BASE,
    DATASET_ROOT,
    CLEANED_SUBPATHS_JSON,
    FULL_SUBPATHS_JSON,
    PROMPT,
    MODEL,
    get_response,
    extract_tags,
)

OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "outputs")
OUTPUT_JSONL = os.path.join(OUTPUT_DIR, "tags_simple.jsonl")


def combine(root: str, subpath: str) -> str:
    return os.path.join(root, subpath)


def list_images(path: str) -> List[str]:
    exts = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
    if not os.path.isdir(path):
        return []
    files = []
    for name in os.listdir(path):
        p = os.path.join(path, name)
        if os.path.isfile(p):
            _, ext = os.path.splitext(name)
            if ext.lower() in exts:
                files.append(name)
    return files


def load_json_list(path: str) -> List[str]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [str(x) for x in data]
    except Exception:
        pass
    return []


def match_full_subpaths(cleaned: str, full_list: List[str]) -> List[str]:
    prefix = f"{cleaned}-"
    return [s for s in full_list if s == cleaned or s.startswith(prefix)]


def append_jsonl(path: str, record: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def main():
    cleaned_list = load_json_list(CLEANED_SUBPATHS_JSON)
    full_list = load_json_list(FULL_SUBPATHS_JSON)

    if not cleaned_list or not full_list:
        return

    max_images = int(os.getenv("TAG_MAX_IMAGES", "0"))
    written = 0

    for cleaned in cleaned_list:
        candidates = match_full_subpaths(cleaned, full_list)
        if not candidates:
            continue

        chosen = random.choice(candidates)
        local_dir = combine(DATASET_ROOT, chosen)
        filenames = list_images(local_dir)
        if not filenames:
            continue

        for fname in filenames:
            if max_images > 0 and written >= max_images:
                return
            image_url = f"{REMOTE_BASE}/{chosen}/{fname}"
            # pdb.set_trace()
            try:
                # pdb.set_trace()
                response = get_response(PROMPT, MODEL, image_url)
            except Exception as e:
                print(f"Error processing {image_url}: {e}")
                response = ""
            
            # pdb.set_trace()
            tags = extract_tags(response)
            record = {
                "image_url": image_url,
                "tags": tags,
                "model": MODEL,
            }
            append_jsonl(OUTPUT_JSONL, record)
            written += 1


if __name__ == "__main__":
    main()
