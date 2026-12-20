"""FastAPI app: phone-friendly page + JSON API.

Endpoints
  GET    /                      page (installable PWA)
  GET    /api/info              recognizer name + suggested moods
  GET    /api/songs             all songs (file order)
  POST   /api/identify          multipart: audio (clip), place?, mood?
  POST   /api/songs             json {title, artist, place?, mood?}  (manual add)
  PATCH  /api/songs/{i}/mood    json {mood}
"""
from __future__ import annotations

import hmac
import logging
import os
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..config import Settings
from ..mood import MOODS, clean_mood
from ..recognizers import RecognitionError
from ..service import SongService

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"
ALLOWED_AUDIO = ("audio/", "video/webm", "application/octet-stream")


class ManualSong(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    artist: str = Field(default="", max_length=200)
    place: Optional[str] = Field(default=None, max_length=40)
    mood: Optional[str] = Field(default=None, max_length=30)


class MoodIn(BaseModel):
    mood: Optional[str] = Field(default=None, max_length=30)


def create_app(settings: Optional[Settings] = None, service: Optional[SongService] = None) -> FastAPI:
    settings = settings or Settings.from_env()
    service = service or SongService.from_settings(settings)
    access_token = os.environ.get("FLSONGS_ACCESS_TOKEN", "")

    app = FastAPI(title="FL Songs", docs_url=None, redoc_url=None)

    try:
        from ..storage_github import GitHubStoreError

        @app.exception_handler(GitHubStoreError)
        async def storage_failed(_req, exc: GitHubStoreError):
            log.error("storage failed: %s", exc)
            return JSONResponse(status_code=502, content={"detail": f"Saving the list failed: {exc}"})
    except ImportError:  # pragma: no cover
        pass

    def check_token(x_access_token: str = Header(default="")) -> None:
        # Optional shared code so other devices on the same Wi-Fi can't write to your list.
        if access_token and not hmac.compare_digest(x_access_token, access_token):
            raise HTTPException(401, "access code required")

    @app.get("/api/info")
    def info():
        return {"recognizer": service.recognizer.name, "moods": MOODS, "needs_code": bool(access_token)}

    @app.get("/api/songs", dependencies=[Depends(check_token)])
    def songs():
        return [s.to_dict() for s in service.store.all()]

    @app.post("/api/identify", dependencies=[Depends(check_token)])
    async def identify(audio: UploadFile = File(...), place: str = Form(""), mood: str = Form("")):
        ctype = (audio.content_type or "application/octet-stream").split(";")[0]
        if not ctype.startswith(ALLOWED_AUDIO):
            raise HTTPException(415, f"unsupported content type {ctype}")
        data = await audio.read(settings.max_clip_bytes + 1)
        if len(data) > settings.max_clip_bytes:
            raise HTTPException(413, "clip too large")
        if not data:
            raise HTTPException(400, "empty clip")
        try:
            res = service.identify(data, audio.filename or "clip.webm", ctype, place, mood)
        except RecognitionError as e:
            log.error("recognition failed: %s", e)
            raise HTTPException(502, f"recognition service failed: {e}")
        return {"status": res.status, "song": res.song.to_dict() if res.song else None}

    @app.post("/api/songs", dependencies=[Depends(check_token)])
    def add_manual(body: ManualSong):
        res = service.add_manual(body.title, body.artist, body.place, body.mood)
        return {"status": res.status, "song": res.song.to_dict() if res.song else None}

    @app.patch("/api/songs/{index}/mood", dependencies=[Depends(check_token)])
    def set_mood(index: int, body: MoodIn):
        try:
            return service.store.set_mood(index, clean_mood(body.mood)).to_dict()
        except (IndexError, FileNotFoundError):
            raise HTTPException(404, "song not found")

    # Service worker must be served from the root to control the whole app.
    @app.get("/sw.js", include_in_schema=False)
    def sw():
        return FileResponse(STATIC / "sw.js", media_type="text/javascript",
                            headers={"Cache-Control": "no-cache"})

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def manifest():
        return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
