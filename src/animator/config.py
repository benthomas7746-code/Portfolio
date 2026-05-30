"""Load configuration from config.yaml and secrets from the environment/.env."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _find_ffmpeg(name: str) -> str:
    """Locate ffmpeg/ffprobe in PATH or the user-local bin we install to."""
    found = shutil.which(name)
    if found:
        return found
    local = Path.home() / ".local" / "bin" / name
    if local.exists():
        return str(local)
    return name  # let it fail loudly at call time with a clear error


@dataclass
class Config:
    raw: dict
    ffmpeg: str
    ffprobe: str

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Config":
        load_dotenv(PROJECT_ROOT / ".env")
        cfg_path = Path(path) if path else PROJECT_ROOT / "config.yaml"
        raw = yaml.safe_load(cfg_path.read_text()) if cfg_path.exists() else {}
        return cls(
            raw=raw,
            ffmpeg=_find_ffmpeg("ffmpeg"),
            ffprobe=_find_ffmpeg("ffprobe"),
        )

    # Convenience accessors -------------------------------------------------
    def get(self, *keys, default=None):
        node = self.raw
        for k in keys:
            if not isinstance(node, dict) or k not in node:
                return default
            node = node[k]
        return node

    @staticmethod
    def env(name: str) -> str | None:
        val = os.environ.get(name, "").strip()
        return val or None

    @property
    def width(self) -> int:
        return int(self.get("video", "width", default=1080))

    @property
    def height(self) -> int:
        return int(self.get("video", "height", default=1920))

    @property
    def fps(self) -> int:
        return int(self.get("video", "fps", default=24))
