"""Song storage. MarkdownSongStore writes a human-readable list, one line per song,
with a hidden JSON payload per line so the file can be parsed back reliably
(for mood re-tagging, exports, or migrating to a database later).

Line format:
- 2026-12-20 17:10 — **Title** — Artist _(Album)_ · 📍 car · mood: chill · [link](url) <!-- {...json...} -->
"""
from __future__ import annotations

import json
import re
import threading
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from .models import Song

HEADER = "# FL Songs\n\nSongs I heard and liked. Newest at the bottom.\n\n"
_META = re.compile(r"<!--\s*(\{.*\})\s*-->\s*$")


class SongStore(ABC):
    @abstractmethod
    def add(self, song: Song) -> None: ...

    @abstractmethod
    def all(self) -> List[Song]: ...

    @abstractmethod
    def set_mood(self, index: int, mood: Optional[str]) -> Song: ...

    def last(self) -> Optional[Song]:
        songs = self.all()
        return songs[-1] if songs else None


def _md_escape(text: str) -> str:
    return re.sub(r"([*_`\[\]<>|])", r"\\\1", text.replace("\n", " "))


def _render(song: Song) -> str:
    parts = [f"- {song.heard_at.strftime('%Y-%m-%d %H:%M')} — **{_md_escape(song.title)}** — {_md_escape(song.artist)}"]
    if song.album:
        parts[0] += f" _({_md_escape(song.album)})_"
    if song.place:
        parts.append(f"📍 {_md_escape(song.place)}")
    parts.append(f"mood: {_md_escape(song.mood) if song.mood else '—'}")
    if song.link and song.link.startswith(("http://", "https://")):
        parts.append(f"[link]({song.link.replace(')', '%29')})")
    meta = json.dumps(song.to_dict(), ensure_ascii=False).replace("--", "\\u002d\\u002d")
    return " · ".join(parts) + f" <!-- {meta} -->"


def _parse(line: str) -> Optional[Song]:
    m = _META.search(line)
    if not m:
        return None
    try:
        d = json.loads(m.group(1))
        d["heard_at"] = datetime.fromisoformat(d["heard_at"])
        return Song(**d)
    except (ValueError, TypeError, KeyError):
        return None


def _append(text: str, song: Song) -> str:
    text = text or HEADER
    if not text.endswith("\n"):
        text += "\n"
    return text + _render(song) + "\n"


def _with_mood(text: str, index: int, mood: Optional[str]) -> tuple[str, Song]:
    """Return text with the index-th song line (0-based, file order) re-rendered with a new mood."""
    lines = text.splitlines()
    seen = -1
    for i, line in enumerate(lines):
        song = _parse(line)
        if song is None:
            continue
        seen += 1
        if seen == index:
            song.mood = mood
            lines[i] = _render(song)
            return "\n".join(lines) + "\n", song
    raise IndexError(index)


class TextSongStore(SongStore):
    """A store whose whole list is one Markdown text blob. Subclasses only load/save text,
    so the line format stays identical whether it lives on disk or in a GitHub repo."""

    def __init__(self) -> None:
        self._lock = threading.Lock()

    @abstractmethod
    def _load(self) -> str:
        """Current text ('' if the list doesn't exist yet)."""

    @abstractmethod
    def _save(self, text: str, message: str) -> None: ...

    def _update(self, fn, message: str):
        """Apply fn(text) -> (new_text, result) under the lock and save. Subclasses may retry."""
        with self._lock:
            new_text, result = fn(self._load())
            self._save(new_text, message)
            return result

    def add(self, song: Song) -> None:
        self._update(lambda t: (_append(t, song), None), f"Add {song.artist} - {song.title}")

    def all(self) -> List[Song]:
        return [s for s in map(_parse, self._load().splitlines()) if s]

    def set_mood(self, index: int, mood: Optional[str]) -> Song:
        return self._update(lambda t: _with_mood(t, index, mood), f"Set mood of song {index} to {mood or 'none'}")


class MarkdownSongStore(TextSongStore):
    """Local file (default). Fine on a laptop; NOT on Render's free plan, whose disk is wiped on restart."""

    def __init__(self, path: Path):
        super().__init__()
        self.path = Path(path)

    def _load(self) -> str:
        return self.path.read_text(encoding="utf-8") if self.path.exists() else ""

    def _save(self, text: str, message: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(self.path)  # atomic swap so a crash can't truncate the list
