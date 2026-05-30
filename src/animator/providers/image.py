"""Still-image generation used by the free slideshow visual fallback.

Free path:  PollinationsImage (no key, open text-to-image endpoint)
Paid path:  OpenAIImage       (gpt-image-1)
"""

from __future__ import annotations

import base64
import logging
from pathlib import Path
from urllib.parse import quote

import requests

from ..config import Config

log = logging.getLogger("animator")


class PollinationsImage:
    name = "pollinations (free)"
    BASE = "https://image.pollinations.ai/prompt"

    def __init__(self, config: Config):
        self.config = config

    def available(self) -> bool:
        return True

    def generate(self, prompt: str, out_path: Path, w: int, h: int, seed: int = 0) -> None:
        url = (
            f"{self.BASE}/{quote(prompt)}"
            f"?width={w}&height={h}&seed={seed}&nologo=true&model=flux"
        )
        resp = requests.get(url, timeout=180)
        resp.raise_for_status()
        out_path.write_bytes(resp.content)


class OpenAIImage:
    name = "openai gpt-image-1 (paid)"
    URL = "https://api.openai.com/v1/images/generations"

    def __init__(self, config: Config):
        self.config = config
        self.api_key = config.env("OPENAI_API_KEY")

    def available(self) -> bool:
        return bool(self.api_key)

    def generate(self, prompt: str, out_path: Path, w: int, h: int, seed: int = 0) -> None:
        # gpt-image-1 supports a few fixed sizes; pick portrait/landscape/square.
        size = "1024x1536" if h > w else ("1536x1024" if w > h else "1024x1024")
        resp = requests.post(
            self.URL,
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={"model": "gpt-image-1", "prompt": prompt, "size": size, "n": 1},
            timeout=180,
        )
        resp.raise_for_status()
        b64 = resp.json()["data"][0]["b64_json"]
        out_path.write_bytes(base64.b64decode(b64))
