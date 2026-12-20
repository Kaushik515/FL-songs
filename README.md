# FL Songs

Hear a song in the car, a cafe or a shop → tap **Listen** on your phone → it's identified and added to a Markdown list (`data/songs.md`). Optional mood tag per song.

```
phone / laptop browser ──(12 s mic clip)──▶ FastAPI server ──▶ Recognizer (AudD | ACRCloud | mock)
                                                  │
                                                  ├─▶ MoodClassifier (manual today, auto later)
                                                  └─▶ SongStore (Markdown today, DB later)
```

## Quick start (laptop)

Tested with Python 3.14 on Windows.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
.venv\Scripts\python -m flsongs serve
```
Open http://localhost:8000. By default the app uses AudD with its free public `test` token (about 10 recognitions a day), so each clip you record is sent to AudD. To try the flow offline instead, set `FLSONGS_RECOGNIZER=mock` in `.env`: every clip then "matches" a test song and no audio leaves your machine.

`.env` (your keys and access code), `data/` (your song list) and `certs/` are git-ignored and never committed.

## Real recognition

Pick one provider, create an account and put **your own** key in `.env` (never commit it):

| Provider | `.env` | Notes |
|---|---|---|
| AudD (default) | `FLSONGS_RECOGNIZER=audd`, `AUDD_API_TOKEN` | Leave the token empty to use AudD's public `test` token (~10 requests/day). For real use, sign up at dashboard.audd.io. Their pricing page (Dec 2026) lists a 14-day / 300-request free trial, then Indie at $5/month for 1,000 requests; check current terms. |
| ACRCloud | `FLSONGS_RECOGNIZER=acrcloud`, `ACRCLOUD_HOST`, `ACRCLOUD_ACCESS_KEY`, `ACRCLOUD_ACCESS_SECRET` | create an "Audio & Video Recognition" project |

Privacy: only the short clip you record when you tap Listen is sent, to the provider you configured. The mic is released after each clip.

AudD's response and error formats were checked against the live API on 2026-12-20 using the public test token. The phone converts each clip to 16 kHz mono WAV (~380 KB for 12 s) before upload, because AudD doesn't document webm support. AudD only analyses the first ~12 s, so clips are capped at 12 s. "Couldn't fingerprint" (code 300, e.g. too quiet or noisy) is shown as *no match, try again*. ACRCloud follows its public docs but has **not** been tested live.

## Android phone

Chrome only allows the microphone on **HTTPS** (or localhost). Two options:

**A. Same Wi-Fi / phone hotspot, self-signed HTTPS**
```powershell
.venv\Scripts\python -m flsongs serve --https --host 0.0.0.0
```
1. Allow Python through Windows Firewall when Windows asks (private network only).
2. On the phone, open the `Phone : https://<laptop-ip>:8443` address the server prints.
3. Chrome warns about the certificate → *Advanced* → *Proceed*. The mic then works.
4. Set `FLSONGS_ACCESS_TOKEN` in `.env` so nobody else on that network can write to your list.

Limitation: with a self-signed cert Chrome won't register the service worker, so "Install app" may not appear (a home-screen *shortcut* still works).

**B. Real HTTPS, free (installable app, voice launch, works on mobile data)**
A free Cloudflare *quick tunnel* gives your laptop a temporary, trusted `https://….trycloudflare.com` address. It needs no account. You install Cloudflare's `cloudflared` tool yourself.
```powershell
# terminal 1: set FLSONGS_ACCESS_TOKEN in .env first, because the address is public
.venv\Scripts\python -m flsongs serve
# terminal 2
cloudflared tunnel --protocol http2 --url http://localhost:8000
```
`--protocol http2` is needed on networks that block QUIC (UDP). Without it the tunnel shows "Failed to dial a quic connection" and the address returns error 1033.
Open the printed `https://…trycloudflare.com` address on the phone, then Chrome → ⋮ → *Install app*. The address changes every time you restart the tunnel, and the laptop must stay on and online.

## Hands-free in the car (free)

- **"Hey Google, open FL Songs"** should open the installed app (not yet tested; behaviour depends on your phone and whether it uses Google Assistant or Gemini). With *Start listening when the app opens* ticked (the default), it starts recording immediately.
- **"Listen now" shortcut**: long-press the app icon → *Listen now* (you can drag it to the home screen as its own button).
- The first time, tap **Listen** once and allow the microphone. After that, auto-listen works without a tap.
- Google's own song recognition can't be used: Google provides no public API for it.

Tips: turn the volume up a bit, hold the phone near a speaker, and use the 12 s clip. The page turns off echo cancellation and noise suppression so the music isn't filtered out.

## What it costs

Everything here is free except recognition beyond AudD's free allowance. With no token, the app uses AudD's public `test` token: about 10 recognitions a day, free. A new AudD account adds a free trial (300 requests / 14 days, per their pricing page in Dec 2026). The app never pays for anything by itself. When the free requests run out, AudD returns an error and you can still **Add manually**.

## CLI

```powershell
.venv\Scripts\python -m flsongs list
.venv\Scripts\python -m flsongs add "Title" "Artist" --place car --mood chill
.venv\Scripts\python -m flsongs recognize clip.mp3 --place cafe
```

## The list file

`data/songs.md` (change with `FLSONGS_FILE`), newest at the bottom:
```
- 2026-12-20 17:10 — **Title** — Artist _(Album)_ · 📍 car · mood: chill · [link](…) <!-- {json} -->
```
The app reads only the hidden `<!-- json -->` on each line, which keeps the file reliable to parse (mood edits, exports, a later move to a database). The visible text is for reading: edits there are ignored by the app and overwritten when you change that song's mood. Don't delete the comment.

## Extending

- **New recognizer**: subclass `flsongs.recognizers.base.Recognizer` and register it in `recognizers/__init__.py`.
- **Auto mood**: implement `flsongs.mood.MoodClassifier.classify(song, audio)` and register it in `build_mood_classifier`, then set `FLSONGS_MOOD=<name>`. Manual tags always win over the classifier.
- **Other storage** (SQLite, Google Sheet, Spotify playlist): implement `flsongs.storage.SongStore`.
- **Native Android app**: the JSON API (`/api/identify`, `/api/songs`, `/api/songs/{i}/mood`) is the contract. A Kotlin/Flutter client can call the same endpoints, sending the access code in the `X-Access-Token` header.

## Tests

```powershell
.venv\Scripts\python -m pytest -q
```
