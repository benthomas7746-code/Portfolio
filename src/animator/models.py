"""Data structures passed between pipeline stages."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from pathlib import Path
import json


@dataclass
class Scene:
    """One beat of the story: a narration line plus a visual to show while it plays."""

    index: int
    narration: str               # text spoken by the TTS voice
    visual_prompt: str           # prompt for the text-to-video / image model
    # Filled in by later stages:
    audio_path: Path | None = None
    duration: float = 0.0        # seconds, derived from the narration audio
    video_path: Path | None = None
    # Word-level timing [(word, start_s, end_s)] for caption sync, if available.
    word_timings: list[tuple[str, float, float]] = field(default_factory=list)


@dataclass
class Storyboard:
    """The whole movie plan derived from a single story."""

    title: str
    description: str
    tags: list[str]
    scenes: list[Scene]
    source_path: Path | None = None

    @property
    def total_duration(self) -> float:
        return sum(s.duration for s in self.scenes)

    def to_json(self) -> str:
        def _enc(o):
            if isinstance(o, Path):
                return str(o)
            raise TypeError
        return json.dumps(asdict(self), indent=2, default=_enc)
