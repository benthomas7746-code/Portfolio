"""Orchestrate the full story -> uploaded mini-movie pipeline."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from .assembly import Assembler
from .captions import build_ass
from .config import Config, PROJECT_ROOT
from .ffmpeg import FFmpeg
from .models import Storyboard
from .providers import base
from .providers.image import OpenAIImage, PollinationsImage
from .providers.script import AnthropicScript, HeuristicScript
from .providers.tts import EdgeTTS, ElevenLabsTTS
from .providers.visual import RenderContext, ReplicateVideo, RunwayVideo, SlideshowVisual

log = logging.getLogger("animator")


class Pipeline:
    def __init__(self, config: Config):
        self.config = config
        self.ff = FFmpeg(config)

    # -- provider registries (free-first order comes from config.yaml) --------
    def _script(self):
        cands = {"anthropic": AnthropicScript(self.config), "heuristic": HeuristicScript(self.config)}
        order = self.config.get("providers", "script", default=["anthropic", "heuristic"])
        return base.select("script", cands, order)

    def _tts(self):
        cands = {"elevenlabs": ElevenLabsTTS(self.config), "edge": EdgeTTS(self.config)}
        order = self.config.get("providers", "tts", default=["elevenlabs", "edge"])
        return base.select("tts", cands, order)

    def _image(self):
        cands = {"openai": OpenAIImage(self.config), "pollinations": PollinationsImage(self.config)}
        order = self.config.get("providers", "image", default=["openai", "pollinations"])
        return base.select("image", cands, order)

    def _visual(self):
        cands = {
            "runway": RunwayVideo(self.config),
            "replicate": ReplicateVideo(self.config),
            "slideshow": SlideshowVisual(self.config),
        }
        order = self.config.get("providers", "visual", default=["runway", "replicate", "slideshow"])
        return base.select("visual", cands, order)

    # -- preflight ------------------------------------------------------------
    def status(self) -> dict:
        """Report the active provider per stage and whether upload is ready."""
        import shutil

        def safe(fn):
            try:
                return fn().name
            except Exception as e:
                return f"<none: {e}>"

        ffmpeg_ok = bool(shutil.which(self.ff.ffmpeg)) or Path(self.ff.ffmpeg).exists()
        yt_secret = self.config.env("YOUTUBE_CLIENT_SECRET") or "client_secret.json"
        yt_token = self.config.env("YOUTUBE_TOKEN_FILE") or "youtube_token.json"
        return {
            "ffmpeg": self.ff.ffmpeg if ffmpeg_ok else "<MISSING — install ffmpeg>",
            "script": safe(self._script),
            "tts": safe(self._tts),
            "image": safe(self._image),
            "visual": safe(self._visual),
            "upload_enabled": bool(self.config.get("upload", "enabled", default=False)),
            "youtube_client_secret": yt_secret if Path(yt_secret).exists() else f"<missing: {yt_secret}>",
            "youtube_token_cached": Path(yt_token).exists(),
            "video_size": f"{self.config.width}x{self.config.height}@{self.config.fps}fps",
        }

    # -- main entry -----------------------------------------------------------
    def run(self, story_path: Path, out_dir: Path | None = None,
            do_upload: bool | None = None) -> Path:
        story_path = Path(story_path)
        story_text = story_path.read_text(encoding="utf-8")
        slug = story_path.stem
        out_dir = Path(out_dir) if out_dir else PROJECT_ROOT / "output"
        workdir = out_dir / f"{slug}_work"
        workdir.mkdir(parents=True, exist_ok=True)

        # 1) Storyboard
        log.info("Stage 1/6: scripting storyboard")
        storyboard = self._script().build(story_text, story_path)
        (workdir / "storyboard.json").write_text(storyboard.to_json())
        log.info("  -> '%s' (%d scenes)", storyboard.title, len(storyboard.scenes))

        # 2) Narration
        log.info("Stage 2/6: narration")
        tts = self._tts()
        for scene in storyboard.scenes:
            audio = workdir / f"scene_{scene.index:03d}.mp3"
            scene.word_timings = tts.synthesize(scene.narration, audio)
            scene.audio_path = audio
            scene.duration = round(self.ff.duration(audio), 3)
            log.info("  scene %d: %.1fs", scene.index, scene.duration)

        # 3) Visuals
        log.info("Stage 3/6: visuals")
        visual = self._visual()
        ctx = RenderContext(
            width=self.config.width, height=self.config.height, fps=self.config.fps,
            ffmpeg=self.ff, workdir=workdir, image_provider=self._image(),
        )
        for scene in storyboard.scenes:
            clip = workdir / f"scene_{scene.index:03d}.mp4"
            visual.render(scene, clip, ctx)
            scene.video_path = clip
            log.info("  scene %d visual ready", scene.index)

        # 4) Captions
        ass_path = None
        if self.config.get("captions", "enabled", default=True):
            log.info("Stage 4/6: captions")
            ass_path = build_ass(storyboard, self.config, workdir / "captions.ass")

        # 5) Assemble
        log.info("Stage 5/6: assembling final video")
        final = out_dir / f"{slug}.mp4"
        Assembler(self.config, self.ff).assemble(storyboard, ass_path, workdir, final)
        log.info("  -> %s (%.1fs)", final, storyboard.total_duration)

        # 6) Upload
        should_upload = self.config.get("upload", "enabled", default=False) if do_upload is None else do_upload
        if should_upload:
            log.info("Stage 6/6: uploading to YouTube")
            from .upload.youtube import upload
            video_id = upload(final, storyboard, self.config)
            log.info("  -> https://youtu.be/%s", video_id)
        else:
            log.info("Stage 6/6: upload skipped (enable in config or pass --upload)")

        return final
