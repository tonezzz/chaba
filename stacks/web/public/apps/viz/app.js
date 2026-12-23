/* Chaba Viz — audio-reactive music visualization + voice control.
   Card OPS-2690 (music-visualization-music-video-pipeline-39a888).
   Params: ?src=<file> (single, loops) | ?tracks=a.mp3,b.mp3 | ?theme=bars|wave|spectrum|orb|matrix
           ?viz=0 (start with overlay off — pure video playback)
           ?auto=1 (unattended display — pair with chrome
                    --autoplay-policy=no-user-gesture-required)
           ?dir=<json> (director poll — page follows {"src"|"tracks","theme"?,"viz"?}
                    assignments; canonical /api/input-bridge/viz-now on the relay,
                    file fallback /apps/yt-cache/viz/now.json) */
"use strict";

const $ = (id) => document.getElementById(id);
const P = new URLSearchParams(location.search);

/* ---------- playlist ---------- */
const DEFAULT_TRACKS = [
  "samples/kk-test-lofi-30s.mp3",
  "samples/kk-underworld.mp3",
  "samples/kk-mix1-neonhymn.mp3",
];
const VIDEO_RE = /\.(mp4|webm|mov|m4v)(\?.*)?$/i;
let tracks = P.get("tracks") ? P.get("tracks").split(",") : DEFAULT_TRACKS;
if (P.get("src")) tracks = [P.get("src")];
let idx = 0;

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
  i = (i + tracks.length) % tracks.length;
  idx = i;
  const url = tracks[i];
  isVideo = VIDEO_RE.test(url);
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
  $("track-name").textContent = `${i + 1}/${tracks.length} · ${titleOf(url)}`;
  if (autoplay) mediaEl.play().catch(() => {});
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
  ensureAudio();
  loadTrack(0);
  startVoice();
}
$("gate").addEventListener("click", start);
if (P.get("auto") === "1") start();  // unattended display: needs chrome --autoplay-policy=no-user-gesture-required for sound

/* ---------- director poll ----------
   ?dir=now.json — page follows assignments written by senders
   (phone/omen/Ada/script). Format: {"src":"media/x.mp3"} or
   {"tracks":["a","b"], "theme":"wave", "viz":true}.
   Same assignment is ignored; a new one loads immediately. */
const DIR = P.get("dir");
let lastAssign = "";
if (DIR) {
  setInterval(async () => {
    try {
      const r = await fetch(DIR + "?t=" + Date.now(), { cache: "no-store" });
      const j = await r.json();
      const assign = JSON.stringify(j);
      if (assign === lastAssign) return;
      lastAssign = assign;
      const list = j.tracks || (j.src ? [j.src] : null);
      if (!list) return;
      tracks = list;
      if (j.theme && THEMES.includes(j.theme)) theme = j.theme;
      if (typeof j.viz === "boolean") {
        vizOn = j.viz;
        $("b-viz").classList.toggle("on", vizOn);
      }
      loadTrack(0);
      say("director: " + titleOf(tracks[0]));
    } catch (_) {}
  }, 4000);
}

wire();
loadTrack(0, false);
