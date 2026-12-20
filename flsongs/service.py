"""Orchestration: clip -> recognizer -> mood -> de-dupe -> store.
Web and CLI both go through this, so behaviour stays identical."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from .config import Settings
from .models import Song
from .mood import MoodClassifier, build_mood_classifier, clean_mood
from .recognizers import Recognizer, build_recognizer
from .storage import MarkdownSongStore, SongStore

log = logging.getLogger(__name__)


def build_store(s: Settings) -> SongStore:
    if s.storage == "file":
        return MarkdownSongStore(s.songs_file)
    if s.storage == "github":
        from .storage_github import GitHubSongStore
        return GitHubSongStore(s.github_token, s.github_repo, s.github_path, s.github_branch,
                               commit_name=s.commit_name, commit_email=s.commit_email)
    raise ValueError(f"Unknown FLSONGS_STORAGE '{s.storage}' (use file or github)")


@dataclass
class Result:
    status: str               # "added" | "duplicate" | "no_match"
    song: Optional[Song] = None


class SongService:
    def __init__(self, recognizer: Recognizer, store: SongStore,
                 mood: MoodClassifier, dedupe_minutes: int = 10):
        self.recognizer, self.store, self.mood = recognizer, store, mood
        self.dedupe = timedelta(minutes=dedupe_minutes)

    @classmethod
    def from_settings(cls, s: Settings) -> "SongService":
        return cls(build_recognizer(s), build_store(s),
                   build_mood_classifier(s.mood_classifier), s.dedupe_minutes)

    def _is_duplicate(self, song: Song) -> bool:
        last = self.store.last()
        return bool(last and last.key() == song.key()
                    and song.heard_at - last.heard_at < self.dedupe)

    def save(self, song: Song, audio: Optional[bytes] = None) -> Result:
        if self._is_duplicate(song):
            log.info("duplicate within window, skipped: %s", song.key())
            return Result("duplicate", song)
        if not song.mood:
            song.mood = clean_mood(self.mood.classify(song, audio))
        self.store.add(song)
        log.info("added: %s — %s (%s)", song.artist, song.title, song.source)
        return Result("added", song)

    def identify(self, audio: bytes, filename: str, content_type: str,
                 place: Optional[str] = None, mood: Optional[str] = None) -> Result:
        song = self.recognizer.recognize(audio, filename, content_type)
        if song is None:
            return Result("no_match")
        song.place = (place or "").strip()[:40] or None
        song.mood = clean_mood(mood)
        return self.save(song, audio)

    def add_manual(self, title: str, artist: str, place: Optional[str] = None,
                   mood: Optional[str] = None) -> Result:
        title, artist = title.strip()[:200], artist.strip()[:200]
        if not title:
            raise ValueError("title is required")
        song = Song(title=title, artist=artist or "?", source="manual",
                    place=(place or "").strip()[:40] or None, mood=clean_mood(mood))
        return self.save(song)
