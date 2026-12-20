"""ACRCloud identification (https://docs.acrcloud.com).

POST https://<host>/v1/identify with an HMAC-SHA1 signature over
"POST\\n/v1/identify\\n<access_key>\\naudio\\n1\\n<timestamp>".
Status code 0 = match, 1001 = no result.
NOTE: written against ACRCloud's public docs; not yet verified against a live project.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Optional

from ..models import Song
from .base import Recognizer, RecognitionError
from ._http import post_with_retry


def sign(access_key: str, access_secret: str, timestamp: str) -> str:
    to_sign = "\n".join(["POST", "/v1/identify", access_key, "audio", "1", timestamp])
    digest = hmac.new(access_secret.encode(), to_sign.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


class AcrCloudRecognizer(Recognizer):
    name = "acrcloud"

    def __init__(self, host: str, access_key: str, access_secret: str, timeout: float = 30.0):
        if not (host and access_key and access_secret):
            raise ValueError("ACRCLOUD_HOST / ACRCLOUD_ACCESS_KEY / ACRCLOUD_ACCESS_SECRET must be set")
        self._url = f"https://{host}/v1/identify"
        self._key, self._secret, self._timeout = access_key, access_secret, timeout

    def recognize(self, audio: bytes, filename: str = "clip.webm",
                  content_type: str = "audio/webm") -> Optional[Song]:
        ts = str(int(time.time()))
        data = {
            "access_key": self._key,
            "sample_bytes": str(len(audio)),
            "timestamp": ts,
            "signature": sign(self._key, self._secret, ts),
            "data_type": "audio",
            "signature_version": "1",
        }
        resp = post_with_retry(self._url, data=data,
                               files={"sample": (filename, audio, content_type)},
                               timeout=self._timeout)
        try:
            body = resp.json()
        except ValueError as e:
            raise RecognitionError(f"ACRCloud returned non-JSON (HTTP {resp.status_code})") from e

        status = body.get("status") or {}
        code = status.get("code")
        if code == 1001:
            return None
        if code != 0:
            raise RecognitionError(f"ACRCloud error {code}: {status.get('msg')}")

        music = ((body.get("metadata") or {}).get("music") or [])
        if not music:
            return None
        m = music[0]
        artists = ", ".join(a.get("name", "") for a in m.get("artists", []) if a.get("name")) or "?"
        return Song(title=m.get("title") or "?", artist=artists,
                    album=(m.get("album") or {}).get("name"), source=self.name)
