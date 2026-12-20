"""Recognizer interface. Add a new provider by subclassing Recognizer and
registering it in flsongs/recognizers/__init__.py."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from ..models import Song


class RecognitionError(RuntimeError):
    """Provider failed (network, auth, quota...). Distinct from 'no match'."""


class Recognizer(ABC):
    name: str = "base"

    @abstractmethod
    def recognize(self, audio: bytes, filename: str = "clip.webm",
                  content_type: str = "audio/webm") -> Optional[Song]:
        """Return a Song if the clip matched, None if nothing matched.
        Raise RecognitionError on provider/transport failure."""
