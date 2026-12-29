/* Chaba Viz — Navidrome Subsonic client + nd:// reference resolution.
   Card live-music-viz-apps-viz (OPS-3335). Loaded before app.js.

   Same-origin on the tony-dell edge: /apps/navidrome/* -> 127.0.0.1:4533.
   Auth = Subsonic token t=md5(password+salt); the page never sees the
   password — it is exchanged once for {s,t} and kept in localStorage under
   the same key /apps/music/ uses (chaba_music_auth), so unlocking either
   app unlocks both. #auth=<user>:<salt>:<token> in the URL fragment is a
   one-time bootstrap for unattended displays (fragments never hit the
   server/access logs); scripts/viz/pair-screens.sh uses it.

   nd:// reference forms (usable in ?src=, ?tracks=, director src/tracks,
   and the `navidrome` assignment field):
     nd://song/<id>            one track
     nd://album/<id>           whole album as playlist
     nd://playlist/<name|id>   playlist by name (case-insensitive) or id
     nd://search/<query>       top search3 song hit
     nd://latest               newest album
     nd://preset/<name>        named preset (PRESETS below)
     nd://cmd/<action>         local command: play|pause|stop|next|prev|toggle
*/
"use strict";

const ND = (() => {
  // ?ndbase= overrides the API root (default same-origin /apps/navidrome on
  // the tony-dell edge; absolute URL also works — navidrome sends ACAO:*).
  const BASE = new URLSearchParams(location.search).get("ndbase")
    || "/apps/navidrome";
  const VER = "1.16.1";
  const CLIENT = "chaba-viz";
  const LS_KEY = "chaba_music_auth";   // shared with /apps/music/
  const PRESETS = {
    samples: { web: [
      "samples/kk-test-lofi-30s.mp3",
      "samples/kk-underworld.mp3",
      "samples/kk-mix1-neonhymn.mp3",
    ]},
    latest:   { nd: "nd://latest" },
    "kk-favorites": { nd: "nd://playlist/KK Favorites" },
    "night-drive":  { nd: "nd://playlist/Night Drive" },
    "golden-hour":  { nd: "nd://playlist/Golden Hour" },
    pressure:       { nd: "nd://playlist/Pressure" },
    "slow-light":   { nd: "nd://playlist/Slow Light" },
    strange:        { nd: "nd://playlist/Strange" },
    "world-echoes": { nd: "nd://playlist/World Echoes" },
  };
  const CMDS = ["play", "pause", "stop", "next", "prev", "toggle"];

  let auth = null; // {u, s, t}

  /* ---------- md5 (Paul Johnston public-domain impl, same as apps/music) -- */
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

  /* ---------- auth ---------- */
  function authLoad() {
    try {
      const raw = localStorage.getItem(LS_KEY);
      if (!raw) return null;
      const j = JSON.parse(raw);
      if (j && j.s && j.t) {
        auth = { u: j.u || "kk", s: j.s, t: j.t };
        return auth;
      }
    } catch (_) {}
    return null;
  }
  function authSave(a) {
    auth = { u: a.u || "kk", s: a.s, t: a.t };
    try { localStorage.setItem(LS_KEY, JSON.stringify({ s: auth.s, t: auth.t })); }
    catch (_) {}
    return auth;
  }
  function authFromPassword(pw, salt, user) {
    return authSave({ u: user || "kk", s: salt, t: md5(pw + salt) });
  }
  // #auth=<user>:<salt>:<token> fragment bootstrap — fragment never
  // reaches the server, so the token stays out of access logs.
  function authFromHash() {
    const m = location.hash.match(/auth=([^:&]+):([^:&]+):([0-9a-f]{32})/);
    if (!m) return false;
    authSave({ u: decodeURIComponent(m[1]), s: m[2], t: m[3] });
    try { history.replaceState(null, "", location.pathname + location.search); }
    catch (_) {}
    return true;
  }
  async function ping() {
    const j = await api("ping.view", {});
    return j && j.status === "ok";
  }
  function hasAuth() { return !!(auth || authLoad()); }

  /* ---------- api ---------- */
  async function api(ep, params) {
    if (!auth) authLoad();
    if (!auth) throw new Error("navidrome locked");
    const q = new URLSearchParams({
      u: auth.u, s: auth.s, t: auth.t, v: VER, c: CLIENT, f: "json", ...params,
    });
    const r = await fetch(`${BASE}/rest/${ep}?${q}`);
    const j = await r.json();
    const rs = j["subsonic-response"];
    if (!rs || rs.status !== "ok")
      throw new Error(rs?.error?.message || "navidrome error");
    return rs;
  }

  function streamUrl(id) {
    if (!auth) authLoad();
    if (!auth) return "";
    return `${BASE}/rest/stream.view?id=${encodeURIComponent(id)}` +
      `&u=${auth.u}&s=${auth.s}&t=${auth.t}&v=${VER}&c=${CLIENT}`;
  }
  function coverUrl(id) {
    if (!id || !auth) return "";
    authLoad();
    if (!auth) return "";
    return `${BASE}/rest/getCoverArt.view?id=${encodeURIComponent(id)}` +
      `&u=${auth.u}&s=${auth.s}&t=${auth.t}&v=${VER}&c=${CLIENT}`;
  }

  /* ---------- nd:// resolution ---------- */
  const isNd = (s) => typeof s === "string" && s.startsWith("nd://");
  const isCmd = (s) => isNd(s) && s.startsWith("nd://cmd/");
  const cmdOf = (s) => isCmd(s) ? s.slice(9) : null;

  function songTrack(s) {
    return {
      url: streamUrl(s.id), kind: "audio",
      title: s.title || s.id, artist: s.artist || "",
      album: s.album || "", cover: coverUrl(s.coverArt),
      duration: +s.duration || 0,
    };
  }

  async function resolve(ref) {
    // returns {tracks:[...], cmds:[...]} — cmds are nd://cmd/* payloads
    ref = String(ref || "").trim();
    if (isCmd(ref)) return { tracks: [], cmds: [cmdOf(ref)] };
    if (!isNd(ref)) {
      return { tracks: [{ url: ref, kind: /\.(mp4|webm|mov|m4v)(\?.*)?$/i.test(ref) ? "video" : "audio",
        title: "", artist: "", album: "", cover: "", duration: 0 }], cmds: [] };
    }
    const body = ref.slice(5);
    const [head, ...rest] = body.split("/");
    const arg = rest.join("/");
    let songs = [];
    if (head === "song") {
      const rs = await api("getSong.view", { id: arg });
      songs = rs.song ? [rs.song] : [];
    } else if (head === "album") {
      const rs = await api("getAlbum.view", { id: arg });
      songs = (rs.album?.song || []).slice(0, 50);
    } else if (head === "playlist") {
      const pls = (await api("getPlaylists.view", {}))
        .playlists?.playlist || [];
      const p = pls.find((x) => x.id === arg ||
        String(x.name).toLowerCase() === arg.toLowerCase());
      if (!p) throw new Error(`playlist not found: ${arg}`);
      songs = ((await api("getPlaylist.view", { id: p.id }))
        .playlist?.entry || [])
        .filter((e) => e.type === "song" || e.id)
        .slice(0, 50);
    } else if (head === "search") {
      const rs = await api("search3.view", { query: arg, songCount: 8 });
      const hits = rs.searchResult3?.song || [];
      songs = hits.length ? [hits[0]] : [];
      if (!songs.length) throw new Error(`no results: ${arg}`);
    } else if (head === "latest") {
      const rs = await api("getAlbumList2.view", { type: "newest", size: 1 });
      const alb = rs.albumList2?.album?.[0];
      if (!alb) throw new Error("library empty");
      songs = ((await api("getAlbum.view", { id: alb.id }))
        .album?.song || []).slice(0, 50);
    } else if (head === "preset") {
      const key = arg.toLowerCase().replace(/[\s_]+/g, "-");
      const p = PRESETS[key] || PRESETS[arg];
      if (!p) throw new Error(`unknown preset: ${arg}`);
      if (p.web) return { tracks: p.web.map((u) => ({
        url: u, kind: /\.(mp4|webm|mov|m4v)(\?.*)?$/i.test(u) ? "video" : "audio",
        title: "", artist: "", album: "", cover: "", duration: 0 })), cmds: [] };
      return resolve(p.nd);
    } else {
      throw new Error(`bad nd ref: ${ref}`);
    }
    return { tracks: songs.map(songTrack), cmds: [] };
  }

  /* search for the picker UI */
  async function search(q, count = 20) {
    const rs = await api("search3.view", { query: q, songCount: count });
    return (rs.searchResult3?.song || []).slice(0, count).map(songTrack);
  }

  function unlockWithPassword(pw, user) {
    const salt = "chabaviz" + Math.random().toString(36).slice(2, 8);
    return authFromPassword(pw, salt, user || "kk");
  }

  authFromHash();
  authLoad();

  return { md5, authSave, authFromPassword, authFromHash, unlockWithPassword,
    hasAuth, ping, api, streamUrl, coverUrl, resolve, search, isNd, isCmd,
    cmdOf, PRESETS, CMDS };
})();
