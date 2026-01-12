from __future__ import annotations

import os
from contextlib import ExitStack
from pathlib import Path

import requests

API_URL = "https://chrisapius.top/v1/images/edits"
API_KEY = os.getenv("OPENAI_API_KEY", "sk-your-key")

# TODO: 替换为你本地的图片与遮罩文件
IMAGE_PATHS = [
    Path(r"C:\Users\Leo\Downloads\assets_task_01.png"),
    Path(r"C:\Users\Leo\Downloads\assets_task_02.png"),
]
MASK_PATH = Path(r"C:\Users\Leo\Downloads\mask.png")
PROMPT = "将两张图合并，并保留主要元素"


def build_file_tuple(stack: ExitStack, file_path: Path) -> tuple[str, object, str]:
    if not file_path.exists():
        raise FileNotFoundError(f"找不到文件：{file_path}")
    file_obj = stack.enter_context(file_path.open("rb"))
    return (file_path.name, file_obj, "image/png")


def main() -> None:
    with ExitStack() as stack:
        files = []
        for image_path in IMAGE_PATHS:
            files.append(("image", build_file_tuple(stack, image_path)))

        if MASK_PATH.exists():
            files.append(("mask", build_file_tuple(stack, MASK_PATH)))

        payload = {
            "prompt": PROMPT,
            "n": "1",
            "size": "1024x1024",
            "response_format": "url",
        }

        headers = {"Authorization": f"Bearer {API_KEY}"}

        response = requests.post(API_URL, headers=headers, data=payload, files=files, timeout=60)
        response.raise_for_status()
        print(response.json())


if __name__ == "__main__":
    main()

