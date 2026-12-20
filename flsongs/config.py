"""Settings come from environment variables (optionally a local .env file).
Secrets never live in code; see .env.example."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    recognizer: str = "mock"
    songs_file: Path = PROJECT_ROOT / "data" / "songs.md"
    dedupe_minutes: int = 10
    mood_classifier: str = "none"
    audd_api_token: str = ""
    acr_host: str = ""
    acr_access_key: str = ""
    acr_access_secret: str = ""
    max_clip_bytes: int = 5 * 1024 * 1024
    storage: str = "file"               # file | github
    github_token: str = ""
    github_repo: str = ""               # owner/repo (keep it private)
    github_path: str = "songs.md"
    github_branch: str = "main"
    commit_name: str = ""               # optional author for the app's GitHub commits
    commit_email: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(PROJECT_ROOT / ".env")
        e = os.environ.get
        return cls(
            recognizer=e("FLSONGS_RECOGNIZER", "mock").strip().lower(),
            songs_file=Path(e("FLSONGS_FILE", str(PROJECT_ROOT / "data" / "songs.md"))),
            dedupe_minutes=int(e("FLSONGS_DEDUPE_MINUTES", "10")),
            mood_classifier=e("FLSONGS_MOOD", "none").strip().lower(),
            audd_api_token=e("AUDD_API_TOKEN", ""),
            acr_host=e("ACRCLOUD_HOST", ""),
            acr_access_key=e("ACRCLOUD_ACCESS_KEY", ""),
            acr_access_secret=e("ACRCLOUD_ACCESS_SECRET", ""),
            storage=e("FLSONGS_STORAGE", "file").strip().lower(),
            github_token=e("GITHUB_TOKEN", ""),
            github_repo=e("FLSONGS_GITHUB_REPO", "").strip(),
            github_path=e("FLSONGS_GITHUB_PATH", "songs.md").strip(),
            github_branch=e("FLSONGS_GITHUB_BRANCH", "main").strip(),
            commit_name=e("FLSONGS_COMMIT_NAME", "").strip(),
            commit_email=e("FLSONGS_COMMIT_EMAIL", "").strip(),
        )
