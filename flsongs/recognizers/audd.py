"""AudD music recognition (https://docs.audd.io).

Request: multipart POST to https://api.audd.io/ with api_token + file (+ return=spotify).
Success: {"status": "success", "result": {artist, title, album, release_date, label,
          timecode, song_link, spotify?} | null}
Error:   {"status": "error", "error": {"error_code": int, "error_message": str}}
Shapes verified live on 2026-12-20 with AudD's public "test" token.
AudD analyses the first ~12 s; recommended clip length is 2-12 s; max 10 MB.
"""
from __future__ import annotations

import logging
from typing import Optional

from ..models import Song
from .base import Recognizer, RecognitionError
from ._http import post_with_retry

log = logging.getLogger(__name__)
AUDD_URL = "https://api.audd.io/"
PUBLIC_TEST_TOKEN = "test"  # AudD's shared demo token: ~10 requests/day, no account needed

# Codes that mean "couldn't hear a song in this clip" -> treat as no match, not a failure.
NO_MATCH_CODES = {300}
TOKEN_HINTS = {
    900: "AudD token is invalid or inactive. Check AUDD_API_TOKEN in .env and your plan on dashboard.audd.io.",
    901: "AudD needs an API token (the free limit without one is used up). Set AUDD_API_TOKEN in .env.",
    902: "AudD quota used up for this token. Check your plan on dashboard.audd.io.",
}


class AuddRecognizer(Recognizer):
    name = "audd"

    def __init__(self, api_token: str = "", timeout: float = 30.0):
        if not api_token:
            log.warning("AUDD_API_TOKEN not set: using AudD's public 'test' token "
                        "(about 10 requests/day). Add your own token to .env for real use.")
            api_token = PUBLIC_TEST_TOKEN
        self._token = api_token
        self._timeout = timeout

    @property
    def using_test_token(self) -> bool:
        return self._token == PUBLIC_TEST_TOKEN

    def recognize(self, audio: bytes, filename: str = "clip.wav",
                  content_type: str = "audio/wav") -> Optional[Song]:
        resp = post_with_retry(
            AUDD_URL,
            data={"api_token": self._token, "return": "spotify"},
            files={"file": (filename, audio, content_type)},
            timeout=self._timeout,
        )
        try:
            body = resp.json()
        except ValueError as e:
            raise RecognitionError(f"AudD returned non-JSON (HTTP {resp.status_code})") from e
        return parse_response(body)


def parse_response(body: dict) -> Optional[Song]:
    if body.get("status") != "success":
        err = body.get("error") if isinstance(body.get("error"), dict) else {}
        code = err.get("error_code")
        if code in NO_MATCH_CODES:
            log.info("AudD could not fingerprint the clip (code %s): treating as no match", code)
            return None
        hint = TOKEN_HINTS.get(code) or f"AudD error {code}: {err.get('error_message') or 'unknown error'}"
        raise RecognitionError(hint)

    r = body.get("result")
    if not r:  # null or empty list = no match
        return None
    spotify_url = (((r.get("spotify") or {}).get("external_urls")) or {}).get("spotify")
    return Song(title=r.get("title") or "?", artist=r.get("artist") or "?",
                album=r.get("album"), link=spotify_url or r.get("song_link"), source="audd")
