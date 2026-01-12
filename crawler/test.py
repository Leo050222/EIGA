import requests
import re
url = "https://www.flaticon.com/free-icon/football_1165156"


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


# 根据真实浏览器请求头配置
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

# 使用 session 保持 cookies 和连接
session = requests.Session()

session.headers.update(headers)
response = session.get(url)
html_content = response.text
tags = extract_tags_from_icon_response(html_content)
print(tags)