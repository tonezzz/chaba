/* Ada Hub — unified persona + media shell (OPS card ada-hub-persona-media-pwa)
   Tabs: Personas | Voice | Chat | Music | Photos.
   Personas are separate ada-voice backends — the hub routes, never merges. */
"use strict";

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/* ---------- personas ---------- */
const PERSONAS = [
  { id: "tony",    name: "Chaba",     desc: "Tony household — tony-ha",        base: "https://idc03.taila0626a.ts.net/apps/ha/ada-tony/",  icon: "🏠" },
  { id: "michael", name: "Ada-Michael", desc: "Michael household — michael-ha", base: "https://idc03.taila0626a.ts.net/apps/ha/ada-michael/", icon: "🧭" },
  { id: "kk",      name: "Kaewta",    desc: "KK member node — kk-ha",          base: "https://idc03.taila0626a.ts.net/apps/ha/ada-kk/",      icon: "🌸" },
];
let activePersona = localStorage.getItem("ada_hub_persona") || "tony";

function persona() { return PERSONAS.find((p) => p.id === activePersona) || PERSONAS[0]; }

function renderPersonas() {
  $("#tab-personas").innerHTML = `<div class="grid">` + PERSONAS.map((p) => `
    <div class="card">
      <h3>${p.icon} ${esc(p.name)} ${p.id === activePersona ? "· active" : ""}</h3>
      <p>${esc(p.desc)}</p>
      <button data-p="${p.id}">Select</button>
      <a class="btn ghost" href="${p.base}" target="_blank" rel="noopener">Open ↗</a>
    </div>`).join("") + `</div>`;
  $("#tab-personas").querySelectorAll("button[data-p]").forEach((b) =>
    b.onclick = () => {
      activePersona = b.dataset.p;
      localStorage.setItem("ada_hub_persona", activePersona);
      syncPersona(); renderPersonas();
    });
  $("#who").textContent = "· " + persona().name;
}

function syncPersona() {
  const p = persona();
  $("#voice-frame").src = p.base;
  $("#chat-frame").src = p.base + "chat.html";
}

/* ---------- tabs ---------- */
const TABS = ["personas", "voice", "chat", "music", "photos"];
$("#tabs").querySelectorAll("button").forEach((b) => {
  b.onclick = () => {
    $("#tabs").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
    TABS.forEach((t) => { $("#tab-" + t).hidden = t !== b.dataset.tab; });
    if (b.dataset.tab === "music") musicBoot();
    if (b.dataset.tab === "photos") photoBoot();
  };
});

/* ---------- music (navidrome subsonic) ---------- */
const NAV_BASE = "/apps/navidrome";
const NAV_USER = "kk";
const NAV_SALT = "adahub";
let navAuth = null;         // {s,t} token params
let musicView = { type: "albums" };  // {type:'albums'} | {type:'album',id,name} | {type:'artist',id,name}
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

function navStreamUrl(songId) {
  return `${NAV_BASE}/rest/stream.view?id=${encodeURIComponent(songId)}&u=${NAV_USER}&s=${navAuth.s}&t=${navAuth.t}&v=1.16.1&c=adahub`;
}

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

async function renderMusic() {
  const body = $("#music-body"), crumb = $("#music-crumb");
  try {
    if (musicView.type === "albums") {
      crumb.innerHTML = `<a data-v="albums">Music</a>`;
      const rs = await navApi("getAlbumList2", { type: "alphabeticalByName", size: "500" });
      const albums = rs.albumList2?.album || [];
      body.innerHTML = `<div class="grid">` + albums.map((a) => `
        <div class="card album" data-album="${esc(a.id)}" data-name="${esc(a.name)}">
          <div class="cover">💿</div><h3>${esc(a.name)}</h3><p>${a.songCount || ""} tracks · ${esc(a.artist || "")}</p>
        </div>`).join("") + `</div>`;
      body.querySelectorAll("[data-album]").forEach((el) =>
        el.onclick = () => { musicView = { type: "album", id: el.dataset.album, name: el.dataset.name }; renderMusic(); });
    } else {
      crumb.innerHTML = `<a data-v="albums">Music</a> / ${esc(musicView.name)}`;
      crumb.querySelector("[data-v]").onclick = () => { musicView = { type: "albums" }; renderMusic(); };
      const rs = await navApi("getAlbum", { id: musicView.id });
      const songs = rs.album?.song || [];
      body.innerHTML = songs.map((s, i) => `
        <div class="track" data-i="${i}">
          <div class="t"><b>${esc(s.title)}</b><span>${fmtDur(s.duration)} · ${esc(s.suffix || "")}</span></div>
          <button class="btn" data-act="play">▶</button>
          <button class="btn ghost" data-act="queue">＋</button>
          <a class="btn ghost" href="${navStreamUrl(s.id)}" target="_blank" rel="noopener">↗</a>
        </div>`).join("");
      body.querySelectorAll(".track").forEach((el) => {
        const s = songs[+el.dataset.i];
        el.querySelector('[data-act="play"]').onclick = () => playQueue(songs.map((x) => ({ id: x.id, title: x.title, artist: x.artist || "", album: musicView.name })), +el.dataset.i);
        el.querySelector('[data-act="queue"]').onclick = () => { queue = songs.map((x) => ({ id: x.id, title: x.title, artist: x.artist || "", album: musicView.name })); qIdx = +el.dataset.i; playCurrent(); };
      });
    }
  } catch (e) { body.innerHTML = `<div class="ph">Music error: ${esc(e.message)}</div>`; }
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
$("#pl-viz").onclick = () => {
  const t = queue[qIdx]; if (!t) return;
  const src = encodeURIComponent(navStreamUrl(t.id));
  window.open(`/apps/viz/?src=${src}&theme=spectrum&auto=1`, "_blank");
};
$("#pl-close").onclick = () => { audio.pause(); audio.removeAttribute("src"); $("#player").hidden = true; };

/* ---------- photos (immich) ---------- */
let immich = null;
async function photoBoot() {
  const stored = localStorage.getItem("ada_hub_immich");
  if (stored && !immich) { try { immich = JSON.parse(stored); } catch {} }
  if (immich) { $("#photo-unlock").hidden = true; $("#photo-main").hidden = false; renderPhotos(); }
}
$("#imm-save").onclick = async () => {
  const key = $("#imm-key").value.trim();
  const url = ($("#imm-url").value.trim() || "http://100.72.146.39:2283").replace(/\/$/, "");
  if (!key) return;
  try {
    const r = await fetch(`${url}/api/server/ping`, { headers: { "x-api-key": key } });
    if (!r.ok) throw new Error("HTTP " + r.status);
    immich = { key, url };
    localStorage.setItem("ada_hub_immich", JSON.stringify(immich));
    $("#photo-unlock").hidden = true; $("#photo-main").hidden = false;
    renderPhotos();
  } catch (e) { $("#imm-err").textContent = "Unlock failed: " + e.message; }
};
async function renderPhotos() {
  const body = $("#photo-body"), crumb = $("#photo-crumb");
  crumb.innerHTML = `<a data-v="recent">Photos</a> · recent`;
  crumb.querySelector("[data-v]").onclick = () => renderPhotos();
  try {
    const r = await fetch(`${immich.url}/api/assets?size=preview&limit=60&order=desc`,
      { headers: { "x-api-key": immich.key } });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const assets = await r.json();
    const list = assets.assets || [];
    if (!list.length) { body.innerHTML = `<div class="ph">No assets</div>`; return; }
    // thumbnails need the api key — <img> can't send headers, so fetch blobs
    body.innerHTML = list.map((a, i) => `
      <figure><a href="${immich.url}/photos/${esc(a.id)}" target="_blank" rel="noopener">
      <img loading="lazy" data-i="${i}" alt=""></a></figure>`).join("");
    const imgs = body.querySelectorAll("img");
    list.forEach(async (a, i) => {
      try {
        const tr = await fetch(`${immich.url}/api/assets/${a.id}/thumbnail?size=preview`,
          { headers: { "x-api-key": immich.key } });
        if (!tr.ok) return;
        imgs[i].src = URL.createObjectURL(await tr.blob());
      } catch {}
    });
  } catch (e) { body.innerHTML = `<div class="ph">Photos error: ${esc(e.message)}</div>`; }
}

/* ---------- boot ---------- */
renderPersonas();
syncPersona();
