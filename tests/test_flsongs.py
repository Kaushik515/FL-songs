from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from flsongs.config import Settings
from flsongs.models import Song
from flsongs.mood import NoMoodClassifier
from flsongs.recognizers.acrcloud import sign
from flsongs.recognizers.mock import MockRecognizer
from flsongs.service import SongService
from flsongs.storage import MarkdownSongStore
from flsongs.web.app import create_app


@pytest.fixture
def svc(tmp_path):
    return SongService(MockRecognizer(), MarkdownSongStore(tmp_path / "songs.md"), NoMoodClassifier(), 10)


@pytest.fixture
def client(svc, tmp_path, monkeypatch):
    monkeypatch.delenv("FLSONGS_ACCESS_TOKEN", raising=False)
    return TestClient(create_app(Settings(songs_file=tmp_path / "songs.md"), svc))


def test_markdown_roundtrip_and_escaping(tmp_path):
    store = MarkdownSongStore(tmp_path / "s.md")
    store.add(Song(title="A *bold* -- <title>", artist="X|Y", album="Al", place="car",
                   link="https://example.com/x"))
    text = (tmp_path / "s.md").read_text(encoding="utf-8")
    assert text.startswith("# FL Songs")
    assert "\\*bold\\*" in text and "📍 car" in text
    [s] = store.all()
    assert s.title == "A *bold* -- <title>" and s.artist == "X|Y" and s.place == "car"


def test_dedupe_window(svc):
    assert svc.identify(b"x", "c.webm", "audio/webm").status == "added"
    assert svc.identify(b"x", "c.webm", "audio/webm").status == "duplicate"
    # outside the window it is added again
    last = svc.store.all()[-1]
    svc.dedupe = timedelta(0)
    assert svc.identify(b"x", "c.webm", "audio/webm").status == "added"
    assert len(svc.store.all()) == 2 and last.title == "Test Song"


def test_no_match_on_empty(svc):
    assert svc.identify(b"", "c.webm", "audio/webm").status == "no_match"


def test_set_mood_rewrites_line(svc):
    svc.add_manual("One", "A")
    svc.add_manual("Two", "B")
    svc.store.set_mood(0, "chill")
    songs = svc.store.all()
    assert [s.mood for s in songs] == ["chill", None]


def test_api_flow(client):
    assert client.get("/api/info").json()["recognizer"] == "mock"
    r = client.post("/api/identify", files={"audio": ("c.webm", b"abc", "audio/webm")}, data={"place": "car"})
    assert r.status_code == 200 and r.json()["status"] == "added"
    r = client.patch("/api/songs/0/mood", json={"mood": "Happy!!"})
    assert r.json()["mood"] == "happy"
    assert client.post("/api/songs", json={"title": "Manual", "artist": "Me"}).json()["status"] == "added"
    assert len(client.get("/api/songs").json()) == 2
    assert client.patch("/api/songs/9/mood", json={"mood": "x"}).status_code == 404


def test_api_rejects_bad_upload(client):
    assert client.post("/api/identify", files={"audio": ("x.txt", b"abc", "text/plain")}).status_code == 415
    assert client.post("/api/identify", files={"audio": ("c.webm", b"", "audio/webm")}).status_code == 400


def test_access_code(svc, tmp_path, monkeypatch):
    monkeypatch.setenv("FLSONGS_ACCESS_TOKEN", "secret-code")
    c = TestClient(create_app(Settings(songs_file=tmp_path / "songs.md"), svc))
    assert c.get("/api/songs").status_code == 401
    assert c.get("/api/songs", headers={"X-Access-Token": "secret-code"}).status_code == 200


def test_pwa_assets(client):
    assert client.get("/").status_code == 200
    m = client.get("/manifest.webmanifest").json()
    assert m["display"] == "standalone"
    assert m["shortcuts"][0]["url"] == "/?listen=1"
    assert client.get("/?listen=1").status_code == 200
    assert client.get("/sw.js").status_code == 200
    assert client.get("/static/icon-512.png").content[:4] == b"\x89PNG"


def test_acrcloud_signature_is_deterministic():
    assert sign("k", "s", "1") == sign("k", "s", "1")
    assert sign("k", "s", "1") != sign("k", "s", "2")
