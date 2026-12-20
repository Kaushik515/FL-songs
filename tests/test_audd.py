"""AudD parsing tests. Payloads mirror real responses captured on 2026-12-20
(trimmed); no network access is used here."""
import pytest

from flsongs.recognizers import RecognitionError
from flsongs.recognizers import audd
from flsongs.recognizers.audd import AuddRecognizer, parse_response

MATCH = {
    "status": "success",
    "result": {
        "artist": "Tears For Fears", "title": "Everybody Wants To Rule The World",
        "album": "Songs From The Big Chair", "release_date": "2014-11-10",
        "label": "UMC (Universal Music Catalogue)", "timecode": "00:57",
        "song_link": "https://lis.tn/NbkVb",
        "spotify": {"external_urls": {"spotify": "https://open.spotify.com/track/x"}},
    },
}


def err(code):
    return {"status": "error", "error": {"error_code": code, "error_message": "msg"}}


def test_match():
    s = parse_response(MATCH)
    assert (s.artist, s.title, s.source) == ("Tears For Fears", "Everybody Wants To Rule The World", "audd")
    assert s.link == "https://open.spotify.com/track/x"


def test_match_without_spotify_uses_song_link():
    body = {"status": "success", "result": {k: v for k, v in MATCH["result"].items() if k != "spotify"}}
    assert parse_response(body).link == "https://lis.tn/NbkVb"


@pytest.mark.parametrize("body", [{"status": "success", "result": None},
                                  {"status": "success", "result": []},
                                  err(300)])
def test_no_match(body):
    assert parse_response(body) is None


@pytest.mark.parametrize("code,needle", [(900, "invalid"), (901, "needs an API token"), (902, "quota"), (500, "500")])
def test_errors(code, needle):
    with pytest.raises(RecognitionError, match=needle):
        parse_response(err(code))


def test_empty_token_falls_back_to_test_token():
    assert AuddRecognizer("").using_test_token
    assert not AuddRecognizer("abc").using_test_token


def test_request_fields(monkeypatch):
    seen = {}

    class Resp:
        status_code = 200
        def json(self): return MATCH

    def fake_post(url, *, data, files, timeout):
        seen.update(url=url, data=data, files=files)
        return Resp()

    monkeypatch.setattr(audd, "post_with_retry", fake_post)
    song = AuddRecognizer("tok").recognize(b"RIFF....", "clip.wav", "audio/wav")
    assert song.title.startswith("Everybody")
    assert seen["url"] == "https://api.audd.io/"
    assert seen["data"] == {"api_token": "tok", "return": "spotify"}
    assert seen["files"]["file"][0] == "clip.wav"
