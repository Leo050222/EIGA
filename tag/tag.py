import os
import json
import random
import importlib
from typing import List
from datetime import datetime
import threading
from concurrent.futures import ThreadPoolExecutor, FIRST_COMPLETED, wait
from volcenginesdkarkruntime import Ark

DOUBAO_API_KEY = "05d5f46b-af00-4e9b-9098-3626650cdd63"
REMOTE_BASE = "https://ilovetickethome.com/img/data_512"

# Local dataset root (relative to repo root: dataset/flaticon/images/data_512)
# If this directory doesn't exist, code will skip gracefully.
DATASET_ROOT = r"C:\Users\Leo\Desktop\work\tc\dataset\flaticon\images\data_512"

# Paths to JSON lists (relative to this file)
_TAG_DIR = os.path.join(os.path.dirname(__file__), "tag")
CLEANED_SUBPATHS_JSON = r"C:\Users\Leo\Desktop\work\tc\tag\cleaned_subpath.json"
FULL_SUBPATHS_JSON = r"C:\Users\Leo\Desktop\work\tc\tag\subpaths.json"
# Try to load tag categories to construct a category-aligned fixed prompt
try:
    # When executed as a module (recommended): python -m experiment.tag
    from experiment.prompt import tag_categories as _TAG_CATEGORIES, example_tag as _EXAMPLE_TAG
except Exception:
    try:
        # When package relative imports are available
        from .prompt import tag_categories as _TAG_CATEGORIES, example_tag as _EXAMPLE_TAG
    except Exception:
        # Minimal fallback to avoid runtime error if imports fail during ad-hoc runs
        _TAG_CATEGORIES = {
            "视觉风格": ["写实", "抽象", "卡通", "水彩", "油画", "素描", "复古"],
            "颜色": ["单色调", "高对比色", "暖色调", "冷色调"],
            "情感和氛围": ["欢乐/温暖", "神秘/阴暗", "浪漫/梦幻", "孤独/沉思"],
            "细节与复杂度": ["简约", "复杂"],
            "纹理和质感": ["光滑", "粗糙", "金属感", "毛绒/软绒感"],
            "动态感与静态感": ["动感", "静态"],
            "空间感": ["二维", "三维", "深景"],
        }
        _EXAMPLE_TAG = {
            "物品信息": "咖啡杯",
            "视觉风格": "写实风格",
            "颜色": "单色调",
            "情感和氛围": "欢乐/温暖",
            "细节与复杂度": "简约",
            "纹理和质感": "光滑",
            "动态感与静态感": "静态",
            "空间感": "二维",
        }

def _build_fixed_prompt() -> str:
    lines = [
        "你是一名图像打标助手。请严格按照以下分类体系，为图片生成结构化标签并输出 JSON：",
        "",
        "步骤 1（主体识别）：先判断图中主体是什么实体（如：苹果、树木、桌子、箭头、书本、杯子等），并以中文名词填写到 \"物品信息\"。",
        "",
        "分类与取值要求（每类从候选中选择最贴切的一项）：",
    ]
    for cat, options in _TAG_CATEGORIES.items():
        opts = "、".join(options)
        lines.append(f"- {cat}：{opts}")
    lines.extend(
        [
            "",
            "- 是否可承托他物：判断该主体是否可以作为承托/支撑其他物体的载体（例如：树木可承托水果，桌子可承托杯子、书本等；而箭头、苹果本身通常不可承托）。可取值为 1 或 0。",
            "",
            "输出规范：",
            "- 仅输出一个 JSON 对象，键名固定且使用中文：\"物品信息\"、\"视觉风格\"、\"颜色\"、\"情感和氛围\"、\"细节与复杂度\"、\"纹理和质感\"、\"动态感与静态感\"、\"空间感\"、\"是否可承托他物\"。",
            "- \"物品信息\"：用简短中文名词短语描述主体/物体（如：咖啡杯、足球）。",
            "- 其余各类：从候选值中各选其一，确保与图片内容贴合。",
            "- \"是否可承托他物\"：只能为 1 或 0（1 表示可以承托，0 表示不可以）。",
            "- 所有上述键必须出现且不可缺省；若无法判断 \"是否可承托他物\"，请输出 0。",
            "- 只返回 JSON 本体，不要附加解释、前后缀或 Markdown 代码块。",
            "",
            "参考示例：",
            json.dumps({**_EXAMPLE_TAG, "是否可承托他物": 0}, ensure_ascii=False),
        ]
    )
    return "\n".join(lines)



# Placeholders for model and the fixed prompt (same for every image)
MODEL = "doubao-seed-1-6-lite-251015"
PROMPT = _build_fixed_prompt()


OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "outputs")
OUTPUT_JSONL = os.path.join(OUTPUT_DIR, "tags.jsonl")


def combine(root: str, subpath: str) -> str:
    return os.path.join(root, subpath)


_ARK_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
_ARK_API_KEY = os.getenv("ARK_API_KEY") or os.getenv("DOUBAO_API_KEY") or DOUBAO_API_KEY
_ark_client = None
try:
    if _ARK_API_KEY:
        _ark_client = Ark(base_url=_ARK_BASE_URL, api_key=_ARK_API_KEY)
except Exception:
    _ark_client = None


def get_response(prompt: str, model: str, image_url: str):
    """Call Doubao (Ark) vision chat completion with image URL + prompt.

    Returns raw content string. On failure, returns empty string.
    """
    if _ark_client is None:
        return ""
    try:
        resp = _ark_client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": image_url}},
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
        )
        content = resp.choices[0].message.content
        # content could be a string or a list of content blocks
        if isinstance(content, list):
            texts = [c.get("text", "") for c in content if c.get("type") == "text"]
            return "\n".join(t for t in texts if t)
        return content or ""
    except Exception as e:
        print(f"Error calling Ark API for {image_url}: {e}")
        return ""

def extract_tags(response: str) -> List[str]:
    """Extract tags from model response.

    Supports two response formats:
    1) JSON object with Chinese category keys (preferred per fixed prompt)
       Keys: 物品信息、视觉风格、颜色、情感和氛围、细节与复杂度、纹理和质感、动态感与静态感、空间感
       Returns a list of non-empty values in the above order.
    2) JSON object with key "tags" mapping to a list of strings.

    If parsing fails, returns an empty list.
    """
    if not response:
        return []

    obj = _safe_parse_json(response)
    if obj is None:
        return []

    # Handle {"tags": [...]} format
    if isinstance(obj, dict) and "tags" in obj and isinstance(obj["tags"], list):
        return [str(x).strip() for x in obj["tags"] if str(x).strip()]

    # Handle category JSON format
    keys = [
        "物品信息",
        "视觉风格",
        "颜色",
        "情感和氛围",
        "细节与复杂度",
        "纹理和质感",
        "动态感与静态感",
        "空间感",
        "是否可承托他物",
    ]
    if isinstance(obj, dict):
        tags = []
        for k in keys:
            v = obj.get(k)
            if v is None:
                continue
            s = str(v).strip()
            if s:
                tags.append(s)
        return tags

    # If the response is a list, flatten into strings
    if isinstance(obj, list):
        return [str(x).strip() for x in obj if str(x).strip()]

    return []



def _safe_parse_json(text: str):
    """Try to parse JSON from text, tolerating extra wrapper text.

    Strategy:
    - Try json.loads directly.
    - Strip common code fences and retry.
    - Extract the first balanced {...} block and parse it.
    """
    t = text.strip()
    # Remove simple Markdown fences if present
    if t.startswith("```") and t.endswith("```"):
        t = t.strip("`")
        t = t.strip()

    # Direct parse
    try:
        return json.loads(t)
    except Exception:
        pass

    # Try to find first balanced JSON object substring
    start = t.find("{")
    if start == -1:
        return None
    depth = 0
    end = -1
    for i, ch in enumerate(t[start:], start=start):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i
                break
    if end != -1:
        candidate = t[start : end + 1]
        try:
            return json.loads(candidate)
        except Exception:
            return None
    return None


def _append_jsonl(path: str, record: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


_jsonl_lock = threading.Lock()


def _append_jsonl_threadsafe(path: str, record: dict) -> None:
    with _jsonl_lock:
        _append_jsonl(path, record)


def _load_processed_urls(path: str) -> set:
    """Load already-processed image_url values from an existing JSONL file."""
    processed = set()
    if not os.path.isfile(path):
        return processed
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if isinstance(obj, dict):
                url = obj.get("image_url")
                if isinstance(url, str) and url:
                    processed.add(url)
    return processed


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


def _load_json_list(path: str) -> List[str]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [str(x) for x in data]
    except Exception:
        pass
    return []


def _match_full_subpaths(cleaned: str, full_list: List[str]) -> List[str]:
    prefix = f"{cleaned}-"
    return [s for s in full_list if s == cleaned or s.startswith(prefix)]


def main():
    cleaned_list = _load_json_list(CLEANED_SUBPATHS_JSON)
    full_list = _load_json_list(FULL_SUBPATHS_JSON)

    processed_urls = _load_processed_urls(OUTPUT_JSONL)

    if not cleaned_list or not full_list:
        return

    def _process_one(subpath: str, fname: str, image_url: str) -> str:
        print(f"Processing: {image_url}")
        response = get_response(PROMPT, MODEL, image_url)
        tags = extract_tags(response)
        if tags:
            record = {
                "image_url": image_url,
                "tags": tags,
                "subpath": subpath,
                "filename": fname,
                "model": MODEL,
                "created_at": datetime.utcnow().isoformat() + "Z",
            }
            _append_jsonl_threadsafe(OUTPUT_JSONL, record)
            return image_url
        return image_url

    # Concurrency: threads are fine for network-bound API calls
    max_workers = int(os.getenv("TAG_WORKERS", "16"))
    if max_workers < 1:
        max_workers = 1
    max_images = int(os.getenv("TAG_MAX_IMAGES", "0"))

    submitted = 0
    in_flight = set()

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        for cleaned in cleaned_list:
            candidates = _match_full_subpaths(cleaned, full_list)
            if not candidates:
                continue

            chosen = random.choice(candidates)
            local_dir = combine(DATASET_ROOT, chosen)
            filenames = list_images(local_dir)
            if not filenames:
                continue

            for fname in filenames:
                if max_images > 0 and submitted >= max_images:
                    break
                image_url = f"{REMOTE_BASE}/{chosen}/{fname}"
                if image_url in processed_urls:
                    continue

                # Backpressure: keep only up to ~2x workers futures in memory
                while len(in_flight) >= max_workers * 2:
                    done, in_flight = wait(in_flight, return_when=FIRST_COMPLETED)
                    for fut in done:
                        try:
                            url_done = fut.result()
                            processed_urls.add(url_done)
                        except Exception:
                            pass

                in_flight.add(ex.submit(_process_one, chosen, fname, image_url))
                submitted += 1

            if max_images > 0 and submitted >= max_images:
                break

        # Drain remaining
        while in_flight:
            done, in_flight = wait(in_flight, return_when=FIRST_COMPLETED)
            for fut in done:
                try:
                    url_done = fut.result()
                    processed_urls.add(url_done)
                except Exception:
                    pass


if __name__ == "__main__":
    main()
            
        