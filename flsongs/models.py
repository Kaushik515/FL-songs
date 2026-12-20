"""Core data types shared by every layer (recognizers, storage, mood, web)."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional


@dataclass
class Song:
    """A song that was identified (or typed in manually)."""

    title: str
    artist: str
    album: Optional[str] = None
    link: Optional[str] = None          # e.g. song.link / Spotify URL from the provider
    source: str = "unknown"             # which recognizer produced it: audd, acrcloud, mock, manual
    heard_at: datetime = field(default_factory=lambda: datetime.now().astimezone())
    place: Optional[str] = None         # free text: "car", "cafe", ...
    mood: Optional[str] = None          # filled by a MoodClassifier or by the user

    def key(self) -> str:
        """Normalised identity used for de-duplication."""
        return f"{self.artist.strip().lower()}::{self.title.strip().lower()}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["heard_at"] = self.heard_at.isoformat(timespec="seconds")
        return d
