# Faceless YouTube Animator

Turn a written story into an animated **mini-movie** and (optionally) upload it
straight to YouTube — fully automated. Drop a story in, get a narrated,
captioned, music-scored video out.

```
story.md ─► Script ─► Narration ─► Visuals ─► Captions ─► Assemble ─► Upload
            (LLM)      (TTS)        (AI video)  (burned-in)  (ffmpeg)    (YouTube)
```

## Free-first by design

Every stage has a chain of providers. The pipeline **always tries the free
provider first** and only reaches for a paid one when you've supplied its API
key. With zero keys it still produces a complete, captioned, narrated video.

| Stage | Free (default) | Paid (used if key set) |
|-------|----------------|------------------------|
| Script / storyboard | Heuristic sentence splitter | **Claude** (cinematic scene breakdown) |
| Narration (TTS) | **edge-tts** (Microsoft neural voices) | **ElevenLabs** |
| Visuals | **Pollinations** still + Ken Burns motion | **Runway** (gen4_turbo/gen4.5), **Replicate** text-to-video |
| Captions | Burned-in, word-synced (ffmpeg) | — |
| Music | Your royalty-free tracks in `assets/music/` | — |
| Upload | — | **YouTube Data API v3** |

You asked for true AI text-to-video with full auto-upload — that's the Runway/
Replicate + YouTube path. Add those keys and the same command produces motion
video and publishes it. Leave them out and you get the free slideshow-with-
motion version to prototype your channel at no cost.

## Setup

```bash
# 1. System dependency: ffmpeg must be on PATH (or in ~/.local/bin).
#    macOS: brew install ffmpeg   |   Debian/Ubuntu: apt install ffmpeg

# 2. Install
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[full]"      # or: pip install -r requirements.txt

# 3. Configure (optional — only the keys you have)
cp .env.example .env          # add ANTHROPIC / ELEVENLABS / RUNWAY / etc.
```

## Use

```bash
# Show which provider is active at each stage given your current keys
animator check

# Render one story to output/example.mp4 (free path, no keys needed)
animator make stories/example.md

# Render and upload to YouTube
animator make stories/example.md --upload

# Process every story in a folder
animator batch stories/ --upload
```

Outputs land in `output/<name>.mp4`. Intermediate files (per-scene audio/video,
storyboard JSON, captions) stay in `output/<name>_work/` for inspection.

## Configuration

`config.yaml` controls resolution (defaults to vertical 1080×1920 for Shorts),
fps, voice, caption style, music volume, the **provider preference order** for
each stage, and YouTube upload privacy. Edit it freely.

Secrets live in `.env` (never committed). See `.env.example` for every key.

## YouTube upload setup

1. In [Google Cloud Console](https://console.cloud.google.com/): create a
   project, enable **YouTube Data API v3**, configure an OAuth consent screen,
   and create an **OAuth client ID → Desktop app**.
2. Download the client secret JSON, save it as `client_secret.json` in the repo
   root (or point `YOUTUBE_CLIENT_SECRET` at it).
3. First `--upload` opens a browser for consent and caches a refresh token in
   `youtube_token.json`; later uploads are non-interactive.

Videos upload as **private** by default — change `upload.privacy` in
`config.yaml` to `unlisted` or `public` when you're confident in the output.

## Writing stories

Plain `.txt` or `.md`. Put a short heading on the first line followed by a blank
line and it becomes the video title (and is kept out of the narration):

```
The Lighthouse Keeper's Last Night

On a jagged cliff at the edge of the world stood an old stone lighthouse...
```

See `stories/example.md`.

## How visuals work without paid keys

The free path generates one AI still image per scene (Pollinations) and applies
a slow Ken Burns zoom so the "movie" has motion. Add a `REPLICATE_API_TOKEN`
or `RUNWAY_API_KEY` and each scene becomes a real generated **video clip**
instead — no other changes needed. Runway animates an AI seed frame
(image-to-video, `gen4_turbo` by default); Replicate runs an open text-to-video
model (`lightricks/ltx-video` by default).

Tune the text-to-video models in `config.yaml` under `providers:` —
`replicate_model`, `replicate_input` (extra model params), and `runway_model`.
Generated clips are a fixed length; the pipeline loops/trims each to match its
scene's narration automatically.

## Cost & quality notes

- **Free path:** $0. Good for prototyping voice, pacing, and captions.
- **Claude script** (~cents/video): much stronger scene direction and titles.
- **ElevenLabs** narration: most natural voice.
- **Runway Gen-3 / Replicate**: real motion video; priced per second of output —
  the main cost. Start with short stories.

## Project layout

```
src/animator/
  pipeline.py        orchestrates the 6 stages
  config.py          config.yaml + .env loading, ffmpeg discovery
  models.py          Scene / Storyboard dataclasses
  ffmpeg.py          ffmpeg/ffprobe wrappers (Ken Burns, fit, mux)
  captions.py        word-synced ASS subtitle builder
  assembly.py        concat + caption burn + music mix
  providers/
    base.py          free-first provider selection
    script.py        heuristic + Claude
    tts.py           edge-tts + ElevenLabs
    image.py         Pollinations + OpenAI (for the slideshow fallback)
    visual.py        slideshow + Replicate + Runway
  upload/youtube.py  YouTube Data API v3 upload
```
