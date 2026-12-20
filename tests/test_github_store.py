"""GitHubSongStore against a fake GitHub contents API (httpx.MockTransport): no network."""
import base64
import json

import httpx
import pytest

from flsongs.config import Settings
from flsongs.models import Song
from flsongs.service import build_store
from flsongs.storage_github import GitHubSongStore, GitHubStoreError


class FakeGitHub:
    """Minimal in-memory model of GET/PUT /repos/{o}/{r}/contents/{path}."""

    def __init__(self):
        self.text, self.sha, self.n = None, None, 0
        self.commits, self.seen_auth = [], set()
        self.conflict_next_put = False
        self.status_override = None

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.seen_auth.add(req.headers.get("authorization"))
        assert req.url.host == "api.github.com"
        assert req.url.path == "/repos/me/data/contents/songs.md"
        if self.status_override:
            return httpx.Response(self.status_override, json={})
        if req.method == "GET":
            assert req.url.params["ref"] == "main"
            if self.text is None:
                return httpx.Response(404, json={"message": "Not Found"})
            b64 = base64.b64encode(self.text.encode()).decode()
            b64 = "\n".join(b64[i:i + 60] for i in range(0, len(b64), 60))  # GitHub wraps lines
            return httpx.Response(200, json={"content": b64, "sha": self.sha, "encoding": "base64"})
        body = json.loads(req.content)
        self.last_put = body
        if self.conflict_next_put:
            self.conflict_next_put = False
            self._external_edit()
            return httpx.Response(409, json={"message": "conflict"})
        if body.get("sha") != self.sha:
            return httpx.Response(409 if self.sha else 422, json={"message": "sha mismatch"})
        self.text = base64.b64decode(body["content"]).decode()
        self.n += 1
        self.sha = f"sha{self.n}"
        self.commits.append(body["message"])
        return httpx.Response(201 if self.n == 1 else 200, json={"content": {"sha": self.sha}})

    def _external_edit(self):
        """Simulate someone editing the file on github.com between our read and write."""
        from flsongs.storage import _append
        self.text = _append(self.text or "", Song(title="Edited elsewhere", artist="Web"))
        self.n += 1
        self.sha = f"sha{self.n}"


@pytest.fixture
def gh():
    return FakeGitHub()


def make_store(gh, ttl=0.0):
    client = httpx.Client(transport=httpx.MockTransport(gh.handler))
    return GitHubSongStore("tok123", "me/data", "songs.md", "main", cache_seconds=ttl, client=client)


def test_create_add_and_read_back(gh):
    store = make_store(gh)
    assert store.all() == []
    store.add(Song(title="One", artist="A", place="car"))
    store.add(Song(title="Two", artist="B"))
    assert gh.text.startswith("# FL Songs")
    assert [s.title for s in make_store(gh).all()] == ["One", "Two"]  # fresh instance reads GitHub
    assert gh.commits == ["Add A - One", "Add B - Two"]
    assert gh.seen_auth == {"Bearer tok123"}


def test_set_mood_commits(gh):
    store = make_store(gh)
    store.add(Song(title="One", artist="A"))
    assert store.set_mood(0, "chill").mood == "chill"
    assert make_store(gh).all()[0].mood == "chill"
    assert gh.commits[-1] == "Set mood of song 0 to chill"


def test_conflict_rereads_and_keeps_both_changes(gh):
    store = make_store(gh, ttl=999)
    store.add(Song(title="One", artist="A"))
    gh.conflict_next_put = True
    store.add(Song(title="Two", artist="B"))
    assert [s.title for s in make_store(gh).all()] == ["One", "Edited elsewhere", "Two"]


def test_commit_identity_sent_only_when_configured(gh):
    make_store(gh).add(Song(title="One", artist="A"))
    assert "author" not in gh.last_put and "committer" not in gh.last_put

    client = httpx.Client(transport=httpx.MockTransport(gh.handler))
    s = GitHubSongStore("tok123", "me/data", client=client, cache_seconds=0,
                        commit_name="Me", commit_email="me@example.com")
    s.add(Song(title="Two", artist="B"))
    assert gh.last_put["author"] == gh.last_put["committer"] == {"name": "Me", "email": "me@example.com"}


def test_bad_token_is_a_clear_error(gh):
    gh.status_override = 401
    with pytest.raises(GitHubStoreError, match="token"):
        make_store(gh).all()


def test_write_refused_is_a_clear_error(gh):
    # Read-only token: the read succeeds (cached), the write is refused.
    store = make_store(gh, ttl=999)
    store.all()
    gh.status_override = 403
    with pytest.raises(GitHubStoreError, match="Contents: Read and write"):
        store.add(Song(title="x", artist="y"))


def test_build_store_requires_settings():
    with pytest.raises(ValueError, match="GITHUB_TOKEN"):
        build_store(Settings(storage="github"))
    with pytest.raises(ValueError, match="FLSONGS_STORAGE"):
        build_store(Settings(storage="nope"))


def test_render_yaml_is_valid_and_has_no_secret_values():
    import pathlib
    text = (pathlib.Path(__file__).parent.parent / "render.yaml").read_text(encoding="utf-8")
    for key in ("GITHUB_TOKEN", "FLSONGS_ACCESS_TOKEN", "AUDD_API_TOKEN", "FLSONGS_GITHUB_REPO"):
        block = text.split(f"key: {key}", 1)[1].split("- key:", 1)[0]
        assert "sync: false" in block and "value:" not in block
    assert "--port $PORT" in text and "FLSONGS_STORAGE" in text
