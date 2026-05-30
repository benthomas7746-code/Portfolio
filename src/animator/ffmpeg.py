"""Thin wrappers around ffmpeg/ffprobe so the rest of the code stays readable."""

from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

from .config import Config

log = logging.getLogger("animator")


class FFmpeg:
    def __init__(self, config: Config):
        self.ffmpeg = config.ffmpeg
        self.ffprobe = config.ffprobe

    def run(self, args: list[str]) -> None:
        cmd = [self.ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *args]
        log.debug("ffmpeg %s", " ".join(args))
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg failed:\n{proc.stderr.strip()}")

    def duration(self, path: Path) -> float:
        proc = subprocess.run(
            [self.ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "json", str(path)],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"ffprobe failed:\n{proc.stderr.strip()}")
        return float(json.loads(proc.stdout)["format"]["duration"])

    def ken_burns(self, image: Path, out: Path, duration: float,
                  w: int, h: int, fps: int) -> None:
        """Slow zoom/pan on a still image -> a motion clip of `duration` seconds."""
        frames = max(1, int(duration * fps))
        # Oversample to 1.2x then zoompan in so motion is smooth, then fit to canvas.
        vf = (
            f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,"
            f"crop={w*2}:{h*2},"
            f"zoompan=z='min(zoom+0.0008,1.15)':d={frames}:"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps={fps},"
            f"setsar=1"
        )
        self.run([
            "-loop", "1", "-i", str(image),
            "-t", f"{duration:.3f}", "-vf", vf,
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps),
            str(out),
        ])

    def thumbnail(self, video: Path, out: Path, at_seconds: float = 1.0) -> None:
        """Grab a single frame from the video to use as a YouTube thumbnail."""
        self.run(["-ss", f"{at_seconds:.2f}", "-i", str(video),
                  "-frames:v", "1", "-q:v", "3", str(out)])

    def to_jpeg(self, src: Path, out: Path, quality: int = 4) -> None:
        """Re-encode an image to JPEG (quality 2=best..31=worst) to shrink it."""
        self.run(["-i", str(src), "-q:v", str(quality), str(out)])

    def gradient_frame(self, out: Path, w: int, h: int, seed: int) -> None:
        """Generate a deterministic two-tone gradient still as a visual fallback."""
        hues = [("#1a2a6c", "#b21f1f"), ("#0f2027", "#2c5364"),
                ("#42275a", "#734b6d"), ("#000428", "#004e92")]
        c0, c1 = hues[seed % len(hues)]
        self.run([
            "-f", "lavfi",
            "-i", f"gradients=s={w}x{h}:c0={c0}:c1={c1}:type=linear:d=1",
            "-frames:v", "1", str(out),
        ])

    def fit_clip(self, src: Path, out: Path, duration: float,
                 w: int, h: int, fps: int) -> None:
        """Scale/pad an arbitrary video to the canvas and trim/loop to `duration`."""
        vf = (
            f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}"
        )
        self.run([
            "-stream_loop", "-1", "-i", str(src),
            "-t", f"{duration:.3f}", "-vf", vf,
            "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps),
            str(out),
        ])

    def mux_audio(self, video: Path, audio: Path, out: Path) -> None:
        """Attach a scene's narration audio to its (silent) visual clip."""
        self.run([
            "-i", str(video), "-i", str(audio),
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-map", "0:v:0", "-map", "1:a:0", "-shortest",
            str(out),
        ])
