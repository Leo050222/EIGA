import argparse
import json
import re
from typing import Any

import requests

# Reuse parsing helpers (and headers) from crawler.main
from crawler.main import (
    extract_first5_li_urls_from_ul,
    extract_tags_from_icon_response,
    headers as MAIN_HEADERS,
)


def summarize_items(items: list[dict[str, Any]]) -> None:
    print(f"items={len(items)}")
    for i, item in enumerate(items, start=1):
        url = (item.get("url") or "").strip()
        src = (item.get("src") or "").strip()
        is_free_icon = "/free-icon/" in url
        print(f"[{i}] free_icon={is_free_icon} url={url}")
        print(f"    src={src}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Debug flaticon extraction")
    parser.add_argument("--word", default="world", help="search word")
    parser.add_argument("--color", default="black")
    parser.add_argument("--shape", default="fill")
    parser.add_argument(
        "--ul-selector",
        default=None,
        help="optional ul selector like '#id' or '.class' for extract_first5_li_urls_from_ul",
    )
    parser.add_argument("--dump-html", action="store_true", help="dump a small html snippet around first ul")
    args = parser.parse_args()

    url = f"https://www.flaticon.com/search?word={args.word}&color={args.color}&shape={args.shape}"
    headers = dict(MAIN_HEADERS)

    sess = requests.Session()
    sess.headers.update(headers)

    print(f"GET {url}")
    r = sess.get(url, timeout=30)
    print(f"status={r.status_code} bytes={len(r.text)}")

    items = extract_first5_li_urls_from_ul(r.text, ul_selector=args.ul_selector)
    summarize_items(items)

    # Quick heuristic: count how many /free-icon/ links exist in full page
    free_icons = set(re.findall(r"href=\"([^\"]*/free-icon/[^\"]+)\"", r.text))
    print(f"page_free_icon_hrefs={len(free_icons)}")

    # Try extracting tags from first free-icon url (if any)
    first_icon_url = None
    for it in items:
        u = it.get("url") or ""
        if "/free-icon/" in u:
            first_icon_url = u
            break

    if not first_icon_url and free_icons:
        href = sorted(free_icons)[0]
        if href.startswith("/"):
            first_icon_url = "https://www.flaticon.com" + href
        else:
            first_icon_url = href

    if first_icon_url:
        print(f"\nGET icon page {first_icon_url}")
        r2 = sess.get(first_icon_url, timeout=30)
        print(f"status={r2.status_code} bytes={len(r2.text)}")
        tags = extract_tags_from_icon_response(r2.text)
        print(f"tags_count={len(tags)} tags={tags[:20]}")
    else:
        print("No /free-icon/ url found from items; likely extracted wrong ul.")

    if args.dump_html:
        # Dump first ul block for inspection
        m = re.search(r"<ul\b[^>]*>.*?</ul>", r.text, re.IGNORECASE | re.DOTALL)
        if m:
            snippet = m.group(0)
            print("\n--- first <ul> snippet (truncated) ---")
            print(snippet[:2000])
            print("--- end ---")
        else:
            print("No <ul> found in page")


if __name__ == "__main__":
    main()
