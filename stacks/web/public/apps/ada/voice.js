/* Ada Hub — native ws voice client (P4, card ada-hub-persona-media-pwa).
   Replaces the persona-PWA iframe on the Voice tab: the hub speaks the same
   protocol as ada-voice pwa/app.js — PCM16 16 kHz mic frames up, PCM16
   24 kHz playback frames down, JSON control events, api_key+device_id
   query auth on the /ws handshake.

   The socket dials the persona backend DIRECTLY (wss://idc03.../apps/ha/
   <lane>/ws) so it works no matter which edge serves the hub — ws has no
   CORS. REST auth preflight uses the same-origin /apps/ha/<lane>/ path
   when the serving edge proxies it (tony-dell + idc02 do); failure there
   is non-fatal, the ws handshake itself enforces auth (HTTP 403). */
"use strict";

const INPUT_RATE = 16000;
const OUTPUT_RATE = 24000;

const $v = (s) => document.querySelector(s);
const vesc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/* persona accessors are provided by app.js (single source of truth) */
const hubPersonas = () => (window.adaHubPersonas ? window.adaHubPersonas() : []);
const hubActive = () => (window.adaHubActive ? window.adaHubActive() : hubPersonas()[0]);

/* ---------- per-device identity + per-persona keys ---------- */
function voiceDeviceId() {
  let id = localStorage.getItem("ada_hub_device_id");
  if (!id) {
    id = (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`).replace(/-/g, "");
    localStorage.setItem("ada_hub_device_id", id);
  }
  return id;
}
function voiceKeys() {
  try { return JSON.parse(localStorage.getItem("ada_hub_voice_keys") || "{}"); }
  catch { return {}; }
}
function voiceKeyFor(pid) { return voiceKeys()[pid] || ""; }
function storeVoiceKey(pid, key) {
  const k = voiceKeys();
  if (key) k[pid] = key; else delete k[pid];
  localStorage.setItem("ada_hub_voice_keys", JSON.stringify(k));
}

/* persona.base = https://idc03.taila0626a.ts.net/apps/ha/ada-tony/
   -> direct wss URL + same-origin path for REST preflight */
function personaApiPath(p) {           // same-origin path, e.g. /apps/ha/ada-tony/
  return new URL(p.base).pathname;
}

/* ws dial candidates, best-first. api_key in the query string lands in
   the backend's uvicorn access log (journalctl on idc03 — SEC-2888), so
   when a session cookie was just minted on THIS origin (POST
   /api/auth/session), the same-origin ws URL goes first with no key at
   all; the direct idc03 lane (api_key) stays as fallback for edges
   without the /apps/ha proxy or an expired session. device_id stays in
   the query — the backend's ws auth reads it from query_params only
   (enforce_device has no header path). */
function personaWsUrls(p, { cookieFirst = false, includeKey = true } = {}) {
  const u = new URL(p.base);
  const scheme = u.protocol === "https:" ? "wss" : "ws";
  const path = u.pathname.replace(/\/$/, "");
  const q = `?device_id=${encodeURIComponent(voiceDeviceId())}`;
  const key = voiceKeyFor(p.id);
  const keyQ = includeKey && key ? `&api_key=${encodeURIComponent(key)}` : "";
  const direct = `${scheme}://${u.host}${path}/ws${q}${keyQ}`;
  if (!cookieFirst) return [direct];
  const edge = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${path}/ws${q}`;
  return [edge, direct];
}

/* ---------- UI helpers ---------- */
function vStatus(t) { const el = $v("#voice-status"); if (el) el.textContent = t; }
function vLog(text, cls = "") {
  const el = $v("#voice-log"); if (!el) return;
  const line = document.createElement("div");
  line.className = `vline ${cls}`;
  line.textContent = text;
  el.append(line);
  el.scrollTop = el.scrollHeight;
}
function setVoiceButtons() {
  const c = $v("#voice-connect");
  if (c) c.textContent = voiceState.socket ? "Disconnect" : (voiceState.connecting ? "…" : "Connect");
  const m = $v("#voice-mic");
  if (m) { m.disabled = !voiceState.socket; m.textContent = voiceState.micMuted ? "Mic: Off" : "Mic: On"; }
  const s = $v("#voice-sound");
  if (s) s.textContent = voiceState.speakerMuted ? "Sound: Off" : "Sound: On";
}

/* machine voice — flat system announcements (bark/notify_voice), same
   contract as the persona PWA: speechSynthesis, cancelled when Ada speaks. */
let speakerMuted = localStorage.getItem("ada_hub_voice_muted") === "1";
function systemHush() { try { speechSynthesis?.cancel(); } catch (_) {} }
function machineVoice(text) {
  if (!text) return;
  vLog(`[machine voice] ${text}`, "sys");
  if (speakerMuted || !("speechSynthesis" in window)) return;
  try {
    const u = new SpeechSynthesisUtterance(text);
    u.rate = 1.15; u.pitch = 0.85; u.volume = 0.9;
    const en = speechSynthesis.getVoices().find((v) => /^en[-_]US/i.test(v.lang)) || null;
    if (en) u.voice = en;
    speechSynthesis.speak(u);
  } catch (_) {}
}

/* ---------- audio: capture (16 kHz PCM16 up) ---------- */
function downsampleToPCM16(input, inputRate, outputRate) {
  const ratio = inputRate / outputRate;
  const length = Math.floor(input.length / ratio);
  const output = new Int16Array(length);
  for (let i = 0; i < length; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.max(start + 1, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = start; j < end && j < input.length; j++) sum += input[j];
    const sample = Math.max(-1, Math.min(1, sum / (end - start)));
    output[i] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
  }
  return output.buffer;
}

const voiceState = {
  socket: null, attempt: null, connecting: false, wantConnected: false,
  gen: 0,                            // bumped by voiceDisconnect — stale
                                     // voiceConnect awaits bail on mismatch
  stream: null, captureContext: null, playbackContext: null,
  captureNode: null, playbackNode: null, playbackGain: null,
  pendingAudio: [],                 // binary frames until playbackNode ready
  localSpeechActive: false, speechAboveFrames: 0, speechBelowFrames: 0,
  microphoneNoiseFloor: 0.004,
  assistantEntry: "", assistantPlaybackActive: false,
  micMuted: false,
  reconnectAttempts: 0, reconnectTimer: null, reconnectStableTimer: null,
  wakeLock: null,
};
const VS = voiceState;
const RECONNECT_DELAYS = [1000, 2000, 5000, 10000];

async function acquireWakeLock() {
  if (VS.wakeLock || !("wakeLock" in navigator)) return;
  try { VS.wakeLock = await navigator.wakeLock.request("screen"); } catch { VS.wakeLock = null; }
}
function releaseWakeLock() {
  const wl = VS.wakeLock; VS.wakeLock = null;
  if (wl) wl.release().catch(() => {});
}
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && VS.socket && !VS.wakeLock) acquireWakeLock();
});

/* ---------- audio: playback (24 kHz PCM16 down) — worklet ported verbatim
   from ada-voice pwa/app.js (proven on iOS/Android PWAs). */
/* Audio init returns LOCAL handles — voiceConnect commits them to VS only
   after the stale-check, so a persona-switch mid-connect can't leave a
   zombie mic/audio pair racing the new session (or vice versa). */
async function createPlayback() {
  const ctx = new AudioContext({ sampleRate: OUTPUT_RATE, latencyHint: "interactive" });
  try {
  const workletSource = `
    class PCMPlayer extends AudioWorkletProcessor {
      constructor() {
        super();
        this.queue = [];
        this.offset = 0.0;
        this.step = 24000 / sampleRate;
        this.inputRate = 24000;
        this.bufferedSamples = 0;
        this.playing = false;
        this.forceStart = false;
        this.startThreshold = 0;
        this.port.onmessage = e => {
          if (e.data.type === 'clear') {
            this.queue = []; this.offset = 0; this.bufferedSamples = 0;
            this.playing = false; this.forceStart = false;
          } else if (e.data.type === 'flush') {
            this.forceStart = true;
          } else {
            const chunk = new Int16Array(e.data);
            this.queue.push(chunk); this.bufferedSamples += chunk.length;
          }
        };
      }
      process(inputs, outputs) {
        const out = outputs[0][0]; out.fill(0); let n = 0;
        if (!this.playing) {
          if (this.bufferedSamples < this.startThreshold && !(this.forceStart && this.bufferedSamples)) return true;
          this.playing = true;
        }
        while (n < out.length && this.queue.length) {
          const chunk = this.queue[0];
          while (n < out.length && this.offset < chunk.length - 1) {
            const i = Math.floor(this.offset);
            const frac = this.offset - i;
            const s0 = chunk[i] / 32768;
            const s1 = chunk[i + 1] / 32768;
            out[n++] = s0 + (s1 - s0) * frac;
            this.bufferedSamples -= this.step;
            this.offset += this.step;
          }
          if (this.offset >= chunk.length - 1) {
            this.queue.shift();
            this.offset = Math.max(0, this.offset - (chunk.length - 1));
          }
        }
        if (!this.queue.length) { this.playing = false; this.forceStart = false; }
        return true;
      }
    }
    registerProcessor('pcm-player', PCMPlayer);`;
  const url = URL.createObjectURL(new Blob([workletSource], { type: "text/javascript" }));
  await ctx.audioWorklet.addModule(url);
  URL.revokeObjectURL(url);
  const node = new AudioWorkletNode(ctx, "pcm-player", { outputChannelCount: [1] });
  const gain = ctx.createGain();
  gain.gain.value = speakerMuted ? 0 : 1;
  node.connect(gain);
  gain.connect(ctx.destination);
  await ctx.resume();
  const resume = () => ctx.resume().catch(() => {});
  document.body.addEventListener("touchstart", resume, { passive: true });
  document.body.addEventListener("click", resume);
  return { ctx, node, gain };
  } catch (e) {
    await ctx.close().catch(() => {});
    throw e;
  }
}

async function startMicrophone(gen) {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: false }
  });
  const track = stream.getAudioTracks()[0];
  track.enabled = !VS.micMuted;
  const captureContext = new AudioContext({ latencyHint: "interactive" });
  try {
  const source = captureContext.createMediaStreamSource(stream);
  const captureNode = captureContext.createScriptProcessor(2048, 1, 1);
  const silent = captureContext.createGain();
  silent.gain.value = 0;
  captureNode.onaudioprocess = (event) => {
    // gen guard: a superseded attempt's mic must never feed the NEW socket
    if (gen !== VS.gen) return;
    if (!VS.socket || VS.socket.readyState !== WebSocket.OPEN) return;
    const samples = event.inputBuffer.getChannelData(0);
    let power = 0;
    for (const sample of samples) power += sample * sample;
    const rms = Math.sqrt(power / samples.length);
    if (!VS.localSpeechActive) VS.microphoneNoiseFloor = VS.microphoneNoiseFloor * .98 + rms * .02;
    const startThreshold = Math.max(.012, VS.microphoneNoiseFloor * 2.8);
    const stopThreshold = Math.max(.008, VS.microphoneNoiseFloor * 1.7);
    if (!VS.localSpeechActive) {
      VS.speechAboveFrames = rms > startThreshold ? VS.speechAboveFrames + 1 : 0;
      if (VS.speechAboveFrames >= 3) {
        VS.localSpeechActive = true;
        VS.speechBelowFrames = 0;
        try { VS.socket.send(JSON.stringify({ type: "local_speech_started", rms, threshold: startThreshold })); } catch (_) {}
      }
    } else {
      VS.speechBelowFrames = rms < stopThreshold ? VS.speechBelowFrames + 1 : 0;
      if (VS.speechBelowFrames >= 12) {
        VS.localSpeechActive = false;
        VS.speechAboveFrames = 0;
        try { VS.socket.send(JSON.stringify({ type: "local_speech_stopped", rms, threshold: stopThreshold })); } catch (_) {}
      }
    }
    const pcm = downsampleToPCM16(samples, captureContext.sampleRate, INPUT_RATE);
    VS.socket.send(pcm);
  };
  source.connect(captureNode);
  captureNode.connect(silent);
  silent.connect(captureContext.destination);
    await captureContext.resume();
    return { stream, captureContext, captureNode };
  } catch (e) {
    stream.getTracks().forEach((t) => t.stop());
    await captureContext.close().catch(() => {});
    throw e;
  }
}

/* ---------- control events ---------- */
function handleControl(event) {
  switch (event.type) {
    case "ready":
      vStatus(`Connected — ${hubActive().name} listening`);
      acquireWakeLock();
      break;
    case "speech_started": vStatus("Speech detected"); break;
    case "speech_stopped": vStatus(`Connected — ${hubActive().name} listening`); break;
    case "bark":
    case "notify_voice":
      machineVoice(event.text || "");
      break;
    case "clear_audio":
      VS.assistantPlaybackActive = false;
      VS.playbackNode?.port.postMessage({ type: "clear" });
      VS.pendingAudio = [];
      VS.assistantEntry = "";
      break;
    case "channel_activity":
      vLog(`[${event.via || "?"}] ${event.role === "assistant" ? "Ada" : "You"}: ${event.text}`, "sys");
      break;
    case "user_transcript":
      vLog(`You: ${event.text}`);
      break;
    case "assistant_transcript_delta":
      VS.assistantEntry += event.text || "";
      break;
    case "response_started":
      systemHush();
      VS.assistantPlaybackActive = true;
      if (VS.assistantEntry) vLog(`Ada: ${VS.assistantEntry}`);
      VS.assistantEntry = "";
      if (VS.playbackContext?.state === "suspended") VS.playbackContext.resume().catch(() => {});
      break;
    case "response_completed":
      VS.assistantPlaybackActive = false;
      if (VS.assistantEntry) {
        vLog(`Ada: ${VS.assistantEntry}`);
        VS.assistantEntry = "";
      }
      VS.playbackNode?.port.postMessage({ type: "flush" });
      break;
    case "response_interrupted":
      VS.assistantPlaybackActive = false;
      VS.assistantEntry = "";
      break;
    case "speaker":
    case "speaker_likely":
      vLog(`🗣 speaker: ${event.display_name || event.name}${event.media ? " (media)" : ""}`, "sys");
      break;
    case "speaker_unrecognized":
      vLog("🗣 unrecognized voice", "sys");
      break;
    case "live_reconnecting": vStatus("Reconnecting…"); break;
    case "live_budget_hold":
      vStatus("Voice suspended — monthly budget");
      vLog(`Voice suspended: ${event.message || "monthly budget hold"}`, "sys");
      break;
    case "error":
      vLog(`Error: ${event.message || event.stage || "unknown"}`, "sys");
      break;
  }
}

/* ---------- connect / disconnect ---------- */
function scheduleReconnect() {
  if (VS.reconnectTimer || !VS.wantConnected) return;
  const delay = RECONNECT_DELAYS[Math.min(VS.reconnectAttempts, RECONNECT_DELAYS.length - 1)];
  VS.reconnectAttempts++;
  vStatus(`Connection lost — retrying in ${delay / 1000}s`);
  VS.reconnectTimer = setTimeout(() => { VS.reconnectTimer = null; voiceConnect(); }, delay);
}

/* Same-origin REST preflight — tells us whether the backend wants a key
   before we burn a mic prompt + ws attempt. Non-fatal: edges without the
   persona route just skip it and let the ws handshake decide. */
async function authPreflight(p) {
  try {
    const ctrl = new AbortController();
    const to = setTimeout(() => ctrl.abort(), 5000);
    const r = await fetch(personaApiPath(p) + "api/auth/status",
      { headers: { "X-Device-Id": voiceDeviceId() }, signal: ctrl.signal });
    clearTimeout(to);
    if (!r.ok) return null;
    return await r.json();
  } catch { return null; }
}

async function voiceConnect() {
  if (VS.connecting || VS.socket) return;
  const p = hubActive();
  if (!p) return;
  const gen = VS.gen;                // persona switch mid-connect must not
  VS.connecting = true;              // leave a socket dialing the OLD lane
  VS.wantConnected = true;
  setVoiceButtons();
  vStatus(`Connecting to ${p.name}…`);
  const stale = () => gen !== VS.gen;
  try {
    const st = await authPreflight(p);
    if (stale()) return;
    let sessionOk = false;
    if (st && st.auth_configured) {
      // session cookie isn't needed (ws takes api_key directly), but a
      // POST /api/auth/session validates the key AND returns the real
      // rejection reason (bad key vs bound-to-another-device). On success
      // it also mints the ada_session cookie this origin's ws will use
      // instead of putting api_key in the URL (SEC-2888).
      const key = voiceKeyFor(p.id);
      if (!key) { showVoiceUnlock(p, null); return; }
      try {
        const ctrl = new AbortController();
        const to = setTimeout(() => ctrl.abort(), 6000);
        const r = await fetch(personaApiPath(p) + "api/auth/session", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Device-Id": voiceDeviceId() },
          body: JSON.stringify({ api_key: key, path: personaApiPath(p).replace(/\/$/, ""), device_id: voiceDeviceId() }),
          signal: ctrl.signal,
        });
        clearTimeout(to);
        if (r.status === 401 || r.status === 403) {
          const detail = (await r.json().catch(() => ({}))).detail || `HTTP ${r.status}`;
          storeVoiceKey(p.id, "");
          showVoiceUnlock(p, detail);
          return;
        }
        // Other failures (404 on edges without the /apps/ha proxy, 502,
        // 5xx) mean the session endpoint is unreachable via THIS origin —
        // not a bad key. Fall through: the ws dial below tries the
        // same-origin cookie lane then the direct lane with api_key.
        sessionOk = r.ok;
      } catch {
        // session endpoint unreachable — fall through; ws enforces auth
      }
    }
    if (stale()) return;
    // side-capture so a one-sided failure can still clean the winner
    let pb = null, mc = null;
    const pbP = createPlayback().then((r) => (pb = r));
    const mcP = startMicrophone(gen).then((r) => (mc = r));
    let pair;
    try {
      pair = await Promise.all([pbP, mcP]);
    } catch (e) {
      if (pb) await pb.ctx.close().catch(() => {});
      if (mc) {
        mc.stream.getTracks().forEach((t) => t.stop());
        await mc.captureContext.close().catch(() => {});
      }
      throw e;
    }
    [pb, mc] = pair;
    if (stale()) {
      // superseded mid-init — close OUR handles only (VS still holds the
      // previous session's, already torn down by voiceDisconnect)
      mc.stream.getTracks().forEach((t) => t.stop());
      await Promise.all([pb.ctx.close().catch(() => {}), mc.captureContext.close().catch(() => {})]);
      return;
    }
    Object.assign(VS, {
      playbackContext: pb.ctx, playbackNode: pb.node, playbackGain: pb.gain,
      stream: mc.stream, captureContext: mc.captureContext, captureNode: mc.captureNode,
    });
    for (const buf of VS.pendingAudio.splice(0)) pb.node.port.postMessage(buf, [buf]);
    // Cookie-first when the session POST just succeeded (sessionOk): the
    // same-origin ws carries the ada_session cookie and NO api_key —
    // keeping member keys out of the uvicorn access log (SEC-2888). The
    // direct lane (api_key in query) remains as fallback for edges
    // without the /apps/ha proxy or an expired session. When auth is
    // known-off the stored key is dropped from the URL entirely — the
    // backend ignores it anyway.
    const wsUrls = personaWsUrls(p, {
      cookieFirst: sessionOk,
      includeKey: !(st && st.auth_configured === false),
    });
    let wsIdx = 0;
    const dialWs = () => {
      const sock = new WebSocket(wsUrls[wsIdx]);
      VS.attempt = sock;               // handshake in flight — not yet VS.socket
      sock.binaryType = "arraybuffer";
      let opened = false;
      sock.onopen = () => {
        opened = true;
        VS.socket = sock;
        VS.attempt = null;
        VS.connecting = false;
        setVoiceButtons();
        VS.reconnectStableTimer = setTimeout(() => { VS.reconnectAttempts = 0; }, 15000);
        vStatus(`Channel open — ${p.name} connecting…`);
      };
      sock.onmessage = (message) => {
        if (typeof message.data === "string") handleControl(JSON.parse(message.data));
        else if (VS.playbackNode) VS.playbackNode.port.postMessage(message.data, [message.data]);
        else VS.pendingAudio.push(message.data);
      };
      sock.onerror = () => {};
      sock.onclose = async (event) => {
        systemHush();
        // current = the socket backing the live session OR the in-flight
        // handshake. A stale socket (persona handoff) is neither — its
        // close must not tear down the NEW connection's audio contexts.
        const current = (VS.socket === sock) || (VS.attempt === sock);
        if (VS.attempt === sock) VS.attempt = null;
        // Pre-open fallback to the next candidate (e.g. same-origin
        // cookie lane -> direct api_key lane): audio stays up, only the
        // socket changes. Gen-guarded so a persona switch mid-fallback
        // can't dial the OLD lane.
        if (!opened && current && gen === VS.gen && wsIdx + 1 < wsUrls.length) {
          wsIdx++;
          vLog("Voice lane retrying via alternate route…", "sys");
          dialWs();
          return;
        }
        if (current) {
          VS.socket = null;
          VS.connecting = false;
          setVoiceButtons();
          if (VS.reconnectStableTimer) { clearTimeout(VS.reconnectStableTimer); VS.reconnectStableTimer = null; }
          await teardownAudio();
        }
        if (!VS.wantConnected) { vStatus("Disconnected"); return; }
        if (event.code === 4401 || event.code === 4403) {
          const p = hubActive();
          storeVoiceKey(p.id, "");
          showVoiceUnlock(p, "key rejected — it may be bound to another device (re-pair in the persona PWA)");
          return;
        }
        if (!opened) {
          // handshake rejected (auth 403 / edge missing route / backend down).
          // Re-check auth state to pick the right surface.
          const st2 = await authPreflight(hubActive());
          if (st2 === null || (st2 && st2.auth_configured && !voiceKeyFor(hubActive().id))) {
            showVoiceUnlock(hubActive(), st2 ? null : "backend unreachable — check the persona health dot");
          } else if (st2 && st2.auth_configured) {
            // had a key but handshake still failed — likely bound to another device
            showVoiceUnlock(hubActive(), "key rejected — it may be bound to another device (re-pair in the persona PWA)");
          } else {
            vStatus("Connection failed — backend unreachable");
            scheduleReconnect();
          }
          return;
        }
        vLog(`Disconnected — code ${event.code}${event.reason ? ` (${event.reason})` : ""}`, "sys");
        scheduleReconnect();
      };
    };
    dialWs();
  } catch (error) {
    VS.connecting = false;
    VS.wantConnected = false;
    setVoiceButtons();
    await teardownAudio();
    vStatus(error?.message === "Permission denied" ? "Microphone blocked — allow mic access" : `Voice error: ${error?.message || error}`);
    vLog(`Voice error: ${error?.message || error}`, "sys");
  }
}

async function teardownAudio() {
  if (VS.captureNode) VS.captureNode.disconnect();
  if (VS.stream) VS.stream.getTracks().forEach((t) => t.stop());
  if (VS.captureContext) await VS.captureContext.close().catch(() => {});
  if (VS.playbackContext) await VS.playbackContext.close().catch(() => {});
  VS.stream = VS.captureContext = VS.playbackContext = VS.captureNode = VS.playbackNode = VS.playbackGain = null;
  VS.pendingAudio = [];
  VS.localSpeechActive = false;
  VS.speechAboveFrames = VS.speechBelowFrames = 0;
  VS.microphoneNoiseFloor = 0.004;
  VS.assistantEntry = "";
  releaseWakeLock();
}

async function voiceDisconnect(user = true) {
  VS.gen++;                          // invalidate any in-flight voiceConnect
  if (user) VS.wantConnected = false;
  if (VS.reconnectTimer) { clearTimeout(VS.reconnectTimer); VS.reconnectTimer = null; }
  if (VS.reconnectStableTimer) { clearTimeout(VS.reconnectStableTimer); VS.reconnectStableTimer = null; }
  const sock = VS.socket || VS.attempt;
  VS.socket = null;
  VS.attempt = null;
  if (sock && sock.readyState < WebSocket.CLOSING) sock.close(1000, "user disconnect");
  VS.connecting = false;
  setVoiceButtons();
  await teardownAudio();
  vStatus("Disconnected");
  systemHush();
}

/* persona switch while live = cross-persona handoff: drop the socket and
   reconnect to the newly active persona (each backend owns its own
   session/memory — the hub routes, never merges). */
async function voicePersonaChanged() {
  const wasLive = !!(VS.socket || VS.connecting || VS.wantConnected || VS.attempt);
  hideVoiceUnlock();              // unlock card is per-persona
  await voiceDisconnect(false);
  if (wasLive) {
    vLog(`— handoff → ${hubActive().name} —`, "sys");
    VS.wantConnected = true;
    voiceConnect();
  }
  renderVoiceChips();
}

/* ---------- unlock card ---------- */
function showVoiceUnlock(p, err) {
  VS.wantConnected = false;
  VS.connecting = false;
  VS.unlockPersona = p.id;         // key submits bind to THIS persona
  setVoiceButtons();
  vStatus(`Voice locked — ${p.name}`);
  const card = $v("#voice-unlock");
  if (!card) return;
  $v("#voice-unlock-name").textContent = p.name;
  $v("#voice-key").value = "";
  $v("#voice-key-err").textContent = err || "";
  const link = $v("#voice-open-pwa");
  if (link) link.href = p.base;
  card.hidden = false;
  $v("#voice-key").focus();
}
function hideVoiceUnlock() { const c = $v("#voice-unlock"); if (c) c.hidden = true; }

async function submitVoiceKey() {
  const p = hubPersonas().find((x) => x.id === VS.unlockPersona) || hubActive();
  const key = ($v("#voice-key")?.value || "").trim();
  if (!key) return;
  storeVoiceKey(p.id, key);
  hideVoiceUnlock();
  vStatus(`Key saved — connecting to ${p.name}…`);
  VS.wantConnected = true;
  voiceConnect();
}

/* ---------- persona chips ---------- */
function renderVoiceChips() {
  const wrap = $v("#voice-personas");
  const vl = $v("#voice-pwa-link");
  const act = hubActive();
  if (vl && act) vl.href = act.base;
  if (!wrap) return;
  const active = act?.id;
  wrap.innerHTML = hubPersonas().map((p) => {
    const h = (window.adaHubHealth ? window.adaHubHealth()[p.id] : null) || "checking";
    return `<button class="vp ${p.id === active ? "on" : ""}" data-p="${p.id}">${p.icon} ${p.name}` +
      `<span class="status-dot ${h === "up" ? "up" : h === "down" ? "down" : "checking"}"></span></button>`;
  }).join("");
  wrap.querySelectorAll(".vp").forEach((b) => {
    b.onclick = async () => {
      if (b.dataset.p === active) return;
      if (window.adaHubSelect) await window.adaHubSelect(b.dataset.p);
      else { localStorage.setItem("ada_hub_persona", b.dataset.p); voicePersonaChanged(); }
    };
  });
}

/* ---------- boot / wiring ---------- */
function voiceBoot() {
  renderVoiceChips();
  $v("#voice-connect")?.addEventListener("click", () => {
    if (VS.socket || VS.connecting) voiceDisconnect(true); else voiceConnect();
  });
  $v("#voice-mic")?.addEventListener("click", () => {
    VS.micMuted = !VS.micMuted;
    const track = VS.stream?.getAudioTracks()[0];
    if (track) track.enabled = !VS.micMuted;
    setVoiceButtons();
    vStatus(VS.micMuted ? "Mic muted" : "Mic on");
  });
  $v("#voice-sound")?.addEventListener("click", () => {
    speakerMuted = !speakerMuted;
    localStorage.setItem("ada_hub_voice_muted", speakerMuted ? "1" : "0");
    setVoiceButtons();
    if (VS.playbackGain) VS.playbackGain.gain.value = speakerMuted ? 0 : 1;
    if (speakerMuted) systemHush();
  });
  $v("#voice-key-save")?.addEventListener("click", submitVoiceKey);
  $v("#voice-key")?.addEventListener("keydown", (e) => { if (e.key === "Enter") submitVoiceKey(); });
  $v("#voice-send")?.addEventListener("click", sendVoiceText);
  $v("#voice-text")?.addEventListener("keydown", (e) => { if (e.key === "Enter") sendVoiceText(); });
  setVoiceButtons();
  vStatus("Tap Connect — pick a persona above");
}

function sendVoiceText() {
  const input = $v("#voice-text");
  const text = (input?.value || "").trim();
  if (!text || !VS.socket || VS.socket.readyState !== WebSocket.OPEN) return;
  input.value = "";
  vLog(`You: ${text}`);
  try { VS.socket.send(JSON.stringify({ type: "text", text })); }
  catch { vLog("send failed", "sys"); }
}

voiceBoot();
window.AdaVoice = { voiceBoot, renderVoiceChips, voicePersonaChanged, voiceDisconnect, voiceConnect, state: VS };
