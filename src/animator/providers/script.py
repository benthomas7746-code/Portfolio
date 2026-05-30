"""Stage 1 — Story -> Storyboard (scene list with narration + visual prompts).

Free path:  HeuristicScript  (sentence splitter, no API)
Paid path:  AnthropicScript  (Claude writes a cinematic scene breakdown)
"""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from pathlib import Path

from ..config import Config
from ..models import Scene, Storyboard

log = logging.getLogger("animator")

WORDS_PER_SECOND = 2.6  # rough spoken-narration pace for scene budgeting

_STOPWORDS = set(
    "the a an and or but of to in on at for with as is was were are be been "
    "his her their its it he she they them we you i my me your our this that "
    "had has have do did not no so if then than into out up down over under".split()
)


def _sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    # Split on sentence enders while keeping them attached.
    parts = re.split(r"(?<=[.!?])\s+", text)
    return [p.strip() for p in parts if p.strip()]


def _derive_tags(text: str, n: int = 8) -> list[str]:
    words = re.findall(r"[a-zA-Z]{4,}", text.lower())
    common = [w for w, _ in Counter(w for w in words if w not in _STOPWORDS).most_common(n)]
    return common or ["story", "animation"]


class HeuristicScript:
    """Free, deterministic storyboard: groups sentences into scenes."""

    name = "heuristic (free)"

    def __init__(self, config: Config):
        self.config = config

    def available(self) -> bool:
        return True

    def build(self, story_text: str, source: Path | None) -> Storyboard:
        target_s = self.config.get("video", "target_scene_seconds", default=6)
        budget = max(8, int(target_s * WORDS_PER_SECOND))  # words per scene

        title, body = self._split_title(story_text, source)

        scenes: list[Scene] = []
        buf: list[str] = []
        count = 0
        for sent in _sentences(body):
            buf.append(sent)
            count += len(sent.split())
            if count >= budget:
                scenes.append(self._scene(len(scenes), " ".join(buf)))
                buf, count = [], 0
        if buf:
            scenes.append(self._scene(len(scenes), " ".join(buf)))
        if not scenes:  # empty story guard
            scenes = [self._scene(0, body.strip() or "A quiet, empty scene.")]

        return Storyboard(
            title=title,
            description=(body.strip()[:480] + " …") if len(body) > 480 else body.strip(),
            tags=_derive_tags(body),
            scenes=scenes,
            source_path=source,
        )

    def _scene(self, idx: int, text: str) -> Scene:
        # Visual prompt: cinematic styling wrapped around the scene's own words.
        prompt = (
            f"Cinematic, atmospheric shot illustrating: {text.strip()} "
            "Highly detailed, dramatic lighting, film still, no text."
        )
        return Scene(index=idx, narration=text.strip(), visual_prompt=prompt)

    def _split_title(self, text: str, source: Path | None) -> tuple[str, str]:
        """If the story opens with a short standalone heading line, use it as the
        title and keep it out of the narration. Otherwise derive one."""
        lines = text.strip().splitlines()
        if len(lines) >= 2:
            first = lines[0].strip()
            rest_starts_blank = not lines[1].strip()
            looks_like_heading = (
                first and len(first.split()) <= 12 and not first.endswith((".", "!", "?"))
            )
            if looks_like_heading and rest_starts_blank:
                return first, "\n".join(lines[1:]).strip()

        # No explicit heading: fall back to filename, then first sentence.
        if source:
            stem = source.stem.replace("_", " ").replace("-", " ").strip()
            if stem and stem.lower() not in {"story", "example"}:
                return stem.title(), text.strip()
        first_sent = _sentences(text)[:1]
        title = (first_sent[0][:70] if first_sent else "Untitled Story").rstrip(".")
        return title, text.strip()


class AnthropicScript:
    """Claude turns the raw story into a director's scene breakdown."""

    name = "anthropic / claude (paid)"
    SYSTEM = (
        "You are a film director and scriptwriter for a faceless YouTube channel "
        "that turns short stories into animated mini-movies. Break the story into "
        "vivid, sequential scenes. Each scene needs (1) a 'narration' line — the "
        "exact words the voiceover speaks, lifted or lightly adapted from the story, "
        "and (2) a 'visual_prompt' — a rich, concrete prompt for an AI text-to-video "
        "model describing one continuous shot (subject, setting, motion, lighting, "
        "mood, camera). Keep visual style consistent across scenes. No on-screen text."
    )

    def __init__(self, config: Config):
        self.config = config
        self.api_key = config.env("ANTHROPIC_API_KEY")

    def available(self) -> bool:
        return bool(self.api_key)

    def build(self, story_text: str, source: Path | None) -> Storyboard:
        import anthropic

        target_s = self.config.get("video", "target_scene_seconds", default=6)
        client = anthropic.Anthropic(api_key=self.api_key)
        tool = {
            "name": "storyboard",
            "description": "Return the structured mini-movie storyboard.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Catchy YouTube title"},
                    "description": {"type": "string", "description": "YouTube description, 1-3 sentences"},
                    "tags": {"type": "array", "items": {"type": "string"}},
                    "scenes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "narration": {"type": "string"},
                                "visual_prompt": {"type": "string"},
                            },
                            "required": ["narration", "visual_prompt"],
                        },
                    },
                },
                "required": ["title", "description", "tags", "scenes"],
            },
        }
        msg = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=4000,
            system=[{
                "type": "text",
                "text": self.SYSTEM,
                "cache_control": {"type": "ephemeral"},  # cache the static director brief
            }],
            tools=[tool],
            tool_choice={"type": "tool", "name": "storyboard"},
            messages=[{
                "role": "user",
                "content": (
                    f"Aim for roughly {target_s} seconds of narration per scene.\n\n"
                    f"STORY:\n{story_text}"
                ),
            }],
        )
        data = next(b.input for b in msg.content if b.type == "tool_use")
        scenes = [
            Scene(index=i, narration=s["narration"], visual_prompt=s["visual_prompt"])
            for i, s in enumerate(data["scenes"])
        ]
        return Storyboard(
            title=data["title"],
            description=data["description"],
            tags=data.get("tags", []),
            scenes=scenes,
            source_path=source,
        )
