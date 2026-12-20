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


class MarkdownSongStore(SongStore):
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def _ensure(self) -> None:
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(HEADER, encoding="utf-8")

    def add(self, song: Song) -> None:
        with self._lock:
            self._ensure()
            with self.path.open("a", encoding="utf-8") as f:
                f.write(_render(song) + "\n")

    def all(self) -> List[Song]:
        if not self.path.exists():
            return []
        return [s for s in map(_parse, self.path.read_text(encoding="utf-8").splitlines()) if s]

    def set_mood(self, index: int, mood: Optional[str]) -> Song:
        """Rewrite the index-th song line (0-based, file order) with a new mood."""
        with self._lock:
            lines = self.path.read_text(encoding="utf-8").splitlines()
            seen = -1
            for i, line in enumerate(lines):
                song = _parse(line)
                if song is None:
                    continue
                seen += 1
                if seen == index:
                    song.mood = mood
                    lines[i] = _render(song)
                    tmp = self.path.with_suffix(".tmp")
                    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
                    tmp.replace(self.path)  # atomic swap so a crash can't truncate the list
                    return song
            raise IndexError(index)
