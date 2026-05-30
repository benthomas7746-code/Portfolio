"""Stage 2 — narration. Turn each scene's text into a spoken audio file.

Free path:  EdgeTTS       (Microsoft neural voices, no key, gives word timings)
Paid path:  ElevenLabsTTS (premium voice cloning / realism)
"""

from __future__ import annotations

import asyncio
import logging
import os
import ssl
from pathlib import Path

import requests

from ..config import Config

log = logging.getLogger("animator")


def _honor_system_ca() -> None:
    """edge-tts pins a certifi-only SSL context. When the environment defines a
    custom CA bundle (e.g. a corporate/proxy MITM cert via SSL_CERT_FILE or
    REQUESTS_CA_BUNDLE — the same vars requests/curl already use), rebuild
    edge-tts's context to trust it. No-op when neither var is set."""
    ca = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
    if not ca or not Path(ca).exists():
        return
    try:
        import edge_tts.communicate as ec
        ec._SSL_CTX = ssl.create_default_context(cafile=ca)
    except Exception as e:  # never let a TLS tweak break the run setup
        log.debug("could not patch edge-tts SSL context: %s", e)


class EdgeTTS:
    name = "edge-tts (free)"

    def __init__(self, config: Config):
        self.config = config
        self.voice = config.get("narration", "edge_voice", default="en-US-AndrewNeural")
        self.rate = config.get("narration", "rate", default="+0%")

    def available(self) -> bool:
        return True

    def synthesize(self, text: str, out_path: Path) -> list[tuple[str, float, float]]:
        return asyncio.run(self._run(text, out_path))

    async def _run(self, text: str, out_path: Path):
        import edge_tts

        _honor_system_ca()
        communicate = edge_tts.Communicate(text, self.voice, rate=self.rate)
        timings: list[tuple[str, float, float]] = []
        with open(out_path, "wb") as f:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start = chunk["offset"] / 1e7          # 100ns units -> seconds
                    end = start + chunk["duration"] / 1e7
                    timings.append((chunk["text"], start, end))
        return timings


class ElevenLabsTTS:
    name = "elevenlabs (paid)"
    BASE = "https://api.elevenlabs.io/v1/text-to-speech"

    def __init__(self, config: Config):
        self.config = config
        self.api_key = config.env("ELEVENLABS_API_KEY")
        self.voice_id = config.env("ELEVENLABS_VOICE_ID") or "21m00Tcm4TlvDq8ikWAM"

    def available(self) -> bool:
        return bool(self.api_key)

    def synthesize(self, text: str, out_path: Path) -> list[tuple[str, float, float]]:
        resp = requests.post(
            f"{self.BASE}/{self.voice_id}",
            headers={"xi-api-key": self.api_key, "accept": "audio/mpeg"},
            json={
                "text": text,
                "model_id": "eleven_multilingual_v2",
                "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
            },
            timeout=120,
        )
        resp.raise_for_status()
        out_path.write_bytes(resp.content)
        # No word timings from this endpoint; captions fall back to even split.
        return []
