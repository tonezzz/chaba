/* Ada Hub — unified persona + media shell (OPS card ada-hub-persona-media-pwa)
   Tabs: Voice | Chat | Music | Photos | Personas | Board | Remote (guacamole iframe).
   Personas are separate ada-voice backends — the hub routes, never merges. */
"use strict";

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/* ---------- personas ---------- */
const PERSONAS = [
  { id: "tony",    name: "Chaba",      desc: "Tony household — tony-ha",       base: "https://idc03.taila0626a.ts.net/apps/ha/ada-tony/",  icon: "🏠" },
  { id: "michael", name: "Ada-Michael", desc: "Michael household — michael-ha", base: "https://idc03.taila0626a.ts.net/apps/ha/ada-michael/", icon: "🧭" },
  { id: "kk",      name: "Kaewta",     desc: "KK member node — kk-ha",         base: "https://idc03.taila0626a.ts.net/apps/ha/ada-kk/",      icon: "🌸" },
];
let activePersona = localStorage.getItem("ada_hub_persona") || "tony";
const personaHealth = {};   // id -> "up" | "down" | "checking"
const frameLoaded = { chat: false, remote: false };

function persona() { return PERSONAS.find((p) => p.id === activePersona) || PERSONAS[0]; }

/* /api/health is cross-origin with no CORS headers — a plain fetch fails
   even when the backend is healthy. Try a CORS read first (works if the
   backend ever adds ACAO), else fall back to a no-cors probe: it resolves
   on any completed response, so "up" means reachable. */
async function pingPersona(p) {
  const url = p.base + "api/health";
  try {
    const r = await fetch(url, { cache: "no-store" });
    return r.ok ? "up" : "down";
  } catch {
    try {
      await fetch(url, { mode: "no-cors", cache: "no-store" });
      return "up";
    } catch { return "down"; }
  }
}

async function refreshPersonaHealth() {
  await Promise.all(PERSONAS.map(async (p) => {
    personaHealth[p.id] = "checking";
    personaHealth[p.id] = await pingPersona(p);
    if (!$("#tab-personas").hidden) renderPersonas();
    window.AdaVoice?.renderVoiceChips();
  }));
}

function renderPersonas() {
  $("#tab-personas").innerHTML = `<div class="grid">` + PERSONAS.map((p) => {
    const h = personaHealth[p.id] || "checking";
    return `
    <div class="card">
      <h3><span style="font-size:26px">${p.icon}</span> ${esc(p.name)}
        <span class="status-dot ${h === "up" ? "up" : h === "down" ? "down" : "checking"}" title="${h}"></span>
        ${p.id === activePersona ? "· active" : ""}</h3>
      <p>${esc(p.desc)}</p>
      <button data-p="${p.id}">Select</button>
      <a class="btn ghost" href="${p.base}" target="_blank" rel="noopener">Open ↗</a>
    </div>`;
  }).join("") + `</div>`;
  $("#tab-personas").querySelectorAll("button[data-p]").forEach((b) =>
    b.onclick = () => selectPersona(b.dataset.p));
  $("#who").textContent = "· " + persona().name;
  window.AdaVoice?.renderVoiceChips();
}

/* persona switch is the cross-persona handoff: chat iframe re-points and a
   live hub voice session reconnects to the newly active backend. */
async function selectPersona(id) {
  if (id === activePersona) return;
  activePersona = id;
  localStorage.setItem("ada_hub_persona", activePersona);
  syncPersona(); renderPersonas();
  await window.AdaVoice?.voicePersonaChanged?.();
}

/* chat iframe loads lazily on first tab activation. Voice is hub-native
   (voice.js) — no iframe; persona().base stays the deep-link target. */
function syncPersona() {
  if (frameLoaded.chat) $("#chat-frame").src = persona().base + "chat.html";
}

/* ---------- tabs ---------- */
const TABS = ["voice", "chat", "music", "photos", "personas", "board", "remote"];
$("#tabs").querySelectorAll("button").forEach((b) => {
  b.onclick = () => {
    $("#tabs").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
    TABS.forEach((t) => { $("#tab-" + t).hidden = t !== b.dataset.tab; });
    const tab = b.dataset.tab;
    if (tab === "chat" && !frameLoaded.chat) {
      frameLoaded.chat = true; $("#chat-frame").src = persona().base + "chat.html";
    }
    /* Guacamole lives on the tony-dell edge only — absolute URL so the hub
       still works when opened via idc02 (same pattern as NAV_BASE). */
    if (tab === "remote" && !frameLoaded.remote) {
      frameLoaded.remote = true;
      $("#remote-frame").src = "https://tony-dell.taila0626a.ts.net/apps/guac/";
    }
    if (tab === "music") musicBoot();
    if (tab === "photos") photoBoot();
  };
});

/* ---------- music (navidrome subsonic) ---------- */
/* Absolute tony-dell edge URL — navidrome is routed on tony-dell-web only,
   so a relative /apps/navidrome 404s when the hub is opened via idc02.
   Navidrome sends ACAO:* so cross-origin fetch/img/audio all work. */
const NAV_BASE = "https://tony-dell.taila0626a.ts.net/apps/navidrome";
const NAV_USER = "kk";
const NAV_SALT = "adahub";
let navAuth = null;         // {s,t} token params
let musicView = { type: "albums" };  // albums | album | search
let queue = [], qIdx = -1, qSrc = null;

/* md5 (Paul Johnston public-domain impl) for Subsonic token auth t=md5(pw+salt).
   ASCII inputs only — navidrome passwords/salts are ASCII. */
function md5(inputString) {
  var hc = "0123456789abcdef";
  function rh(n) { var j, s = ""; for (j = 0; j <= 3; j++) s += hc.charAt((n >> (j * 8 + 4)) & 0x0F) + hc.charAt((n >> (j * 8)) & 0x0F); return s; }
  function ad(x, y) { var l = (x & 0xFFFF) + (y & 0xFFFF); var m = (x >> 16) + (y >> 16) + (l >> 16); return (m << 16) | (l & 0xFFFF); }
  function rl(n, c) { return (n << c) | (n >>> (32 - c)); }
  function cm(q, a, b, x, s, t) { return ad(rl(ad(ad(a, q), ad(x, t)), s), b); }
  function ff(a, b, c, d, x, s, t) { return cm((b & c) | ((~b) & d), a, b, x, s, t); }
  function gg(a, b, c, d, x, s, t) { return cm((b & d) | (c & (~d)), a, b, x, s, t); }
  function hh(a, b, c, d, x, s, t) { return cm(b ^ c ^ d, a, b, x, s, t); }
  function ii(a, b, c, d, x, s, t) { return cm(c ^ (b | (~d)), a, b, x, s, t); }
  function sb(x) {
    var i; var nblk = ((x.length + 8) >> 6) + 1; var blks = new Array(nblk * 16);
    for (i = 0; i < nblk * 16; i++) blks[i] = 0;
    for (i = 0; i < x.length; i++) blks[i >> 2] |= x.charCodeAt(i) << ((i % 4) * 8);
    blks[i >> 2] |= 0x80 << ((i % 4) * 8); blks[nblk * 16 - 2] = x.length * 8;
    return blks;
  }
  var i, x = sb(inputString), a = 1732584193, b = -271733879, c = -1732584194, d = 271733878, olda, oldb, oldc, oldd;
  for (i = 0; i < x.length; i += 16) {
    olda = a; oldb = b; oldc = c; oldd = d;
    a = ff(a, b, c, d, x[i + 0], 7, -680876936); d = ff(d, a, b, c, x[i + 1], 12, -389564586); c = ff(c, d, a, b, x[i + 2], 17, 606105819); b = ff(b, c, d, a, x[i + 3], 22, -1044525330);
    a = ff(a, b, c, d, x[i + 4], 7, -176418897); d = ff(d, a, b, c, x[i + 5], 12, 1200080426); c = ff(c, d, a, b, x[i + 6], 17, -1473231341); b = ff(b, c, d, a, x[i + 7], 22, -45705983);
    a = ff(a, b, c, d, x[i + 8], 7, 1770035416); d = ff(d, a, b, c, x[i + 9], 12, -1958414417); c = ff(c, d, a, b, x[i + 10], 17, -42063); b = ff(b, c, d, a, x[i + 11], 22, -1990404162);
    a = ff(a, b, c, d, x[i + 12], 7, 1804603682); d = ff(d, a, b, c, x[i + 13], 12, -40341101); c = ff(c, d, a, b, x[i + 14], 17, -1502002290); b = ff(b, c, d, a, x[i + 15], 22, 1236535329);
    a = gg(a, b, c, d, x[i + 1], 5, -165796510); d = gg(d, a, b, c, x[i + 6], 9, -1069501632); c = gg(c, d, a, b, x[i + 11], 14, 643717713); b = gg(b, c, d, a, x[i + 0], 20, -373897302);
    a = gg(a, b, c, d, x[i + 5], 5, -701558691); d = gg(d, a, b, c, x[i + 10], 9, 38016083); c = gg(c, d, a, b, x[i + 15], 14, -660478335); b = gg(b, c, d, a, x[i + 4], 20, -405537848);
    a = gg(a, b, c, d, x[i + 9], 5, 568446438); d = gg(d, a, b, c, x[i + 14], 9, -1019803690); c = gg(c, d, a, b, x[i + 3], 14, -187363961); b = gg(b, c, d, a, x[i + 8], 20, 1163531501);
    a = gg(a, b, c, d, x[i + 13], 5, -1444681467); d = gg(d, a, b, c, x[i + 2], 9, -51403784); c = gg(c, d, a, b, x[i + 7], 14, 1735328473); b = gg(b, c, d, a, x[i + 12], 20, -1926607734);
    a = hh(a, b, c, d, x[i + 5], 4, -378558); d = hh(d, a, b, c, x[i + 8], 11, -2022574463); c = hh(c, d, a, b, x[i + 11], 16, 1839030562); b = hh(b, c, d, a, x[i + 14], 23, -35309556);
    a = hh(a, b, c, d, x[i + 1], 4, -1530992060); d = hh(d, a, b, c, x[i + 4], 11, 1272893353); c = hh(c, d, a, b, x[i + 7], 16, -155497632); b = hh(b, c, d, a, x[i + 10], 23, -1094730640);
    a = hh(a, b, c, d, x[i + 13], 4, 681279174); d = hh(d, a, b, c, x[i + 0], 11, -358537222); c = hh(c, d, a, b, x[i + 3], 16, -722521979); b = hh(b, c, d, a, x[i + 6], 23, 76029189);
    a = hh(a, b, c, d, x[i + 9], 4, -640364487); d = hh(d, a, b, c, x[i + 12], 11, -421815835); c = hh(c, d, a, b, x[i + 15], 16, 530742520); b = hh(b, c, d, a, x[i + 2], 23, -995338651);
    a = ii(a, b, c, d, x[i + 0], 6, -198630844); d = ii(d, a, b, c, x[i + 7], 10, 1126891415); c = ii(c, d, a, b, x[i + 14], 15, -1416354905); b = ii(b, c, d, a, x[i + 5], 21, -57434055);
    a = ii(a, b, c, d, x[i + 12], 6, 1700485571); d = ii(d, a, b, c, x[i + 3], 10, -1894986606); c = ii(c, d, a, b, x[i + 10], 15, -1051523); b = ii(b, c, d, a, x[i + 1], 21, -2054922799);
    a = ii(a, b, c, d, x[i + 8], 6, 1873313359); d = ii(d, a, b, c, x[i + 15], 10, -30611744); c = ii(c, d, a, b, x[i + 6], 15, -1560198380); b = ii(b, c, d, a, x[i + 13], 21, 1309151649);
    a = ii(a, b, c, d, x[i + 4], 6, -145523070); d = ii(d, a, b, c, x[i + 11], 10, -1120210379); c = ii(c, d, a, b, x[i + 2], 15, 718787259); b = ii(b, c, d, a, x[i + 9], 21, -343485551);
    a = ad(a, olda); b = ad(b, oldb); c = ad(c, oldc); d = ad(d, oldd);
  }
  return rh(a) + rh(b) + rh(c) + rh(d);
}

async function navApi(ep, params) {
  const q = new URLSearchParams({ u: NAV_USER, s: navAuth.s, t: navAuth.t, v: "1.16.1", c: "adahub", f: "json", ...params });
  const r = await fetch(`${NAV_BASE}/rest/${ep}?${q}`);
  const j = await r.json();
  const rs = j["subsonic-response"];
  if (rs.status !== "ok") throw new Error(rs.error?.message || "navidrome error");
  return rs;
}

function navImgUrl(kind, id) {
  return `${NAV_BASE}/rest/${kind}.view?id=${encodeURIComponent(id)}&u=${NAV_USER}&s=${navAuth.s}&t=${navAuth.t}&v=1.16.1&c=adahub`;
}
function navStreamUrl(songId) { return navImgUrl("stream", songId); }
function navCoverUrl(coverArt) { return coverArt ? navImgUrl("getCoverArt", coverArt) : ""; }

function fmtDur(sec) { sec = Math.round(+sec || 0); return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`; }

async function musicBoot() {
  const stored = localStorage.getItem("ada_hub_navauth");
  if (stored && !navAuth) { try { navAuth = JSON.parse(stored); } catch {} }
  if (navAuth) { $("#music-unlock").hidden = true; $("#music-main").hidden = false; renderMusic(); }
}

$("#nav-save").onclick = async () => {
  const pw = $("#nav-pw").value.trim();
  if (!pw) return;
  try {
    const t = md5(pw + NAV_SALT);
    navAuth = { s: NAV_SALT, t };
    // verify
    await navApi("ping.view", {});
    localStorage.setItem("ada_hub_navauth", JSON.stringify(navAuth));
    localStorage.removeItem("ada_hub_navpw"); // never store raw pw
    $("#music-unlock").hidden = true; $("#music-main").hidden = false;
    renderMusic();
  } catch (e) { $("#nav-err").textContent = "Unlock failed: " + e.message; }
};

function albumCard(a) {
  const cover = navCoverUrl(a.coverArt);
  return `
    <div class="card album" data-album="${esc(a.id)}" data-name="${esc(a.name)}">
      <div class="cover">${cover ? `<img loading="lazy" src="${cover}" alt="" onerror="this.outerHTML='💿'">` : "💿"}</div>
      <h3>${esc(a.name)}</h3><p>${a.songCount || ""} tracks · ${esc(a.artist || "")}</p>
    </div>`;
}

function trackRow(s, i, ctxName) {
  return `
    <div class="track" data-i="${i}">
      <div class="t"><b>${esc(s.title)}</b><span>${fmtDur(s.duration)} · ${esc(s.artist || "")} · ${esc(s.album || ctxName || "")}</span></div>
      <button class="btn" data-act="play">▶</button>
      <button class="btn ghost" data-act="queue">＋</button>
      <button class="btn ghost" data-act="viz">🎆</button>
      <a class="btn ghost" href="${navStreamUrl(s.id)}" target="_blank" rel="noopener">↗</a>
    </div>`;
}
function bindTracks(body, songs, ctxName) {
  body.querySelectorAll(".track").forEach((el) => {
    const s = songs[+el.dataset.i];
    el.querySelector('[data-act="play"]').onclick = () => playQueue(songs.map((x) => ({ id: x.id, title: x.title, artist: x.artist || "", album: x.album || ctxName || "" })), +el.dataset.i);
    el.querySelector('[data-act="queue"]').onclick = () => { queue = songs.map((x) => ({ id: x.id, title: x.title, artist: x.artist || "", album: x.album || ctxName || "" })); qIdx = +el.dataset.i; playCurrent(); };
    el.querySelector('[data-act="viz"]').onclick = () =>
      openViz({ id: s.id, title: s.title, artist: s.artist || "", album: s.album || ctxName || "" });
  });
}

async function renderMusic() {
  const body = $("#music-body"), crumb = $("#music-crumb");
  $("#music-more").hidden = true;
  try {
    if (musicView.type === "albums") {
      crumb.innerHTML = `<a data-v="albums">Music</a>`;
      const rs = await navApi("getAlbumList2", { type: "alphabeticalByName", size: "500" });
      const albums = rs.albumList2?.album || [];
      body.innerHTML = `<div class="grid">` + albums.map(albumCard).join("") + `</div>`;
      body.querySelectorAll("[data-album]").forEach((el) =>
        el.onclick = () => { musicView = { type: "album", id: el.dataset.album, name: el.dataset.name }; renderMusic(); });
    } else if (musicView.type === "album") {
      crumb.innerHTML = `<a data-v="albums">Music</a> / ${esc(musicView.name)}`;
      crumb.querySelector("[data-v]").onclick = () => { musicView = { type: "albums" }; renderMusic(); };
      const rs = await navApi("getAlbum", { id: musicView.id });
      const songs = rs.album?.song || [];
      body.innerHTML = songs.map((s, i) => trackRow(s, i, musicView.name)).join("");
      bindTracks(body, songs, musicView.name);
    } else if (musicView.type === "search") {
      crumb.innerHTML = `Search: “${esc(musicView.q)}” · <a data-v="albums">Music</a>`;
      crumb.querySelector("[data-v]").onclick = () => { musicView = { type: "albums" }; renderMusic(); };
      const rs = await navApi("search3", { query: musicView.q, songCount: "30", albumCount: "30", artistCount: "0" });
      const sr = rs.searchResult3 || {};
      const songs = sr.song || [], albums = sr.album || [];
      body.innerHTML =
        (albums.length ? `<h3 style="margin:10px 0 6px">Albums</h3><div class="grid">` + albums.map(albumCard).join("") + `</div>` : "") +
        (songs.length ? `<h3 style="margin:14px 0 6px">Songs</h3>` + songs.map((s, i) => trackRow(s, i, "")).join("") : "") +
        (!songs.length && !albums.length ? `<div class="ph">No results</div>` : "");
      body.querySelectorAll("[data-album]").forEach((el) =>
        el.onclick = () => { musicView = { type: "album", id: el.dataset.album, name: el.dataset.name }; renderMusic(); });
      bindTracks(body, songs, "");
    }
  } catch (e) { body.innerHTML = `<div class="ph">Music error: ${esc(e.message)}</div>`; }
}

$("#music-search").onclick = doMusicSearch;
$("#music-q").addEventListener("keydown", (e) => { if (e.key === "Enter") doMusicSearch(); });
async function doMusicSearch() {
  const q = $("#music-q").value.trim();
  if (!q) { musicView = { type: "albums" }; renderMusic(); return; }
  musicView = { type: "search", q };
  renderMusic();
}

const audio = $("#audio");
function playQueue(list, i) { queue = list; qIdx = i; playCurrent(); }
function playCurrent() {
  const t = queue[qIdx]; if (!t) return;
  qSrc = { title: t.title, sub: `${t.artist} — ${t.album}`, item: t };
  audio.src = navStreamUrl(t.id);
  audio.play().catch(() => {});
  showPlayer();
  if (castOn) castNowPlaying();
}

/* ---------- now-playing → screens cast (P4) ----------
   POST /api/input-bridge/viz {src, theme} — vcast displays running
   /apps/viz/?dir=/api/input-bridge/viz-now pick the assignment up on their
   4s poll (OPS-2690 director channel). src is the absolute navidrome
   stream URL so displays on any edge/host can fetch it (navidrome sends
   ACAO:*). NOTE: the URL carries the Subsonic s+t token — it is persisted
   in viz-now.json on idc03 until the next assignment (tailnet-only file,
   same trust domain as the bridge itself). */
let castOn = localStorage.getItem("ada_hub_cast") === "1";
function updateCastButton() {
  const b = $("#pl-cast");
  if (b) { b.textContent = castOn ? "📺◉" : "📺"; b.classList.toggle("on", castOn); }
}
async function castNowPlaying() {
  if (!qSrc?.item) return;
  try {
    const r = await fetch("/api/input-bridge/viz", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ src: navStreamUrl(qSrc.item.id), theme: "spectrum" }),
    });
    const j = await r.json().catch(() => ({}));
    flashPlayer(r.ok && j.ok ? "📺 cast → screens" : "📺 cast failed");
  } catch { flashPlayer("📺 cast unreachable"); }
}
/* The bridge REQUIRES src|tracks on every POST (viz:false alone 400s) and
   has no "clear" semantic — viz-now.json keeps the last assignment until
   replaced. Cast-off therefore assigns a 20 ms silent WAV data-URI with
   viz:false: displays reload it, the viz overlay hides, screens go quiet.
   (272 b64 chars — under the bridge's 500-char src cap.) */
const CAST_SILENT = "data:audio/wav;base64,UklGRsQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YaAAAACAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICA";
async function castOff() {
  try {
    await fetch("/api/input-bridge/viz", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ src: CAST_SILENT, viz: false }),
    });
  } catch {}
}
let flashTimer = null;
function flashPlayer(msg) {
  const el = $("#pl-sub");
  if (!el || !qSrc) return;
  el.textContent = msg;
  clearTimeout(flashTimer);
  flashTimer = setTimeout(() => { if (qSrc) el.textContent = qSrc.sub; }, 1800);
}
function openViz(item) {
  // absolute stream URL — the viz page may be opened on any edge and the
  // display fetching it may sit on a different origin than the hub.
  const src = encodeURIComponent(navStreamUrl(item.id));
  window.open(`/apps/viz/?src=${src}&theme=spectrum&auto=1`, "_blank");
}
function showPlayer() {
  $("#player").hidden = false;
  $("#pl-title").textContent = qSrc.title;
  $("#pl-sub").textContent = qSrc.sub;
  $("#pl-toggle").textContent = audio.paused ? "▶" : "⏸";
}
audio.addEventListener("play", showPlayer);
audio.addEventListener("pause", showPlayer);
audio.addEventListener("ended", () => { if (qIdx < queue.length - 1) { qIdx++; playCurrent(); } });
$("#pl-toggle").onclick = () => (audio.paused ? audio.play() : audio.pause()).catch(() => {});
$("#pl-next").onclick = () => { if (qIdx < queue.length - 1) { qIdx++; playCurrent(); } };
$("#pl-prev").onclick = () => { if (qIdx > 0) { qIdx--; playCurrent(); } };
$("#pl-viz").onclick = () => { if (qSrc?.item) openViz(qSrc.item); };
$("#pl-cast")?.addEventListener("click", async () => {
  castOn = !castOn;
  localStorage.setItem("ada_hub_cast", castOn ? "1" : "0");
  updateCastButton();
  if (castOn) await castNowPlaying(); else await castOff();
});
updateCastButton();
$("#pl-close").onclick = () => { audio.pause(); audio.removeAttribute("src"); $("#player").hidden = true; };

/* ---------- photos (immich) ----------
   Same-origin proxy /apps/immich is the default — Immich sends no CORS
   headers and the hub is https, so a direct cross-origin fetch is blocked.
   A direct tailnet URL still works as a fallback for edges without the
   proxy route. API shape verified against immich v3.4.2 (2026-12-22):
   recents/albums = POST /api/search/metadata + GET /api/albums;
   thumbs = GET /api/assets/{id}/thumbnail?size=thumbnail. */
const IMMICH_DEFAULT = "/apps/immich";
let immich = null;          // {key, base}
let photoView = { type: "recent", page: 0 };
const PHOTO_PAGE = 60;

function immichBase() { return (immich?.base || IMMICH_DEFAULT).replace(/\/$/, ""); }

async function immichApi(path, { method = "GET", body } = {}) {
  const r = await fetch(`${immichBase()}${path}`, {
    method,
    headers: { "x-api-key": immich.key, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const ct = r.headers.get("content-type") || "";
  if (!ct.includes("json")) {
    const hint = immichBase().startsWith("/")
      ? " — /apps/immich proxy missing on this edge; set Server to https://con01.taila0626a.ts.net"
      : "";
    throw new Error(`HTTP ${r.status}${hint}`);
  }
  const j = await r.json();
  if (!r.ok) throw new Error(j.message || `HTTP ${r.status}`);
  return j;
}

async function photoBoot() {
  const stored = localStorage.getItem("ada_hub_immich");
  if (stored && !immich) {
    try {
      const s = JSON.parse(stored);
      // v1 stored {key,url} with the direct tailnet default — that origin
      // can't pass CORS from the https hub, so upgrade it to the proxy.
      const legacyDefault = "http://100.72.146.39:2283";
      const base = s.base || (s.url && s.url.replace(/\/$/, "") !== legacyDefault ? s.url : IMMICH_DEFAULT);
      immich = { key: s.key, base: (base || IMMICH_DEFAULT).replace(/\/$/, "") };
    } catch {}
  }
  if (immich) { $("#photo-unlock").hidden = true; $("#photo-main").hidden = false; renderPhotos(); }
}

$("#imm-save").onclick = async () => {
  const key = $("#imm-key").value.trim();
  const base = ($("#imm-url").value.trim() || IMMICH_DEFAULT).replace(/\/$/, "");
  if (!key) return;
  try {
    immich = { key, base };
    await immichApi("/api/search/metadata", { method: "POST", body: { size: 1, page: 1 } });
    localStorage.setItem("ada_hub_immich", JSON.stringify(immich));
    $("#photo-unlock").hidden = true; $("#photo-main").hidden = false;
    photoView = { type: "recent", page: 0 };
    renderPhotos();
  } catch (e) {
    immich = null;
    $("#imm-err").textContent = "Unlock failed: " + e.message;
  }
};

function assetThumb(id) {
  return `${immichBase()}/api/assets/${id}/thumbnail?size=thumbnail`;
}
async function blobImg(url) {
  const r = await fetch(url, { headers: { "x-api-key": immich.key } });
  if (!r.ok) return null;
  return URL.createObjectURL(await r.blob());
}
function fillThumbs(container) {
  container.querySelectorAll("img[data-asset]").forEach(async (img) => {
    try {
      const u = await blobImg(assetThumb(img.dataset.asset));
      if (u) img.src = u;
    } catch {}
  });
}
function assetFigure(a) {
  const when = (a.localDateTime || a.fileCreatedAt || "").slice(0, 10);
  return `<figure data-id="${esc(a.id)}"><img loading="lazy" data-asset="${esc(a.id)}" alt="${esc(a.originalFileName || "")}"><figcaption style="font-size:11px;color:var(--dim)">${esc(when)}${a.type === "VIDEO" ? " ▶" : ""}</figcaption></figure>`;
}
async function openAsset(id) {
  try {
    const u = await blobImg(`${immichBase()}/api/assets/${id}/original`);
    if (u) window.open(u, "_blank");
  } catch {}
}

async function renderPhotos(append = false) {
  const body = $("#photo-body"), crumb = $("#photo-crumb"), more = $("#photo-more");
  more.hidden = true;
  try {
    if (photoView.type === "albums") {
      crumb.innerHTML = `<a data-v="recent">Photos</a> · albums`;
      crumb.querySelector("[data-v]").onclick = () => { photoView = { type: "recent", page: 0 }; renderPhotos(); };
      const albums = await immichApi("/api/albums");
      const list = Array.isArray(albums) ? albums : (albums.items || []);
      if (!list.length) { body.innerHTML = `<div class="ph">No albums</div>`; return; }
      body.innerHTML = `<div class="grid">` + list.map((a) => `
        <div class="card album" data-album="${esc(a.id)}" data-name="${esc(a.albumName)}">
          <div class="cover">${a.albumThumbnailAssetId ? `<img loading="lazy" data-asset="${esc(a.albumThumbnailAssetId)}" alt="" onerror="this.outerHTML='🖼️'">` : "🖼️"}</div>
          <h3>${esc(a.albumName)}</h3><p>${a.assetCount ?? ""} items</p>
        </div>`).join("") + `</div>`;
      fillThumbs(body);
      body.querySelectorAll("[data-album]").forEach((el) =>
        el.onclick = () => { photoView = { type: "album", id: el.dataset.album, name: el.dataset.name, page: 0 }; renderPhotos(); });
      return;
    }

    // asset grid views: recent | album
    if (photoView.type === "recent") {
      crumb.innerHTML = `<a data-v="albums">Photos</a> · recent`;
      crumb.querySelector("[data-v]").onclick = () => { photoView = { type: "albums" }; renderPhotos(); };
    } else {
      crumb.innerHTML = `<a data-v="recent">Photos</a> / ${esc(photoView.name)}`;
      crumb.querySelector("[data-v]").onclick = () => { photoView = { type: "recent", page: 0 }; renderPhotos(); };
    }
    const page = photoView.page || 0;
    const res = await immichApi("/api/search/metadata", {
      method: "POST",
      body: { size: PHOTO_PAGE, page: page + 1,
              ...(photoView.type === "album" ? { albumIds: [photoView.id] } : {}) },
    });
    const items = res.assets?.items || [];
    if (!append) body.innerHTML = "";
    if (!items.length && !append) { body.innerHTML = `<div class="ph">No photos</div>`; return; }
    const wrap = document.createElement("div");
    wrap.innerHTML = items.map(assetFigure).join("");
    body.appendChild(wrap);
    body.querySelectorAll("figure[data-id]").forEach((f) =>
      f.onclick = () => openAsset(f.dataset.id));
    fillThumbs(body);
    if (items.length === PHOTO_PAGE) {
      photoView.page = page + 1;
      more.hidden = false;
      more.onclick = () => renderPhotos(true);
    }
  } catch (e) {
    if (!append) body.innerHTML = `<div class="ph">Photos error: ${esc(e.message)}</div>`;
  }
}

/* ---------- boot ---------- */
renderPersonas();
refreshPersonaHealth();
setInterval(refreshPersonaHealth, 60000);
window.adaHubPersonas = () => PERSONAS;
window.adaHubActive = () => persona();
window.adaHubHealth = () => personaHealth;
window.adaHubSelect = (id) => selectPersona(id);
