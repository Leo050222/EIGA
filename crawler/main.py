import json
import requests
import re
from urllib.parse import urljoin
import logging
from pathlib import Path
import pymongo
from pymongo.errors import DuplicateKeyError
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import count
import sys

logger = logging.getLogger(__name__)
_LOG_PATH = Path(__file__).with_name("crawler.log")
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(_LOG_PATH, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)

#读取entities和finished
def _load_entities(path: str = "entities.json"):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
def _load_finished(path: str = "finished.json"):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

entities = None
finished = None


#配置url
base_url = "https://www.flaticon.com/search?word="
colors = ["black", "color", "gradient"]
shapes = ["outline", "fill", "linear-color", "hand-drawn"]

#配置请求头和session
headers = {
    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
    'Accept-Language': 'zh-CN,zh;q=0.9',
    'Accept-Encoding': 'gzip, deflate, br, zstd',
    'Referer': 'https://www.flaticon.com/',
    'Cache-Control': 'no-cache',
    'Pragma': 'no-cache',
    'Sec-Ch-Ua': '"Google Chrome";v="143", "Chromium";v="143", "Not A(Brand";v="24"',
    'Sec-Ch-Ua-Mobile': '?0',
    'Sec-Ch-Ua-Platform': '"macOS"',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'same-origin',
    'Sec-Fetch-User': '?1',
    'Upgrade-Insecure-Requests': '1',
    'Priority': 'u=0, i',
}
session = requests.Session()
session.headers.update(headers)

_thread_local = threading.local()
_progress_lock = threading.Lock()
_started_counter = count(1)
_finished_counter = count(1)

_finished_lock = threading.Lock()

_stats_lock = threading.Lock()
_stats = {
    "tasks_done": 0,
    "icons_extracted": 0,
    "mongo_attempts": 0,
    "mongo_inserted": 0,
    "mongo_duplicates": 0,
    "mongo_errors": 0,
}



def _bump_stat(key: str, inc: int = 1) -> int:
    with _stats_lock:
        _stats[key] = int(_stats.get(key, 0)) + inc
        return _stats[key]


def _snapshot_stats() -> dict:
    with _stats_lock:
        return dict(_stats)


def _append_finished(search_url: str, finished_path: str = "finished.json") -> bool:
    """Append a finished search_url into finished.json (deduped).

    Returns True if newly added, False if already present.
    """
    if not search_url:
        return False

    with _finished_lock:
        global finished
        if finished is None:
            try:
                finished = _load_finished(finished_path)
            except FileNotFoundError:
                finished = []
            except json.JSONDecodeError:
                finished = []

        if not isinstance(finished, list):
            finished = []

        if search_url in finished:
            return False

        finished.append(search_url)

        tmp_path = f"{finished_path}.{threading.get_ident()}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(finished, f, ensure_ascii=False, indent=2)
        Path(tmp_path).replace(finished_path)
        return True


def _get_session() -> requests.Session:
    s = getattr(_thread_local, "session", None)
    if s is None:
        s = requests.Session()
        s.headers.update(headers)
        _thread_local.session = s
    return s

#载入数据库（可选：未安装 pymongo 时跳过）
client = None
db = None
collectioin = None
if pymongo is not None:
    client = pymongo.MongoClient("mongodb://localhost:27017/")
    db = client["tc"]
    collectioin = db["images"]

    # Ensure idempotency for icon records
    try:
        collectioin.create_index("icon_url", unique=True)
    except Exception:
        logger.exception("Failed to create unique index on icon_url")



def extract_first5_li_urls_from_ul(html: str, ul_selector: str | None = None):
    """从搜索页 HTML 中提取前 5 个 icon 详情页链接和对应图片 src。

    Flaticon 搜索页里页面第一个 <ul> 往往是导航，会抽到 /authors /icons 导致数据为空。
    这里改成以 /free-icon/ 为准：先找到前 5 个 /free-icon/ 链接，再在附近 HTML 里找 img src。

    返回: List[Dict[str, str]]
      [{"url": "https://www.flaticon.com/free-icon/...", "src": "https://cdn-icons-png.flaticon.com/...png"}, ...]
    """
    if not html:
        return []

    # 以 li 块为单位匹配：在同一个 <li> 里同时找 /free-icon/ href 和 img src
    li_blocks = re.findall(r"<li\b[^>]*>.*?</li>", html, re.IGNORECASE | re.DOTALL)
    results: list[dict[str, str]] = []
    seen_urls = set()

    for li_html in li_blocks:
        href_match = re.search(r"<a\b[^>]*\bhref=\"([^\"]+)\"", li_html, re.IGNORECASE)
        if not href_match:
            continue
        href = href_match.group(1)
        if "/free-icon/" not in href:
            continue
        icon_url = urljoin("https://www.flaticon.com/", href)
        if icon_url in seen_urls:
            continue

        src_match = re.search(r"<img\b[^>]*\bsrc=\"([^\"]+)\"", li_html, re.IGNORECASE)
        src = src_match.group(1) if src_match else ""

        results.append({"url": icon_url, "src": src})
        seen_urls.add(icon_url)
        if len(results) >= 5:
            break

    return results

def extract_tags_from_icon_response(html: str):
    """从 icon 详情页 HTML 中提取 <ul class="tags"> 下所有 li 对应的 tag 文本。

    返回: List[str]，例如 ["game", "ball", "football", ...]
    """
    if not html:
        return []

    m = re.search(
        r"<ul\b[^>]*\bclass=\"[^\"]*\btags\b[^\"]*\"[^>]*>.*?</ul>",
        html,
        re.IGNORECASE | re.DOTALL,
    )
    if not m:
        return []

    ul_html = m.group(0)
    li_blocks = re.findall(r"<li\b[^>]*>.*?</li>", ul_html, re.IGNORECASE | re.DOTALL)
    tags: list[str] = []
    for li_html in li_blocks:
        # 优先用 title="game" 这种属性
        title_match = re.search(r"\btitle=\"([^\"]+)\"", li_html, re.IGNORECASE)
        if title_match:
            tag = title_match.group(1).strip()
            if tag:
                tags.append(tag)
            continue

        # 兜底：取 <a> 标签内的文本
        a_match = re.search(r"<a\b[^>]*>(.*?)</a>", li_html, re.IGNORECASE | re.DOTALL)
        if a_match:
            tag_text = re.sub(r"<[^>]+>", " ", a_match.group(1))
            tag_text = re.sub(r"\s+", " ", tag_text).strip()
            if tag_text:
                tags.append(tag_text)

    # 去重且保持顺序
    seen = set()
    deduped = []
    for t in tags:
        if t not in seen:
            seen.add(t)
            deduped.append(t)
    return deduped

def replace_128_with_512(src: str) -> str:
    """将 flaticon 图片 URL 中的 128 替换为 512，以获取更大尺寸图片。"""
    if not src:
        return src
    return re.sub(r"/128/", "/512/", src)

def get_search_response(entity, color, shape):
    url = f"{base_url}{entity}&color={color}&shape={shape}"
    response = _get_session().get(url)
    return response 


def build_search_url(entity: str, color: str, shape: str) -> str:
    return f"{base_url}{entity}&color={color}&shape={shape}"


def is_valid_color_shape(color: str, shape: str) -> bool:
    """Filter out known invalid combinations.

    - color=black  => shape cannot be linear-color
    - color=gradient => shape cannot be hand-drawn
    """
    if color == "black" and shape == "linear-color":
        return False
    if color == "gradient" and shape == "hand-drawn":
        return False
    return True

def process_url(entity, color, shape, total_tasks: int | None = None):
    search_url = build_search_url(entity, color, shape)
    with _progress_lock:
        started_idx = next(_started_counter)
    if total_tasks:
        logger.info("[START %s/%s]", started_idx, total_tasks)
    else:
        logger.info("[START %s]", started_idx)

    try:
        response = get_search_response(entity, color, shape)
        extracted = extract_first5_li_urls_from_ul(response.text)
        if len(extracted) == 0:
            logger.warning("No icons found for %s with color %s and shape %s", entity, color, shape)
            logger.warning("Response Text: %s", response.text)
            sys.exit()
            return

        _bump_stat("icons_extracted", len(extracted))

        for item in extracted:
            icon_url = item.get("url", "")
            if not icon_url:
                continue
            icon_response = _get_session().get(icon_url)
            tags = extract_tags_from_icon_response(icon_response.text)
            src = replace_128_with_512(item.get("src", ""))

            logger.info("🌟Extracted icon_url=%s tags=%s", icon_url, tags)
            record = {
                "entity": entity,
                "color": color,
                "shape": shape,
                "icon_url": icon_url,
                "tags": tags,
                "src": src,
            }
            if collectioin is not None:
                try:
                    _bump_stat("mongo_attempts", 1)
                    result = collectioin.update_one(
                        {"icon_url": icon_url},
                        {"$setOnInsert": record},
                        upsert=True,
                    )
                    if result.upserted_id is not None:
                        _bump_stat("mongo_inserted", 1)
                    else:
                        _bump_stat("mongo_duplicates", 1)
                        logger.info("[DUPLICATE] icon_url=%s", icon_url)
                except DuplicateKeyError:
                    _bump_stat("mongo_duplicates", 1)
                    logger.info("❌[DUPLICATE] icon_url=%s", icon_url)
                except Exception:
                    _bump_stat("mongo_errors", 1)
                    logger.exception("Mongo write failed for icon_url=%s", icon_url)

    except Exception:
        logger.exception("Error processing %s with color %s and shape %s", entity, color, shape)
        return

    finally:
        try:
            _append_finished(search_url)
        except Exception:
            logger.exception("Failed to append finished for %s", search_url)

        with _progress_lock:
            finished_idx = next(_finished_counter)
        if total_tasks:
            logger.info("[DONE %s/%s]", finished_idx, total_tasks)
        else:
            logger.info("[DONE %s]", finished_idx)

        done = _bump_stat("tasks_done", 1)
        if done % 100 == 0:
            s = _snapshot_stats()
            logger.info(
                "[STATS done=%s] extracted=%s mongo_attempts=%s inserted=%s duplicates=%s mongo_errors=%s",
                s.get("tasks_done"),
                s.get("icons_extracted"),
                s.get("mongo_attempts"),
                s.get("mongo_inserted"),
                s.get("mongo_duplicates"),
                s.get("mongo_errors"),
            )
                
def main():
    global entities, finished
    if entities is None:
        entities = _load_entities()
    if finished is None:
        finished = _load_finished()

    max_workers = 5
    finished_set = set(finished) if isinstance(finished, list) else set()
    skipped = 0
    skipped_invalid = 0
    tasks = []
    for entity in entities:
        for color in colors:
            for shape in shapes:
                if not is_valid_color_shape(color, shape):
                    skipped_invalid += 1
                    continue
                url = build_search_url(entity, color, shape)
                if url in finished_set:
                    skipped += 1
                    continue
                tasks.append((entity, color, shape))
    logger.info(
        "Total tasks=%s, skipped_finished=%s, skipped_invalid=%s, to do=%s",
        len(tasks) + skipped + skipped_invalid,
        skipped,
        skipped_invalid,
        len(tasks),
    )

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        total_tasks = len(tasks)
        future_to_task = {
            executor.submit(process_url, e, c, s, total_tasks): (e, c, s)
            for (e, c, s) in tasks
        }
        for future in as_completed(future_to_task):
            e, c, s = future_to_task[future]
            try:
                future.result()
            except Exception:
                logger.exception("Worker crashed for %s with color %s and shape %s", e, c, s)

    logger.debug("All tasks finished")

if __name__ == "__main__":
    main()

