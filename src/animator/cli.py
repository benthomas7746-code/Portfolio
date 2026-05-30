"""Command-line entry point.

    python -m animator make stories/example.md          # render only
    python -m animator make stories/example.md --upload  # render + upload
    python -m animator batch stories/                    # process a whole folder
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .config import Config
from .pipeline import Pipeline


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(message)s",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="animator", description="Story -> animated YouTube mini-movie.")
    parser.add_argument("-c", "--config", help="Path to config.yaml")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_make = sub.add_parser("make", help="Render one story file into a video.")
    p_make.add_argument("story", help="Path to a .txt/.md story file")
    p_make.add_argument("--upload", action="store_true", help="Upload result to YouTube")
    p_make.add_argument("--no-upload", action="store_true", help="Force-skip upload")
    p_make.add_argument("-o", "--out", help="Output directory")

    p_batch = sub.add_parser("batch", help="Render every story in a folder.")
    p_batch.add_argument("folder", help="Folder containing story files")
    p_batch.add_argument("--upload", action="store_true")
    p_batch.add_argument("-o", "--out", help="Output directory")

    sub.add_parser("check", help="Show which provider is active at each stage.")

    args = parser.parse_args(argv)
    _setup_logging(args.verbose)
    config = Config.load(args.config)
    pipeline = Pipeline(config)

    if args.cmd == "check":
        logging.getLogger("animator").setLevel(logging.WARNING)  # avoid duplicate logs
        print("Pipeline configuration (active provider per stage):\n")
        for k, v in pipeline.status().items():
            print(f"  {k:24} {v}")
        print("\nFree providers run with no keys. Add keys in .env to upgrade a stage.")
        return 0

    if args.cmd == "make":
        upload = True if args.upload else (False if args.no_upload else None)
        out = pipeline.run(Path(args.story), args.out, do_upload=upload)
        print(f"\nDone: {out}")
        return 0

    if args.cmd == "batch":
        folder = Path(args.folder)
        stories = sorted(p for p in folder.iterdir() if p.suffix.lower() in {".txt", ".md"})
        if not stories:
            print(f"No .txt/.md stories found in {folder}", file=sys.stderr)
            return 1
        for story in stories:
            print(f"\n=== {story.name} ===")
            pipeline.run(story, args.out, do_upload=args.upload or None)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
