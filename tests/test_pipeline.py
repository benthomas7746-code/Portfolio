"""Offline unit tests for the deterministic parts of the pipeline.

No network or API keys required. Run: python -m pytest  (or python -m unittest).
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from animator.config import Config
from animator.captions import build_ass
from animator.models import Scene, Storyboard
from animator.providers.script import HeuristicScript


class TestHeuristicScript(unittest.TestCase):
    def setUp(self):
        self.cfg = Config.load()
        self.sut = HeuristicScript(self.cfg)

    def test_detects_heading_as_title(self):
        text = "My Great Title\n\nFirst sentence here. Second sentence here."
        sb = self.sut.build(text, None)
        self.assertEqual(sb.title, "My Great Title")
        self.assertNotIn("My Great Title", sb.scenes[0].narration)

    def test_no_heading_uses_first_sentence(self):
        text = "A wolf walked into the cold forest at night. It was hungry."
        sb = self.sut.build(text, None)
        self.assertTrue(sb.title.lower().startswith("a wolf"))

    def test_splits_into_multiple_scenes(self):
        text = "Title\n\n" + " ".join(f"Sentence number {i} here." for i in range(40))
        sb = self.sut.build(text, None)
        self.assertGreater(len(sb.scenes), 1)
        for s in sb.scenes:
            self.assertTrue(s.visual_prompt)
            self.assertTrue(s.narration)

    def test_empty_story_is_safe(self):
        sb = self.sut.build("", None)
        self.assertEqual(len(sb.scenes), 1)


class TestCaptions(unittest.TestCase):
    def test_builds_ass_with_even_split(self):
        cfg = Config.load()
        scenes = [
            Scene(index=0, narration="one two three four five six seven", visual_prompt="x", duration=4.0),
            Scene(index=1, narration="alpha beta gamma", visual_prompt="y", duration=2.0),
        ]
        sb = Storyboard(title="t", description="d", tags=[], scenes=scenes)
        out = Path("/tmp/_test_caps.ass")
        build_ass(sb, cfg, out)
        content = out.read_text()
        self.assertIn("[Events]", content)
        self.assertIn("Dialogue:", content)
        # First scene wraps at 6 words -> 2 lines; second -> 1 line; total 3.
        self.assertEqual(content.count("Dialogue:"), 3)


class TestProviderSelection(unittest.TestCase):
    def test_free_providers_always_available(self):
        from animator.providers.tts import EdgeTTS
        from animator.providers.image import PollinationsImage
        from animator.providers.visual import SlideshowVisual
        cfg = Config.load()
        self.assertTrue(EdgeTTS(cfg).available())
        self.assertTrue(PollinationsImage(cfg).available())
        self.assertTrue(SlideshowVisual(cfg).available())

    def test_paid_providers_gated_on_keys(self):
        import os
        from animator.providers.tts import ElevenLabsTTS
        cfg = Config.load()
        # With no key in env, the paid provider must report unavailable.
        if not os.environ.get("ELEVENLABS_API_KEY"):
            self.assertFalse(ElevenLabsTTS(cfg).available())


if __name__ == "__main__":
    unittest.main()
