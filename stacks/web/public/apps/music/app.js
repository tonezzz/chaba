/* Chaba Music — Navidrome Subsonic client (shared by chaba webapp + Chaba PWA).
   Same client core as the Ada Hub Music tab; standalone page so board2 and
   phoneapp can embed it side by side. Auth = Subsonic token t=md5(pw+salt)
   computed client-side; only the token is stored (localStorage). */
"use strict";

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/* Absolute tony-dell edge URL — navidrome is routed on tony-dell-web only;
   ACAO:* makes cross-origin fetch/img/audio work from any edge/host. */
const NAV_BASE = "https://tony-dell.taila0626a.ts.net/apps/navidrome";
const NAV_USER = "kk";
const NAV_SALT = "chabamusic";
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
  const q = new URLSearchParams({ u: NAV_USER, s: navAuth.s, t: navAuth.t, v: "1.16.1", c: "chabamusic", f: "json", ...params });
  const r = await fetch(`${NAV_BASE}/rest/${ep}?${q}`);
  const j = await r.json();
  const rs = j["subsonic-response"];
  if (rs.status !== "ok") throw new Error(rs.error?.message || "navidrome error");
  return rs;
}

function navImgUrl(kind, id) {
  return `${NAV_BASE}/rest/${kind}.view?id=${encodeURIComponent(id)}&u=${NAV_USER}&s=${navAuth.s}&t=${navAuth.t}&v=1.16.1&c=chabamusic`;
}
function navStreamUrl(songId) { return navImgUrl("stream", songId); }
function navCoverUrl(coverArt) { return coverArt ? navImgUrl("getCoverArt", coverArt) : ""; }

function fmtDur(sec) { sec = Math.round(+sec || 0); return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`; }

async function musicBoot() {
  const stored = localStorage.getItem("chaba_music_auth");
  if (stored && !navAuth) { try { navAuth = JSON.parse(stored); } catch {} }
  if (navAuth) {
    try { await navApi("ping.view", {}); }
    catch { navAuth = null; localStorage.removeItem("chaba_music_auth"); }
  }
  if (navAuth) { $("#unlock").hidden = true; $("#main").hidden = false; renderMusic(); }
}

$("#nav-save").onclick = async () => {
  const pw = $("#nav-pw").value.trim();
  if (!pw) return;
  try {
    navAuth = { s: NAV_SALT, t: md5(pw + NAV_SALT) };
    await navApi("ping.view", {});
    localStorage.setItem("chaba_music_auth", JSON.stringify(navAuth));
    $("#unlock").hidden = true; $("#main").hidden = false;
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
    const mk = () => songs.map((x) => ({ id: x.id, title: x.title, artist: x.artist || "", album: x.album || ctxName || "" }));
    el.querySelector('[data-act="play"]').onclick = () => playQueue(mk(), +el.dataset.i);
    el.querySelector('[data-act="queue"]').onclick = () => { queue = mk(); qIdx = +el.dataset.i; playCurrent(); };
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
        (albums.length ? `<h3 style="margin:10px 0 6px;font-size:12px;color:var(--faint);text-transform:uppercase;letter-spacing:.06em">Albums</h3><div class="grid">` + albums.map(albumCard).join("") + `</div>` : "") +
        (songs.length ? `<h3 style="margin:14px 0 6px;font-size:12px;color:var(--faint);text-transform:uppercase;letter-spacing:.06em">Songs</h3>` + songs.map((s, i) => trackRow(s, i, "")).join("") : "") +
        (!songs.length && !albums.length ? `<div class="ph">No results</div>` : "");
      body.querySelectorAll("[data-album]").forEach((el) =>
        el.onclick = () => { musicView = { type: "album", id: el.dataset.album, name: el.dataset.name }; renderMusic(); });
      bindTracks(body, songs, "");
    }
  } catch (e) { body.innerHTML = `<div class="ph">Music error: ${esc(e.message)}</div>`; }
}

$("#music-search").onclick = doMusicSearch;
$("#music-q").addEventListener("keydown", (e) => { if (e.key === "Enter") doMusicSearch(); });
function doMusicSearch() {
  const q = $("#music-q").value.trim();
  if (!q) { musicView = { type: "albums" }; renderMusic(); return; }
  musicView = { type: "search", q };
  renderMusic();
}

const audio = $("#audio");
function playQueue(list, i) { queue = list; qIdx = i; playCurrent(); }
function playCurrent() {
  const t = queue[qIdx]; if (!t) return;
  qSrc = { title: t.title, sub: `${t.artist} — ${t.album}` };
  audio.src = navStreamUrl(t.id);
  audio.play().catch(() => {});
  showPlayer();
}
function openViz(item) {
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
$("#pl-viz").onclick = () => { if (qSrc) {
  // viz needs the song id — recover from queue item when possible
  const t = queue[qIdx];
  if (t) openViz({ id: t.id, title: t.title, artist: t.artist, album: t.album });
} };
$("#pl-close").onclick = () => { audio.pause(); audio.removeAttribute("src"); $("#player").hidden = true; };

musicBoot();
