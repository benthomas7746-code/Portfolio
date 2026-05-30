"""Stage 5 — assemble scene clips + narration + captions + music into one mp4."""

from __future__ import annotations

import logging
import random
from pathlib import Path

from .config import Config
from .ffmpeg import FFmpeg
from .models import Storyboard

log = logging.getLogger("animator")


def _escape_ass_path(p: Path) -> str:
    # ffmpeg filtergraph escaping for the subtitles/ass filter argument.
    s = str(p)
    return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _pick_music(config: Config) -> Path | None:
    if not config.get("music", "enabled", default=True):
        return None
    music_dir = Path(__file__).resolve().parents[2] / "assets" / "music"
    tracks = [p for p in music_dir.glob("*") if p.suffix.lower() in {".mp3", ".m4a", ".wav", ".ogg"}]
    return random.choice(tracks) if tracks else None


class Assembler:
    def __init__(self, config: Config, ffmpeg: FFmpeg):
        self.config = config
        self.ff = ffmpeg

    def assemble(self, storyboard: Storyboard, ass_path: Path | None,
                 workdir: Path, out_path: Path) -> Path:
        # 1) Give each scene clip its narration track.
        av_clips: list[Path] = []
        for scene in storyboard.scenes:
            av = workdir / f"scene_{scene.index:03d}_av.mp4"
            self.ff.mux_audio(scene.video_path, scene.audio_path, av)
            av_clips.append(av)

        # 2) Concatenate (identical encode params -> stream copy is safe).
        listing = workdir / "concat.txt"
        listing.write_text("".join(f"file '{c.resolve()}'\n" for c in av_clips))
        joined = workdir / "joined.mp4"
        self.ff.run(["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(joined)])

        # 3) Burn captions and mix background music in a final pass.
        music = _pick_music(self.config)
        vol = self.config.get("music", "volume", default=0.12)
        args = ["-i", str(joined)]
        if music:
            args += ["-stream_loop", "-1", "-i", str(music)]

        filters = []
        if ass_path:
            filters.append(f"[0:v]ass='{_escape_ass_path(ass_path)}'[v]")
            vmap = "[v]"
        else:
            vmap = "0:v"

        if music:
            filters.append(f"[1:a]volume={vol}[m]")
            filters.append("[0:a][m]amix=inputs=2:duration=first:dropout_transition=0[a]")
            amap = "[a]"
        else:
            amap = "0:a"

        if filters:
            args += ["-filter_complex", ";".join(filters)]
        args += ["-map", vmap, "-map", amap,
                 "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "192k", "-shortest", str(out_path)]
        self.ff.run(args)
        return out_path
