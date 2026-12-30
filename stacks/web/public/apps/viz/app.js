/* Chaba Viz — audio-reactive music visualization + voice control.
   Card OPS-2690 (music-visualization-music-video-pipeline-39a888);
   Navidrome/nd:// + actions added for live-music-viz-apps-viz (OPS-3335).
   Params: ?src=<file> (single, loops) | ?tracks=a.mp3,b.mp3 | ?nd=<nd://ref>
           | ?theme=bars|wave|spectrum|orb|matrix
           ?viz=0 (start with overlay off — pure video playback)
           ?auto=1 (unattended display — pair with chrome
                    --autoplay-policy=no-user-gesture-required)
           ?dir=<json> (director poll — page follows {"src"|"tracks"|
                    "navidrome"|"preset"|"action","theme"?,"viz"?}
                    assignments; canonical /api/input-bridge/viz-now on the
                    relay, file fallback /apps/yt-cache/viz/now.json)
   Track refs may be nd://song|album|playlist|search|latest|preset/<arg>
   or nd://cmd/<play|pause|stop|next|prev|toggle> — resolved via
   navidrome.js (Navidrome Subsonic API, auth = shared chaba_music_auth
   localStorage or one-time #auth=u:s:t fragment / unlock overlay). */
"use strict";

const $ = (id) => document.getElementById(id);
const P = new URLSearchParams(location.search);
const NDM = (typeof ND !== "undefined") ? ND : null;

/* ---------- playlist ---------- */
const DEFAULT_TRACKS = [
  "samples/kk-test-lofi-30s.mp3",
  "samples/kk-underworld.mp3",
  "samples/kk-mix1-neonhymn.mp3",
];
const VIDEO_RE = /\.(mp4|webm|mov|m4v)(\?.*)?$/i;
let rawEntries = P.get("tracks") ? P.get("tracks").split(",") : DEFAULT_TRACKS;
if (P.get("src")) rawEntries = [P.get("src")];
if (P.get("nd")) rawEntries = [P.get("nd")];
let tracks = [];                 // resolved: [{url,kind,title,artist,album,cover,duration}]
let idx = 0;
let playWanted = false;
let pendingAuthRetry = null;

/* entries: strings (web path or nd://ref) or resolved track objects.
   Returns {tracks, cmds} — cmds are nd://cmd/* action names. */
async function resolveEntries(list) {
  const out = { tracks: [], cmds: [] };
  for (const e of list) {
    if (e && typeof e === "object" && e.url) { out.tracks.push(e); continue; }
    const s = String(e);
    if (!NDM) {
      if (s.startsWith("nd://")) throw new Error("navidrome module missing");
      out.tracks.push({ url: s, kind: VIDEO_RE.test(s) ? "video" : "audio",
        title: "", artist: "", album: "", cover: "", duration: 0 });
      continue;
    }
    const r = await NDM.resolve(s);
    out.tracks.push(...r.tracks);
    out.cmds.push(...r.cmds);
  }
  return out;
}

/* Load a new playlist from refs/objects; cmds fire after. Returns false
   when navidrome auth is needed (unlock overlay queued). */
async function setEntries(list, autoplay = true) {
  let r;
  try { r = await resolveEntries(list); }
  catch (e) {
    if (/locked/i.test(e.message)) {
      pendingAuthRetry = () => setEntries(list, autoplay);
      showNdGate();
      return false;
    }
    say("resolve: " + e.message);
    return false;
  }
  if (r.tracks.length) {
    tracks = r.tracks;
    idx = 0;
    loadTrack(0, autoplay || playWanted);
    say("director: " + trackLabel(tracks[0]));
  }
  for (const c of r.cmds) execAction(c);
  return true;
}

function trackLabel(t) {
  if (!t) return "";
  return [t.artist, t.title || t.album || titleOf(t.url)]
    .filter(Boolean).join(" — ") || titleOf(t.url);
}

const audioEl = new Audio();
const videoEl = $("video");
// CORS-mode fetch so the analyser sees cross-origin streams too — cast
// srcs (e.g. ada-hub now-playing) are absolute URLs on other edges.
// Navidrome sends ACAO:*; same-origin requests are unaffected.
audioEl.crossOrigin = "anonymous";
videoEl.crossOrigin = "anonymous";
const canvas = $("viz");
const ctx = canvas.getContext("2d");
let mediaEl = audioEl;           // active media element
let isVideo = false;

function titleOf(url) {
  return decodeURIComponent(url.split("/").pop().replace(/\.[a-z0-9]+$/i, "")
    .replace(/[-_]+/g, " "));
}

/* ---------- audio graph ---------- */
let actx = null, analyser = null, gainNode = null, srcNode = null;
let freqData, waveData, muted = false;

function initAudio() {
  if (actx) return;
  actx = new (window.AudioContext || window.webkitAudioContext)();
  analyser = actx.createAnalyser();
  analyser.fftSize = 2048;
  analyser.smoothingTimeConstant = 0.82;
  gainNode = actx.createGain();
  freqData = new Uint8Array(analyser.frequencyBinCount);
  waveData = new Uint8Array(analyser.fftSize);
  // one MediaElementSource per element; connect whichever is active
  for (const el of [audioEl, videoEl]) {
    const s = actx.createMediaElementSource(el);
    s.connect(analyser);
  }
  analyser.connect(gainNode).connect(actx.destination);
}

function loadTrack(i, autoplay = true) {
  if (!tracks.length) return;
  i = (i + tracks.length) % tracks.length;
  idx = i;
  const t = tracks[i];
  const url = t.url || t;
  isVideo = (t.kind === "video") || (!t.kind && VIDEO_RE.test(url));
  mediaEl = isVideo ? videoEl : audioEl;
  if (isVideo) {
    videoEl.src = url;
    videoEl.style.display = "block";
    audioEl.removeAttribute("src");
    audioEl.load();
  } else {
    audioEl.src = url;
    videoEl.style.display = "none";
    videoEl.removeAttribute("src");
    videoEl.load();
  }
  mediaEl.loop = tracks.length === 1;
  $("track-name").textContent = `${i + 1}/${tracks.length} · ${trackLabel(t)}`;
  const cov = $("cover");
  if (t.cover) { cov.src = t.cover; cov.style.visibility = "visible"; }
  else { cov.removeAttribute("src"); cov.style.visibility = "hidden"; }
  if (autoplay && !sleeping) mediaEl.play().catch(() => {});
}

function ensureAudio() {
  initAudio();
  if (actx.state === "suspended") actx.resume();
}

/* ---------- themes ---------- */
const THEMES = ["bars", "wave", "spectrum", "orb", "matrix"];
let theme = THEMES.includes(P.get("theme")) ? P.get("theme") : "bars";
let vizOn = P.get("viz") !== "0";
let hue = 190;

function bands() { // bass/mid/treble energy 0..1
  if (!analyser) return [0, 0, 0];
  analyser.getByteFrequencyData(freqData);
  const avg = (a, b) => {
    let s = 0, n = 0;
    for (let i = a; i < b; i++) { s += freqData[i]; n++; }
    return n ? s / n / 255 : 0;
  };
  return [avg(1, 12), avg(12, 80), avg(80, 400)];
}

function draw(t) {
  requestAnimationFrame(draw);
  const w = canvas.width = innerWidth * devicePixelRatio;
  const h = canvas.height = innerHeight * devicePixelRatio;
  const W = innerWidth, H = innerHeight;
  ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
  ctx.clearRect(0, 0, W, H);
  if (sleeping) {
    ctx.fillStyle = "#04060a";
    ctx.fillRect(0, 0, W, H);
    return;
  }
  if (!vizOn || !analyser) {
    if (!mediaEl.paused) return;
    // idle breathing when paused
    const b = bands();
    ctx.fillStyle = `rgba(20,30,48,${0.05 + b[0] * 0.2})`;
    ctx.fillRect(0, 0, W, H);
    return;
  }
  const playing = !mediaEl.paused && !mediaEl.ended;
  const [bass, mid, treble] = bands();
  hue = (hue + 0.15 + bass * 0.6) % 360;
  analyser.getByteFrequencyData(freqData);
  analyser.getByteTimeDomainData(waveData);

  if (!playing) {
    // gentle idle pulse
    const a = 0.05 + bass * 0.3;
    const g = ctx.createRadialGradient(W / 2, H / 2, 10, W / 2, H / 2, Math.max(W, H) / 2);
    g.addColorStop(0, `hsla(${hue},80%,55%,${a})`);
    g.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);
    return;
  }

  if (theme === "bars") drawBars(W, H, bass, mid, treble);
  else if (theme === "wave") drawWave(W, H, bass);
  else if (theme === "spectrum") drawSpectrum(W, H, bass);
  else if (theme === "orb") drawOrb(W, H, bass, mid, treble);
  else if (theme === "matrix") drawMatrix(W, H, bass, mid, treble);
}
requestAnimationFrame(draw);

function barGradient(x0, x1, h) {
  const g = ctx.createLinearGradient(0, h, 0, 0);
  g.addColorStop(0, `hsla(${hue},90%,50%,.9)`);
  g.addColorStop(1, `hsla(${(hue + 60) % 360},95%,65%,.95)`);
  return g;
}

function drawBars(W, H, bass, mid, treble) {
  const N = 96, bw = W / N;
  ctx.fillStyle = "rgba(0,0,0,.18)";
  ctx.fillRect(0, 0, W, H);
  for (let i = 0; i < N; i++) {
    // log-ish bin mapping
    const bin = Math.floor(Math.pow(i / N, 1.6) * freqData.length * 0.7) + 1;
    const v = freqData[bin] / 255;
    const bh = Math.max(2, v * H * 0.92);
    const x = i * bw;
    ctx.fillStyle = barGradient(x, x + bw, H);
    ctx.fillRect(x + bw * 0.15, H - bh, bw * 0.7, bh);
    // mirrored cap
    ctx.fillStyle = `hsla(${(hue + 120) % 360},90%,70%,.5)`;
    ctx.fillRect(x + bw * 0.15, 0, bw * 0.7, Math.min(bh * 0.35, H * 0.3));
  }
}

function drawWave(W, H, bass) {
  ctx.fillStyle = "rgba(4,8,14,.55)";
  ctx.fillRect(0, 0, W, H);
  const cy = H / 2, amp = H * 0.36;
  ctx.lineWidth = 2.5;
  ctx.strokeStyle = `hsla(${hue},95%,62%,.95)`;
  ctx.shadowColor = `hsla(${hue},95%,60%,.8)`;
  ctx.shadowBlur = 12 + bass * 30;
  ctx.beginPath();
  const step = Math.floor(waveData.length / W);
  for (let x = 0; x < W; x++) {
    const v = (waveData[x * step] - 128) / 128;
    const y = cy + v * amp;
    x === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
  }
  ctx.stroke();
  ctx.shadowBlur = 0;
  // mirror fill
  ctx.lineTo(W, cy); ctx.lineTo(0, cy); ctx.closePath();
  ctx.fillStyle = `hsla(${hue},90%,55%,.18)`;
  ctx.fill();
}

function drawSpectrum(W, H, bass) {
  ctx.fillStyle = "rgba(5,7,12,.5)";
  ctx.fillRect(0, 0, W, H);
  const cx = W / 2, cy = H / 2;
  const R = Math.min(W, H) * 0.46;
  const N = 128;
  ctx.lineWidth = 2;
  ctx.strokeStyle = `hsla(${hue},95%,65%,.9)`;
  ctx.shadowColor = `hsla(${hue},95%,60%,.7)`;
  ctx.shadowBlur = 10 + bass * 25;
  ctx.beginPath();
  for (let i = 0; i <= N; i++) {
    const bin = Math.floor(Math.pow(i / N, 1.5) * freqData.length * 0.75) + 1;
    const v = freqData[bin] / 255;
    const a = (i / N) * Math.PI * 2 - Math.PI / 2;
    const r = R * (0.25 + v * 0.75);
    const x = cx + Math.cos(a) * r, y = cy + Math.sin(a) * r;
    i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
  }
  ctx.closePath(); ctx.stroke();
  ctx.shadowBlur = 0;
  // inner pulse
  ctx.fillStyle = `hsla(${(hue + 40) % 360},90%,60%,${0.12 + bass * 0.3})`;
  ctx.beginPath();
  ctx.arc(cx, cy, R * (0.18 + bass * 0.22), 0, Math.PI * 2);
  ctx.fill();
}

function drawOrb(W, H, bass, mid, treble) {
  ctx.fillStyle = "rgba(5,7,12,.45)";
  ctx.fillRect(0, 0, W, H);
  ctx.globalCompositeOperation = "lighter";
  const cx = W / 2, cy = H / 2;
  const blobs = [
    { e: bass, r: 0.34, c: hue },
    { e: mid, r: 0.24, c: (hue + 60) % 360 },
    { e: treble, r: 0.15, c: (hue + 140) % 360 },
  ];
  const t = performance.now() / 1000;
  blobs.forEach((b, i) => {
    const br = Math.min(W, H) * b.r * (0.6 + b.e * 1.1);
    const ox = Math.cos(t * (0.6 + i * 0.3) + i * 2) * br * 0.35;
    const oy = Math.sin(t * (0.5 + i * 0.25) + i * 3) * br * 0.35;
    const g = ctx.createRadialGradient(cx + ox, cy + oy, 0, cx + ox, cy + oy, br);
    g.addColorStop(0, `hsla(${b.c},95%,65%,${0.35 + b.e * 0.5})`);
    g.addColorStop(1, "hsla(0,0%,0%,0)");
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(cx + ox, cy + oy, br, 0, Math.PI * 2);
    ctx.fill();
  });
  ctx.globalCompositeOperation = "source-over";
}

function drawMatrix(W, H, bass, mid, treble) {
  const cols = 48, rows = 24, cw = W / cols, ch = H / rows;
  ctx.fillStyle = "rgba(4,8,12,.4)";
  ctx.fillRect(0, 0, W, H);
  for (let c = 0; c < cols; c++) {
    const bin = Math.floor(Math.pow(c / cols, 1.5) * freqData.length * 0.75) + 1;
    const v = freqData[bin] / 255;
    const bh = Math.max(1, v * rows);
    for (let r = 0; r < bh; r++) {
      const a = 0.25 + (r / rows) * 0.7;
      ctx.fillStyle = `hsla(${(hue + c * 3) % 360},85%,${55 + r * 1.5}%,${a})`;
      ctx.fillRect(c * cw + 1, H - (r + 1) * ch, cw - 2, ch - 2);
    }
  }
}

/* ---------- voice control ---------- */
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null, voiceOn = false, heardTimer = null;

function heard(text) {
  const el = $("heard");
  el.textContent = text;
  el.classList.add("on");
  clearTimeout(heardTimer);
  heardTimer = setTimeout(() => el.classList.remove("on"), 3500);
}

function say(text) { heard(text); }

function execCommand(raw) {
  const c = raw.toLowerCase().trim();
  say(`“${raw}”`);
  const m = c.match(/^(?:please\s+)?(.+?)[.!?]?$/);
  const cmd = (m ? m[1] : c).trim();
  if (/\b(next|skip|forward)\b/.test(cmd)) return loadTrack(idx + 1);
  if (/\b(prev|previous|back|last)\b/.test(cmd)) return loadTrack(idx - 1);
  if (/\b(stop|pause)\b/.test(cmd) && !/\bplay\b/.test(cmd)) {
    mediaEl.pause(); $("b-play").textContent = "▶"; return say("paused");
  }
  if (/\b(play|resume|continue)\b/.test(cmd)) {
    mediaEl.play().catch(() => {}); $("b-play").textContent = "⏸"; return say("playing");
  }
  if (/\b(theme|visuali[sz]ation|visuals?)\s+(bars?|wave|spectrum|orb|matrix|auto)\b/.exec(cmd)) {
    const t = RegExp.$2;
    theme = t === "auto" ? THEMES[Math.floor(Math.random() * THEMES.length)] : t.replace(/s$/, "");
    if (!THEMES.includes(theme)) theme = "bars";
    return say(`theme: ${theme}`);
  }
  if (/\btheme\b/.test(cmd)) {
    theme = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
    return say(`theme: ${theme}`);
  }
  if (/\b(viz|visuali[sz]ation|overlay|effects?)\s+(off|hide|disable|none)\b/.test(cmd) ||
      /\b(turn|switch)\s+(viz|visuali[sz]ation|overlay|effects?)\s+off\b/.test(cmd)) {
    vizOn = false; $("b-viz").classList.remove("on"); return say("viz overlay off");
  }
  if (/\b(viz|visuali[sz]ation|overlay|effects?)\s+(on|show|enable)\b/.test(cmd) ||
      /\b(turn|switch)\s+(viz|visuali[sz]ation|overlay|effects?)\s+on\b/.test(cmd)) {
    vizOn = true; $("b-viz").classList.add("on"); return say("viz overlay on");
  }
  if (/\bmute\b/.test(cmd)) { muted = !muted; gainNode && (gainNode.gain.value = muted ? 0 : 1); return say(muted ? "muted" : "unmuted"); }
  if (/\bfullscreen\b/.test(cmd)) { document.documentElement.requestFullscreen?.(); return say("fullscreen"); }
  if (/\b(help|commands?)\b/.test(cmd)) {
    return say("try: next, previous, play, pause, stop, theme wave, viz off, mute, fullscreen");
  }
  if (/^(hi|hello|yo|ada|chaba)\b/.test(cmd)) return say("viz ready — try 'next' or 'theme orb'");
  say("didn't catch a command — try 'help'");
}

function startVoice() {
  if (!SR) { say("voice not supported in this browser"); return; }
  voiceOn = true;
  $("b-voice").classList.add("on");
  const loop = () => {
    if (!voiceOn) return;
    rec = new SR();
    rec.lang = "en-US";
    rec.continuous = false;
    rec.interimResults = true;
    rec.onresult = (e) => {
      const last = e.results[e.results.length - 1];
      if (last.isFinal) execCommand(last[0].transcript);
      else heard(last[0].transcript);
    };
    rec.onend = () => { if (voiceOn) setTimeout(loop, 250); };
    rec.onerror = (e) => { if (e.error === "not-allowed") { voiceOn = false; $("b-voice").classList.remove("on"); say("mic blocked"); } };
    try { rec.start(); } catch (_) {}
  };
  loop();
  say("voice on — try 'next'");
}

/* ---------- remote actions (director "action" field / nd://cmd/*) ---- */
function execAction(cmd) {
  cmd = String(cmd || "").toLowerCase().trim();
  if (cmd === "next" || cmd === "skip" || cmd === "forward") return loadTrack(idx + 1);
  if (cmd === "prev" || cmd === "previous" || cmd === "back" || cmd === "last") return loadTrack(idx - 1);
  if (cmd === "pause" || cmd === "stop") {
    mediaEl.pause(); $("b-play").textContent = "▶";
    return say(cmd === "stop" ? "stopped" : "paused");
  }
  if (cmd === "play" || cmd === "resume" || cmd === "continue") {
    mediaEl.play().catch(() => {}); $("b-play").textContent = "⏸";
    return say("playing");
  }
  if (cmd === "toggle") {
    if (mediaEl.paused) { mediaEl.play().catch(() => {}); $("b-play").textContent = "⏸"; }
    else { mediaEl.pause(); $("b-play").textContent = "▶"; }
    return say(mediaEl.paused ? "paused" : "playing");
  }
  say("unknown action: " + cmd);
}

/* ---------- navidrome unlock gate ---------- */
function showNdGate() {
  const g = $("ndgate");
  if (g) { g.style.display = "flex"; $("ndpw").focus(); }
}
function hideNdGate() {
  const g = $("ndgate");
  if (g) g.style.display = "none";
}
async function ndUnlock() {
  const pw = ($("ndpw").value || "").trim();
  if (!pw) return;
  $("nderr").textContent = "checking…";
  try {
    NDM.unlockWithPassword(pw);
    if (!(await NDM.ping())) throw new Error("bad credentials");
    hideNdGate();
    say("navidrome unlocked");
    const r = pendingAuthRetry; pendingAuthRetry = null;
    if (r) r();
  } catch (e) {
    $("nderr").textContent = e.message || "unlock failed";
  }
}

/* ---------- library search picker ---------- */
function wireFind() {
  const panel = $("findp");
  $("b-find").onclick = () => {
    const open = panel.style.display === "none";
    panel.style.display = open ? "block" : "none";
    if (open) {
      $("findq").focus();
      if (NDM && !NDM.hasAuth()) { pendingAuthRetry = () => wireFindSearch(); showNdGate(); }
    }
  };
  $("findx").onclick = () => { panel.style.display = "none"; };
  $("findgo").onclick = wireFindSearch;
  $("findq").addEventListener("keydown", (e) => { if (e.key === "Enter") wireFindSearch(); });
}
async function wireFindSearch() {
  const q = ($("findq").value || "").trim();
  const box = $("findr");
  if (!q) return;
  if (!NDM || !NDM.hasAuth()) {
    pendingAuthRetry = () => wireFindSearch();
    showNdGate();
    return;
  }
  box.innerHTML = `<div style="opacity:.6;padding:.5rem">searching…</div>`;
  try {
    const hits = await NDM.search(q, 20);
    if (!hits.length) { box.innerHTML = `<div style="opacity:.6;padding:.5rem">no results</div>`; return; }
    box.innerHTML =
      `<div style="display:flex;justify-content:space-between;align-items:center;
        padding:.3rem .2rem .5rem;font-size:.78rem;opacity:.75">
        <span>${hits.length} result${hits.length === 1 ? "" : "s"}</span>
        <button id="findall" style="border:1px solid #3af;background:#12263a;color:#bfe3ff;
          border-radius:8px;padding:.2rem .7rem;cursor:pointer">play all</button></div>` +
      hits.map((t, i) => `
        <div class="fhr" data-i="${i}" style="display:flex;gap:.55rem;align-items:center;
          padding:.35rem .3rem;border-radius:8px;cursor:pointer">
          ${t.cover ? `<img src="${t.cover}" style="width:30px;height:30px;border-radius:5px;object-fit:cover;background:#111">` : `<div style="width:30px;height:30px;border-radius:5px;background:#111;flex:none"></div>`}
          <div style="flex:1;min-width:0"><div style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${escHtml(t.title)}</div>
          <div style="font-size:.72rem;opacity:.55;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${escHtml([t.artist, t.album].filter(Boolean).join(" · "))}</div></div>
        </div>`).join("");
    box.querySelectorAll(".fhr").forEach((el) => {
      el.onclick = () => { $("findp").style.display = "none"; setEntries([hits[+el.dataset.i]]); };
    });
    $("findall").onclick = () => { $("findp").style.display = "none"; setEntries(hits); };
  } catch (e) {
    box.innerHTML = `<div style="color:#f88;padding:.5rem">${escHtml(e.message)}</div>`;
  }
}
function escHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/* ---------- controls ---------- */
function wire() {
  $("b-play").onclick = () => {
    ensureAudio();
    if (mediaEl.paused) { mediaEl.play(); $("b-play").textContent = "⏸"; }
    else { mediaEl.pause(); $("b-play").textContent = "▶"; }
  };
  $("b-next").onclick = () => loadTrack(idx + 1);
  $("b-prev").onclick = () => loadTrack(idx - 1);
  $("b-theme").onclick = () => {
    theme = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
    say(`theme: ${theme}`);
  };
  $("b-viz").onclick = () => {
    vizOn = !vizOn;
    $("b-viz").classList.toggle("on", vizOn);
    say(vizOn ? "viz on" : "viz off");
  };
  $("b-voice").onclick = () => {
    if (voiceOn) { voiceOn = false; rec && rec.stop(); $("b-voice").classList.remove("on"); say("voice off"); }
    else startVoice();
  };
  mediaEl.addEventListener("ended", () => {
    if (tracks.length > 1) loadTrack(idx + 1);
  });
  // navidrome unlock gate
  $("ndgo").onclick = ndUnlock;
  $("ndskip").onclick = () => { hideNdGate(); pendingAuthRetry = null; };
  $("ndpw").addEventListener("keydown", (e) => { if (e.key === "Enter") ndUnlock(); });
  // keyboard
  addEventListener("keydown", (e) => {
    if (e.code === "Space") { e.preventDefault(); $("b-play").click(); }
    else if (e.code === "ArrowRight") $("b-next").click();
    else if (e.code === "ArrowLeft") $("b-prev").click();
    else if (e.key === "v") $("b-theme").click();
    else if (e.key === "o") $("b-viz").click();
    else if (e.key === "f") document.documentElement.requestFullscreen?.();
  });
}

/* ---------- meta line ---------- */
setInterval(() => {
  const el = mediaEl;
  const fmt = (s) => isFinite(s) ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}` : "--:--";
  $("meta").textContent =
    `${fmt(el.currentTime)}/${fmt(el.duration)} · theme:${theme}` +
    (voiceOn ? " · 🎙" : "") + (isVideo ? " · video" : "");
}, 500);

/* ---------- gate ---------- */
function start() {
  $("gate").style.display = "none";
  playWanted = true;
  ensureAudio();
  if (tracks.length) loadTrack(idx, true);
  else if (NDM && !NDM.hasAuth()) { /* nd refs will prompt unlock on resolve */ }
  startVoice();
}
$("gate").addEventListener("click", start);
if (P.get("auto") === "1") start();  // unattended display: needs chrome --autoplay-policy=no-user-gesture-required for sound

/* ---------- director poll ----------
   ?dir=now.json — page follows assignments written by senders
   (phone/omen/Ada/script). Assignment fields:
     src|tracks  — web paths or nd:// refs (nd://cmd/* = local action)
     navidrome   — {song|album|playlist|search|latest|preset: <arg>}
                   or an nd:// ref string
     preset      — named preset (ND.PRESETS: samples, latest, kk-favorites…)
     action      — play|pause|stop|next|prev|toggle on current playback
     theme, viz  — overlay/theme overrides
   Same assignment is ignored; `at` changes every POST so repeated
   commands (e.g. next, next) still fire. */
const DIR = P.get("dir");
let lastAssign = "";
let assignChain = Promise.resolve();

/* OPS-3754 auto-hide: the director assignment may carry `playing`
   (phone MusicPlayer state, posted by chaba-phone VizStateAgent).
   - playing === false          -> sleep (pause media, blank canvas)
   - playing === true           -> awake; but if playingAt is older
     than SLEEP_AFTER_MS the poster is presumed dead -> sleep
   - playing absent (legacy)    -> always show                     */
const SLEEP_AFTER_MS = 180000;
let sleeping = false;

function updateSleepState(j) {
  let want;
  if (j.playing === false) want = true;
  else if (j.playing === true) {
    const at = Date.parse(j.playingAt || j.at || 0);
    want = at > 0 && (Date.now() - at) > SLEEP_AFTER_MS;
  } else want = false;
  if (want === sleeping) return;
  sleeping = want;
  if (want) { try { mediaEl.pause(); } catch (_) {} }
  else { mediaEl.play().catch(() => {}); }
}

function navidromeSpecToRef(spec) {
  if (typeof spec === "string")
    return spec.startsWith("nd://") ? spec : `nd://${spec}`;
  if (spec && typeof spec === "object") {
    for (const k of ["song", "album", "playlist", "search", "preset", "latest"]) {
      if (spec[k] != null)
        return k === "latest" ? "nd://latest" : `nd://${k}/${spec[k]}`;
    }
  }
  return "nd://latest";
}

/* nd://cmd/* refs are commands, not media — they always fire and never
   participate in the media-change dedupe (repeat POSTs must refire). */
const isCmdRef = (e) => typeof e === "string" && e.startsWith("nd://cmd/");
let lastMediaKey = null;

async function applyAssignment(j) {
  let list = null;
  if (j.navidrome != null) list = [navidromeSpecToRef(j.navidrome)];
  else if (j.preset != null) list = [`nd://preset/${j.preset}`];
  else list = j.tracks || (j.src ? [j.src] : null);

  const cmds = (list || []).filter(isCmdRef).map((e) => e.slice(9));
  const mediaRefs = (list || []).filter((e) => !isCmdRef(e));
  const mk = JSON.stringify({ n: j.navidrome || null, p: j.preset || null, m: mediaRefs });
  const mediaChanged = mk !== lastMediaKey;
  lastMediaKey = mk;
  // Only re-resolve/reload when the media portion changed — action/theme/
  // viz merges onto the same assignment must not restart playback.
  if (mediaChanged && mediaRefs.length)
    await setEntries(mediaRefs, true);
  if (j.theme && THEMES.includes(j.theme)) theme = j.theme;
  if (typeof j.viz === "boolean") {
    vizOn = j.viz;
    $("b-viz").classList.toggle("on", vizOn);
  }
  for (const c of cmds) execAction(c);
  if (j.action) execAction(j.action);
}

if (DIR) {
  setInterval(async () => {
    try {
      const r = await fetch(DIR + "?t=" + Date.now(), { cache: "no-store" });
      const j = await r.json();
      updateSleepState(j);
      const assign = JSON.stringify(j);
      if (assign === lastAssign) return;
      lastAssign = assign;
      // serialize: nd:// resolution is async; don't let polls overlap
      assignChain = assignChain.then(() => applyAssignment(j)).catch(() => {});
    } catch (_) {}
  }, 4000);
}

wire();
wireFind();
setEntries(rawEntries, false);   // boot playlist (?src/?tracks/?nd or samples)
