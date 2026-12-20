"""Keep the song list as a Markdown file in a (private) GitHub repo, one commit per change.

Free, survives Render free-plan restarts, and the list stays readable on github.com.
Uses the GitHub REST "repository contents" API:
  GET /repos/{owner}/{repo}/contents/{path}?ref={branch}  -> {content (base64), sha}
  PUT /repos/{owner}/{repo}/contents/{path}               <- {message, content, sha?, branch}
A stale sha is rejected (409/422); we then re-read and re-apply the change.
Token: a fine-grained personal access token limited to the data repo with
"Contents: Read and write". It is only ever sent to api.github.com.
Note: the contents API returns inline content only for files up to 1 MB (~2,000+ songs).
"""
from __future__ import annotations

import base64
import logging
import time
from typing import Optional

import httpx

from .storage import TextSongStore

log = logging.getLogger(__name__)
API = "https://api.github.com"


class GitHubStoreError(RuntimeError):
    pass


class _Conflict(Exception):
    pass


class GitHubSongStore(TextSongStore):
    def __init__(self, token: str, repo: str, path: str = "songs.md", branch: str = "main",
                 cache_seconds: float = 30.0, client: Optional[httpx.Client] = None,
                 commit_name: str = "", commit_email: str = ""):
        if not token or not repo or "/" not in repo:
            raise ValueError("GITHUB_TOKEN and FLSONGS_GITHUB_REPO (owner/repo) must be set for FLSONGS_STORAGE=github")
        super().__init__()
        self._url = f"{API}/repos/{repo}/contents/{path.lstrip('/')}"
        self._branch = branch
        self._ttl = cache_seconds
        self._client = client or httpx.Client(timeout=20.0)
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "fl-songs",
        }
        # Optional commit identity. Without it GitHub attributes commits to the token's owner.
        self._identity = ({"name": commit_name or commit_email, "email": commit_email}
                          if commit_email else None)
        self._text: Optional[str] = None
        self._sha: Optional[str] = None
        self._fetched_at = 0.0

    # ---- HTTP with small retry on transient errors ----
    def _request(self, method: str, **kw) -> httpx.Response:
        last = None
        for i in range(3):
            try:
                r = self._client.request(method, self._url, headers=self._headers, **kw)
                if r.status_code < 500 and r.status_code != 429:
                    return r
                last = f"HTTP {r.status_code}"
            except httpx.HTTPError as e:
                last = str(e)
            time.sleep(0.5 * 2 ** i)
        raise GitHubStoreError(f"GitHub request failed: {last}")

    def _fetch(self) -> None:
        r = self._request("GET", params={"ref": self._branch})
        if r.status_code == 404:
            # Missing file is normal on first use. A missing repo/branch or a token without
            # access also returns 404; the first write will then fail with a clear error.
            self._text, self._sha = "", None
        elif r.status_code == 200:
            body = r.json()
            self._text = base64.b64decode(body.get("content", "")).decode("utf-8")
            self._sha = body["sha"]
        elif r.status_code in (401, 403):
            raise GitHubStoreError("GitHub refused the token (check GITHUB_TOKEN and its access to the repo)")
        else:
            raise GitHubStoreError(f"GitHub read failed: HTTP {r.status_code}")
        self._fetched_at = time.monotonic()

    def _load(self) -> str:
        if self._text is None or time.monotonic() - self._fetched_at > self._ttl:
            self._fetch()
        return self._text or ""

    def _save(self, text: str, message: str) -> None:
        body = {"message": message, "branch": self._branch,
                "content": base64.b64encode(text.encode("utf-8")).decode("ascii")}
        if self._sha:
            body["sha"] = self._sha
        if self._identity:
            body["author"] = body["committer"] = self._identity
        r = self._request("PUT", json=body)
        if r.status_code in (409, 422):
            raise _Conflict()
        if r.status_code in (401, 403, 404):
            raise GitHubStoreError(
                f"GitHub write refused (HTTP {r.status_code}). Check FLSONGS_GITHUB_REPO, the branch, "
                "and that the token has 'Contents: Read and write' on that repo.")
        if r.status_code not in (200, 201):
            raise GitHubStoreError(f"GitHub write failed: HTTP {r.status_code}")
        self._text, self._sha = text, r.json()["content"]["sha"]
        self._fetched_at = time.monotonic()

    def _update(self, fn, message: str):
        with self._lock:
            for attempt in range(3):
                if attempt:
                    self._fetch()  # someone else changed the file: re-read and re-apply
                new_text, result = fn(self._load())
                try:
                    self._save(new_text, message)
                    return result
                except _Conflict:
                    log.warning("GitHub file changed underneath us; retrying (%d)", attempt + 1)
            raise GitHubStoreError("GitHub kept rejecting the update (file changing too fast?)")
