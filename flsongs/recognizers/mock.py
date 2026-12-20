"""Offline recognizer for development/tests: always 'recognizes' a fixed song
(or nothing, if the clip is empty). Never sends audio anywhere."""
from __future__ import annotations

from typing import Optional

from ..models import Song
from .base import Recognizer


class MockRecognizer(Recognizer):
    name = "mock"

    def __init__(self, title: str = "Test Song", artist: str = "Test Artist"):
        self.title, self.artist = title, artist

    def recognize(self, audio: bytes, filename: str = "clip.webm",
                  content_type: str = "audio/webm") -> Optional[Song]:
        if not audio:
            return None
        return Song(title=self.title, artist=self.artist, album="Mock Album", source=self.name)
