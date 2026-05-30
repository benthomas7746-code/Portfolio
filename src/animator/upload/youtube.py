"""Stage 6 — upload the finished mp4 to YouTube via the Data API v3.

First run opens a browser for OAuth consent and caches a refresh token, so
subsequent uploads are non-interactive (suitable for automation/cron).
"""

from __future__ import annotations

import logging
from pathlib import Path

from ..config import Config
from ..models import Storyboard

log = logging.getLogger("animator")

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def _credentials(config: Config):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    client_secret = config.env("YOUTUBE_CLIENT_SECRET") or "client_secret.json"
    token_file = Path(config.env("YOUTUBE_TOKEN_FILE") or "youtube_token.json")

    creds = None
    if token_file.exists():
        creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not Path(client_secret).exists():
                raise FileNotFoundError(
                    f"YouTube client secret not found at '{client_secret}'. Download an "
                    "OAuth client (Desktop app) from Google Cloud Console and point "
                    "YOUTUBE_CLIENT_SECRET at it."
                )
            flow = InstalledAppFlow.from_client_secrets_file(client_secret, SCOPES)
            creds = flow.run_local_server(port=0)
        token_file.write_text(creds.to_json())
    return creds


def upload(video_path: Path, storyboard: Storyboard, config: Config) -> str:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    privacy = config.get("upload", "privacy", default="private")
    category = str(config.get("upload", "category_id", default="24"))

    youtube = build("youtube", "v3", credentials=_credentials(config))
    body = {
        "snippet": {
            "title": storyboard.title[:100],
            "description": storyboard.description[:4900],
            "tags": storyboard.tags[:30],
            "categoryId": category,
        },
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            log.info("upload progress: %d%%", int(status.progress() * 100))
    video_id = response["id"]
    log.info("uploaded: https://youtu.be/%s", video_id)
    return video_id
