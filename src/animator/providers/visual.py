"""Stage 3 — visuals. Produce a motion clip for each scene at its duration.

Free path:  SlideshowVisual (AI still image + Ken Burns motion via ffmpeg)
Paid path:  ReplicateVideo  (open text-to-video models, pay-per-second)
            RunwayVideo     (Gen-3: animate an AI seed frame, top quality)
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

import requests

from ..config import Config
from ..ffmpeg import FFmpeg
from ..models import Scene

log = logging.getLogger("animator")


@dataclass
class RenderContext:
    width: int
    height: int
    fps: int
    ffmpeg: FFmpeg
    workdir: Path
    image_provider: object | None = None  # has .generate(prompt, path, w, h, seed)


class SlideshowVisual:
    """Free: generate a still then apply a slow Ken Burns zoom to fake motion."""

    name = "slideshow / ken-burns (free)"

    def __init__(self, config: Config):
        self.config = config

    def available(self) -> bool:
        return True

    def render(self, scene: Scene, out: Path, ctx: RenderContext) -> None:
        img = ctx.workdir / f"scene_{scene.index:03d}.png"
        try:
            ctx.image_provider.generate(
                scene.visual_prompt, img, ctx.width, ctx.height, seed=scene.index + 1
            )
        except Exception as e:
            # Never let one failed image abort a whole render: fall back to a
            # generated gradient frame so the scene (and narration) still play.
            log.warning("scene %d image gen failed (%s); using gradient fallback",
                        scene.index, e)
            ctx.ffmpeg.gradient_frame(img, ctx.width, ctx.height, scene.index)
        ctx.ffmpeg.ken_burns(img, out, scene.duration, ctx.width, ctx.height, ctx.fps)


class ReplicateVideo:
    """Paid: open text-to-video models hosted on Replicate."""

    name = "replicate text-to-video (paid)"

    def __init__(self, config: Config):
        self.config = config
        self.token = config.env("REPLICATE_API_TOKEN")
        self.model = config.get("providers", "replicate_model") or "lightricks/ltx-video"
        # Extra per-model input params (e.g. aspect_ratio, num_frames) from config.
        self.extra_input = config.get("providers", "replicate_input") or {}

    def available(self) -> bool:
        return bool(self.token)

    def render(self, scene: Scene, out: Path, ctx: RenderContext) -> None:
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        # Most text-to-video models take a 'prompt'; merge any model-specific
        # tuning params from config without needing code changes.
        model_input = {"prompt": scene.visual_prompt, **self.extra_input}
        # Run the model's latest version by name via the official models endpoint.
        create = requests.post(
            f"https://api.replicate.com/v1/models/{self.model}/predictions",
            headers=headers,
            json={"input": model_input},
            timeout=60,
        )
        create.raise_for_status()
        pred = create.json()
        get_url = pred["urls"]["get"]
        # Poll until the prediction finishes.
        for _ in range(120):
            time.sleep(3)
            pred = requests.get(get_url, headers=headers, timeout=30).json()
            if pred["status"] in ("succeeded", "failed", "canceled"):
                break
        if pred["status"] != "succeeded":
            raise RuntimeError(f"Replicate prediction {pred['status']}: {pred.get('error')}")
        output = pred["output"]
        video_url = output[0] if isinstance(output, list) else output
        raw = ctx.workdir / f"scene_{scene.index:03d}_raw.mp4"
        raw.write_bytes(requests.get(video_url, timeout=180).content)
        # Normalise to our canvas + exact scene duration.
        ctx.ffmpeg.fit_clip(raw, out, scene.duration, ctx.width, ctx.height, ctx.fps)


class RunwayVideo:
    """Paid: Runway animates an AI-generated seed frame (highest quality)."""

    name = "runway image-to-video (paid)"
    BASE = "https://api.dev.runwayml.com/v1"
    API_VERSION = "2024-11-06"

    def __init__(self, config: Config):
        self.config = config
        self.key = config.env("RUNWAY_API_KEY")
        # gen4_turbo (image->video) by default; gen4.5 also works. Configurable.
        self.model = config.get("providers", "runway_model") or "gen4_turbo"

    def available(self) -> bool:
        # Needs a Runway key; the image provider chain supplies the seed frame.
        return bool(self.key)

    def _ratio(self, w: int, h: int) -> str:
        # Runway accepts a fixed set of ratios; pick portrait or landscape.
        return "720:1280" if h >= w else "1280:720"

    def render(self, scene: Scene, out: Path, ctx: RenderContext) -> None:
        import base64

        # 1) Seed frame from the image provider chain (free or paid), re-encoded
        #    to JPEG to stay under Runway's data-URI request size limit.
        seed_png = ctx.workdir / f"scene_{scene.index:03d}_seed.png"
        ctx.image_provider.generate(
            scene.visual_prompt, seed_png, ctx.width, ctx.height, seed=scene.index + 1
        )
        seed_jpg = ctx.workdir / f"scene_{scene.index:03d}_seed.jpg"
        ctx.ffmpeg.to_jpeg(seed_png, seed_jpg, quality=4)
        data_uri = "data:image/jpeg;base64," + base64.b64encode(seed_jpg.read_bytes()).decode()

        headers = {
            "Authorization": f"Bearer {self.key}",
            "X-Runway-Version": self.API_VERSION,
            "Content-Type": "application/json",
        }
        # Runway clips are a fixed length (we request the nearest allowed value);
        # fit_clip then loops/trims to match the scene's narration exactly.
        clip_seconds = 5
        create = requests.post(
            f"{self.BASE}/image_to_video",
            headers=headers,
            json={
                "model": self.model,
                "promptImage": data_uri,
                "promptText": scene.visual_prompt,
                "duration": clip_seconds,
                "ratio": self._ratio(ctx.width, ctx.height),
            },
            timeout=60,
        )
        create.raise_for_status()
        task_id = create.json()["id"]
        task = {}
        for _ in range(150):
            time.sleep(4)
            task = requests.get(f"{self.BASE}/tasks/{task_id}", headers=headers, timeout=30).json()
            if task.get("status") in ("SUCCEEDED", "FAILED"):
                break
        if task.get("status") != "SUCCEEDED":
            raise RuntimeError(f"Runway task {task.get('status')}: {task.get('failure')}")
        raw = ctx.workdir / f"scene_{scene.index:03d}_raw.mp4"
        raw.write_bytes(requests.get(task["output"][0], timeout=180).content)
        ctx.ffmpeg.fit_clip(raw, out, scene.duration, ctx.width, ctx.height, ctx.fps)
