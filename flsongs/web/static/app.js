// FL Songs front end: record a short clip with the mic, send it to the server,
// show the match, let the user tag a mood. Works in Android Chrome (HTTPS needed).
"use strict";

const $ = (id) => document.getElementById(id);
let MOODS = [];
let busy = false;

// ---------- API helper (adds optional access code) ----------
async function api(path, opts = {}) {
  opts.headers = Object.assign({}, opts.headers, { "X-Access-Token": localStorage.getItem("flsongs_code") || "" });
  let r = await fetch(path, opts);
  if (r.status === 401) {
    const code = prompt("Access code for this FL Songs server:");
    if (code == null) throw new Error("access code required");
    localStorage.setItem("flsongs_code", code.trim());
    return api(path, opts);
  }
  if (!r.ok) {
    let msg = `HTTP ${r.status}`;
    try { msg = (await r.json()).detail || msg; } catch (_) {}
    throw new Error(msg);
  }
  return r.json();
}

// ---------- recording ----------
function pickMime() {
  const types = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
  return types.find((t) => window.MediaRecorder && MediaRecorder.isTypeSupported(t)) || "";
}

async function recordClip(seconds) {
  if (!window.isSecureContext) {
    throw new Error("Mic needs HTTPS (or localhost). See README → Android setup.");
  }
  const stream = await navigator.mediaDevices.getUserMedia({
    // Ambient music: turn OFF voice processing so the song isn't filtered out.
    audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
  });
  const mime = pickMime();
  const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
  const chunks = [];
  rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  const done = new Promise((res) => (rec.onstop = res));
  rec.start();

  for (let left = seconds; left > 0; left--) {
    $("status").textContent = `Listening… ${left}s`;
    await new Promise((r) => setTimeout(r, 1000));
  }
  rec.stop();
  await done;
  stream.getTracks().forEach((t) => t.stop()); // release the mic right away
  return new Blob(chunks, { type: rec.mimeType || "audio/webm" });
}

// Convert the recorded clip to 16 kHz mono 16-bit WAV. AudD doesn't document
// webm/opus support, but WAV is universally decodable. Falls back to the raw blob.
async function toWav(blob) {
  try {
    const buf = await blob.arrayBuffer();
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const decoded = await ctx.decodeAudioData(buf);
    ctx.close();
    const rate = 16000;
    const off = new OfflineAudioContext(1, Math.ceil(decoded.duration * rate), rate);
    const src = off.createBufferSource();
    src.buffer = decoded; src.connect(off.destination); src.start();
    const pcm = (await off.startRendering()).getChannelData(0);

    const out = new DataView(new ArrayBuffer(44 + pcm.length * 2));
    const str = (o, s) => [...s].forEach((c, i) => out.setUint8(o + i, c.charCodeAt(0)));
    str(0, "RIFF"); out.setUint32(4, 36 + pcm.length * 2, true); str(8, "WAVE");
    str(12, "fmt "); out.setUint32(16, 16, true); out.setUint16(20, 1, true); out.setUint16(22, 1, true);
    out.setUint32(24, rate, true); out.setUint32(28, rate * 2, true); out.setUint16(32, 2, true); out.setUint16(34, 16, true);
    str(36, "data"); out.setUint32(40, pcm.length * 2, true);
    for (let i = 0; i < pcm.length; i++) {
      const v = Math.max(-1, Math.min(1, pcm[i]));
      out.setInt16(44 + i * 2, v < 0 ? v * 0x8000 : v * 0x7fff, true);
    }
    return new Blob([out], { type: "audio/wav" });
  } catch (e) {
    console.warn("WAV conversion failed, sending original clip", e);
    return blob;
  }
}

// Free hosting sleeps when idle and takes up to ~1 min to wake. Poke it the moment
// recording starts, so most of the wake-up happens during the 12 s clip.
function wakeServer() {
  fetch("/api/info", { cache: "no-store" }).catch(() => {});
}

async function onListen() {
  if (busy) return;
  busy = true;
  wakeServer();
  const btn = $("listen");
  btn.classList.add("recording"); btn.disabled = true; $("listenLabel").textContent = "…";
  try {
    const blob = await toWav(await recordClip(parseInt($("seconds").value, 10)));
    $("status").textContent = "Identifying… (the first try after a break can take up to a minute)";
    const ext = blob.type.includes("wav") ? "wav" : blob.type.includes("mp4") ? "m4a" : blob.type.includes("ogg") ? "ogg" : "webm";
    const fd = new FormData();
    fd.append("audio", blob, `clip.${ext}`);
    fd.append("place", $("place").value);
    const res = await api("/api/identify", { method: "POST", body: fd });
    showResult(res);
    if (navigator.vibrate) navigator.vibrate(res.status === "no_match" ? [60, 60, 60] : 120);
  } catch (e) {
    $("status").textContent = e && e.name === "NotAllowedError"
      ? "⚠ Mic is blocked. Tap the icon left of the address bar → Permissions → Microphone → Allow, then reload."
      : e && e.name === "NotFoundError" ? "⚠ No microphone found on this device."
      : "⚠ " + (e.message || e);
  } finally {
    busy = false;
    btn.classList.remove("recording"); btn.disabled = false; $("listenLabel").textContent = "Listen";
  }
}

// ---------- rendering ----------
function esc(s) { return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

async function showResult(res) {
  const box = $("result");
  if (res.status === "no_match") {
    $("status").textContent = "Couldn't recognise it. Try again closer to the speaker, or add it manually.";
    box.classList.add("hidden");
    return;
  }
  const s = res.song;
  $("status").textContent = res.status === "duplicate" ? "Already in your list (just added)." : "Added to your list ✓";
  box.classList.remove("hidden");
  box.innerHTML = `<div class="result-title">${esc(s.title)}</div>
    <div class="muted">${esc(s.artist)}${s.album ? " · " + esc(s.album) : ""}</div>`;
  await loadSongs();
  if (res.status === "added") box.appendChild(moodPicker(lastIndex, s.mood));
}

let lastIndex = -1;
function moodPicker(index, current) {
  const wrap = document.createElement("div");
  wrap.className = "moods";
  MOODS.forEach((m) => {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = m; if (m === current) b.classList.add("on");
    b.onclick = async () => {
      const mood = b.classList.contains("on") ? null : m;
      try {
        await api(`/api/songs/${index}/mood`, { method: "PATCH",
          headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mood }) });
        wrap.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b && mood));
        loadSongs();
      } catch (e) { $("status").textContent = "⚠ " + e.message; }
    };
    wrap.appendChild(b);
  });
  return wrap;
}

async function loadSongs() {
  const songs = await api("/api/songs");
  lastIndex = songs.length - 1;
  $("count").textContent = songs.length ? `(${songs.length})` : "";
  $("songs").innerHTML = songs.map((s) => {
    const when = new Date(s.heard_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
    const link = s.link && /^https?:\/\//.test(s.link) ? ` · <a href="${esc(s.link)}" target="_blank" rel="noopener">open</a>` : "";
    return `<li><div class="t">${esc(s.title)}</div>
      <div class="meta">${esc(s.artist)} · ${when}${s.place ? " · 📍" + esc(s.place) : ""}${s.mood ? " · " + esc(s.mood) : ""}${link}</div></li>`;
  }).reverse().join("") || `<li class="muted">Nothing yet — go listen to something good.</li>`;
}

// ---------- init ----------
$("listen").addEventListener("click", onListen);
$("manual").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await api("/api/songs", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: $("mTitle").value, artist: $("mArtist").value, place: $("place").value || null }) });
    $("mTitle").value = ""; $("mArtist").value = "";
    showResult(res);
  } catch (err) { $("status").textContent = "⚠ " + err.message; }
});

// ---------- auto-listen ----------
// Triggers: "Listen now" shortcut (/?listen=1), or opening the installed app
// (e.g. "Hey Google, open FL Songs") with the toggle on. Chrome only lets us
// start the mic without a tap once the user has granted mic permission.
const AUTO_KEY = "flsongs_autolisten";
$("autoListen").checked = localStorage.getItem(AUTO_KEY) !== "off"; // default on
$("autoListen").addEventListener("change", (e) => localStorage.setItem(AUTO_KEY, e.target.checked ? "on" : "off"));

async function micState() {
  try { return (await navigator.permissions.query({ name: "microphone" })).state; }
  catch (_) { return "prompt"; }
}

async function maybeAutoListen() {
  const params = new URLSearchParams(location.search);
  const fromShortcut = params.get("listen") === "1";
  const installed = window.matchMedia("(display-mode: standalone)").matches;
  if (params.has("listen")) history.replaceState(null, "", "/"); // don't re-trigger on reload
  if (!(fromShortcut || (installed && $("autoListen").checked))) return;
  if (!window.isSecureContext) return; // mic impossible; normal message shows on tap
  const state = await micState();
  if (state === "granted") onListen();
  else if (state === "denied") $("status").textContent =
    "⚠ Mic is blocked. Tap the icon left of the address bar → Permissions → Microphone → Allow.";
  else $("status").textContent = "Tap Listen once and allow the mic. After that it starts by itself.";
}

(async () => {
  // Start auto-listen first: don't make the user wait for a sleeping server to answer.
  maybeAutoListen();
  try {
    const info = await api("/api/info");
    MOODS = info.moods;
    $("engine").textContent = info.recognizer;
    await loadSongs();
  } catch (e) { if (!busy) $("status").textContent = "⚠ " + e.message; }
  if ("serviceWorker" in navigator && window.isSecureContext) {
    navigator.serviceWorker.register("/sw.js").catch(() => {}); // fails silently on self-signed certs
  }
})();
