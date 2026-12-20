"""Mood hook. Today: manual tags only. Tomorrow: plug in an automatic
classifier (audio features, lyrics model, metadata API) by implementing
MoodClassifier and registering it in build_mood_classifier()."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from .models import Song

# Suggested tags shown in the UI; free text is also accepted.
MOODS = ["happy", "chill", "energetic", "romantic", "sad", "focus", "nostalgic"]


class MoodClassifier(ABC):
    @abstractmethod
    def classify(self, song: Song, audio: Optional[bytes] = None) -> Optional[str]:
        """Return a mood label, or None if unsure."""


class NoMoodClassifier(MoodClassifier):
    def classify(self, song: Song, audio: Optional[bytes] = None) -> Optional[str]:
        return None


def build_mood_classifier(name: str) -> MoodClassifier:
    if name in ("", "none"):
        return NoMoodClassifier()
    raise ValueError(f"Unknown FLSONGS_MOOD '{name}'")


def clean_mood(mood: Optional[str]) -> Optional[str]:
    if not mood:
        return None
    m = "".join(ch for ch in mood.strip().lower() if ch.isalnum() or ch in " -")[:30].strip()
    return m or None
