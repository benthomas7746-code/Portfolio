"""Build an ASS subtitle file (burned into the final video) from scene timings.

Uses real word-level timings when the TTS provider supplies them (edge-tts),
otherwise spreads each scene's words evenly across its duration.
"""

from __future__ import annotations

from pathlib import Path

from .config import Config
from .models import Storyboard

WORDS_PER_LINE = 6


def _fmt(t: float) -> str:
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h:d}:{m:02d}:{s:05.2f}"


def _scene_lines(narration: str, timings, offset: float, duration: float):
    """Yield (start, end, text) caption lines for one scene, in global time."""
    words = narration.split()
    if not words:
        return
    if timings and len(timings) >= len(words) * 0.6:
        spans = [(w, offset + s, offset + e) for (w, s, e) in timings]
    else:  # even split fallback
        step = duration / len(words)
        spans = [(w, offset + i * step, offset + (i + 1) * step) for i, w in enumerate(words)]

    for i in range(0, len(spans), WORDS_PER_LINE):
        chunk = spans[i:i + WORDS_PER_LINE]
        text = " ".join(w for w, _, _ in chunk)
        yield chunk[0][1], chunk[-1][2], text


def build_ass(storyboard: Storyboard, config: Config, out_path: Path) -> Path:
    font = config.get("captions", "font", default="DejaVu Sans")
    size = config.get("captions", "font_size", default=16)
    primary = config.get("captions", "primary_color", default="&H00FFFFFF")
    outline = config.get("captions", "outline_color", default="&H00000000")
    margin_v = config.get("captions", "margin_v", default=220)
    w, h = config.width, config.height

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV
Style: Default,{font},{size},{primary},{outline},&H64000000,1,1,3,1,2,40,40,{margin_v}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, Effect, Text
"""

    events = []
    offset = 0.0
    for scene in storyboard.scenes:
        for start, end, text in _scene_lines(
            scene.narration, scene.word_timings, offset, scene.duration
        ):
            safe = text.replace("\n", " ").strip()
            events.append(f"Dialogue: 0,{_fmt(start)},{_fmt(end)},Default,,0,0,0,,{safe}")
        offset += scene.duration

    out_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out_path
