package dev.chaba.phone

import android.content.Context
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.util.Log
import dev.chaba.phone.agent.WakeWord
import dev.chaba.phone.agent.WakeWordDetector
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString
import org.json.JSONObject
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger

/**
 * VoiceSession — the ada-ha-tony /ws voice loop, verified by the Phase-0
 * Termux spike (scripts/host/chaba-phone/ada-ws-spike-notes.md in chaba).
 *
 * Wire format:
 *   client -> server: binary Int16 PCM mono @16 kHz + optional JSON text
 *   server -> client: binary Int16 PCM mono @24 kHz + JSON event frames
 *
 * Rules learned the hard way:
 *  - keep streaming continuously (silence too) — server VAD needs it
 *  - reconnect with backoff — sockets drop under memory pressure
 *  - stop playback on speech_started/response_interrupted (barge-in)
 */
class VoiceSession(private val context: Context) {

    companion object {
        private const val TAG = "VoiceSession"
        private const val SAMPLE_IN = 16000
        private const val SAMPLE_OUT = 24000
        private const val CHUNK_BYTES = SAMPLE_IN * 2 * 100 / 1000 // 100ms s16le
        private const val GAIN = 2.5f
        private const val READY_TIMEOUT_MS = 15_000L
        private const val MAX_WAKE_INIT_FAILS = 3
    }

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val client = OkHttpClient.Builder()
        .pingInterval(20, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .build()

    private val audioManager =
        context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private var ws: WebSocket? = null
    private var recorder: AudioRecord? = null
    private var player: AudioTrack? = null
    private val streaming = AtomicBoolean(false)
    private val connected = AtomicBoolean(false)
    private val readyReceived = AtomicBoolean(false)
    private val connGen = AtomicInteger(0)

    /** Active Ada lane — set before start() or via setPersona() to switch. */
    @Volatile var persona: Persona = ChabaService.persona
    private val assistantSpeaking = AtomicBoolean(false)

    val isConnected: Boolean get() = connected.get()
    val isReady: Boolean get() = readyReceived.get()
    val isAssistantSpeaking: Boolean get() = assistantSpeaking.get()

    // Identity-gate clip capture (spec item 3): captureClip() arms this;
    // the capture loop diverts the next N seconds of mic PCM into it.
    private class ClipRequest(val targetBytes: Int) {
        val chunks = java.util.Collections.synchronizedList(mutableListOf<ByteArray>())
        var bytes = 0
        val done = CompletableDeferred<ByteArray>()
        @Synchronized fun add(chunk: ByteArray) {
            chunks += chunk
            bytes += chunk.size
            if (bytes >= targetBytes) {
                val out = ByteArray(bytes)
                var off = 0
                for (c in chunks) { c.copyInto(out, off); off += c.size }
                done.complete(out)
            }
        }
    }
    @Volatile private var activeClip: ClipRequest? = null

    // owner_assertion result waiter (spec item 3)
    @Volatile private var assertionDeferred: CompletableDeferred<Boolean>? = null

    // earpiece vs loudspeaker — bumped to make playbackLoop rebuild the track
    @Volatile private var earpiece = ChabaService.earpiecePref
    private val playerEpoch = AtomicInteger(0)

    // Wake-word detector (spec item 6 phase 2): live only while
    // inputMode == "wake" and a PORCUPINE_KEY was baked in.
    private var wakeDetector: WakeWordDetector? = null
    private var wakeInitFails = 0

    // ---- lifecycle -----------------------------------------------------

    fun start() {
        connect()
        scope.launch { captureLoop() }
        scope.launch { playbackLoop() }
    }

    fun stop() {
        streaming.set(false)
        scope.cancel()
        runCatching { ws?.close(1000, "service stop") }
        runCatching { recorder?.stop(); recorder?.release() }
        runCatching { player?.stop(); player?.release() }
        runCatching { wakeDetector?.close() }
        wakeDetector = null
        audioManager.mode = AudioManager.MODE_NORMAL
    }

    /** Route playback to earpiece (communication mode) or loudspeaker. */
    fun setEarpiece(on: Boolean) {
        earpiece = on
        ChabaService.earpiecePref = on
        audioManager.mode = if (on) AudioManager.MODE_IN_COMMUNICATION
        else AudioManager.MODE_NORMAL
        if (on) audioManager.isSpeakerphoneOn = false
        playerEpoch.incrementAndGet()
        Log.i(TAG, "earpiece=$on")
    }

    // ---- websocket -----------------------------------------------------

    private fun wsUrl(): String {
        // key + device id come from BuildConfig/secure store — never hardcode
        val device = BuildConfig.DEVICE_ID
        return "${persona.wsUrl}?device_id=$device&api_key=${persona.apiKey}"
    }

    /** Switch Ada lane: bumps the generation so the old socket's listeners
     *  go stale (no reconnect storm), then reconnects on the new persona. */
    fun switchPersona(p: Persona) {
        if (persona == p) return
        persona = p
        connGen.incrementAndGet()
        Log.i(TAG, "persona -> ${p.id} (${p.label})")
        runCatching { ws?.close(1000, "persona switch") }
        ws = null
        connected.set(false)
        readyReceived.set(false)
        if (streaming.get()) connect()
    }

    private fun connect() {
        val gen = connGen.incrementAndGet()
        val req = Request.Builder().url(wsUrl()).build()
        ws = client.newWebSocket(req, object : WebSocketListener() {
            private fun stale() = gen != connGen.get()

            override fun onOpen(webSocket: WebSocket, response: Response) {
                if (stale()) { webSocket.close(1000, "stale"); return }
                Log.i(TAG, "ws open")
                connected.set(true)
                readyReceived.set(false)
                // ready should arrive ~6-7s after accept (Gemini session spin-up);
                // if it doesn't, the session is wedged — force a reconnect.
                scope.launch {
                    delay(READY_TIMEOUT_MS)
                    if (connected.get() && !readyReceived.get()) {
                        Log.w(TAG, "ready timeout — closing ws")
                        ws?.close(1000, "ready timeout")
                    }
                }
            }

            override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
                // PCM16 @24kHz audio — queue for playback
                audioQueue.offer(bytes.toByteArray())
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                handleEvent(text)
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                if (stale()) return
                Log.i(TAG, "ws closing code=$code reason=$reason")
                connected.set(false)
                ws?.close(code, reason)
                scheduleReconnect()
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                if (stale()) return
                Log.w(TAG, "ws failure: ${t.message} — reconnecting")
                connected.set(false)
                scheduleReconnect()
            }
        })
    }

    private var reconnectAttempt = 0
    private fun scheduleReconnect() {
        if (!ChabaService.running) return
        val delayMs = minOf(30_000L, 1000L shl minOf(reconnectAttempt, 5))
        reconnectAttempt++
        scope.launch {
            delay(delayMs)
            if (ChabaService.running) connect()
        }
    }

    private fun sendAudio(pcm: ByteArray) {
        if (connected.get()) ws?.send(pcm.toByteString())
    }

    /**
     * Collect the NEXT `seconds` of mic audio as PCM16 16kHz — used by the
     * identity gate's ~3 s voice clip. Returns null when Ada is speaking
     * (spec: never identify during TTS playback) or on timeout.
     */
    suspend fun captureClip(seconds: Int = 3): ByteArray? {
        if (assistantSpeaking.get()) return null
        val target = SAMPLE_IN * 2 * seconds
        val req = ClipRequest(target)
        activeClip = req
        return try {
            withTimeoutOrNull((seconds + 3) * 1000L) { req.done.await() }
        } finally {
            activeClip = null
        }
    }

    /**
     * Device-biometric step-up (spec item 3): send the WS control frame
     * the backend honors after on-device BiometricPrompt BIOMETRIC_STRONG.
     * Resolves true on `owner_asserted`, false on failure/timeout.
     */
    suspend fun sendOwnerAssertion(ok: Boolean): Boolean {
        val d = CompletableDeferred<Boolean>()
        assertionDeferred = d
        sendJson("owner_assertion", "ok" to ok)
        return withTimeoutOrNull(10_000) { d.await() } ?: false
    }

    private fun sendJson(type: String, vararg kv: Pair<String, Any?>) {
        if (!connected.get()) return
        val o = JSONObject().put("type", type)
        kv.forEach { (k, v) -> o.put(k, v) }
        ws?.send(o.toString())
    }

    private fun handleEvent(text: String) {
        val o = runCatching { JSONObject(text) }.getOrNull() ?: return
        when (o.optString("type")) {
            "ready" -> {
                Log.i(TAG, "ready — session ${o.optString("session")}")
                readyReceived.set(true)
                reconnectAttempt = 0
            }
            "speech_started", "clear_audio", "response_interrupted" -> {
                assistantSpeaking.set(false)
                audioQueue.clear()           // drop queued audio — barge-in
                ChabaService.noteUserActivity() // wake mode: keep window rolling
            }
            "response_started" -> assistantSpeaking.set(true)
            "response_completed", "speech_stopped" -> assistantSpeaking.set(false)
            "owner_asserted" -> {
                Log.i(TAG, "owner asserted via=${o.optString("via")} " +
                    "speaker=${o.optString("speaker")}")
                assertionDeferred?.complete(true)
                assertionDeferred = null
            }
            "owner_assertion_failed" -> {
                Log.w(TAG, "owner assertion failed: ${o.optString("reason")}")
                assertionDeferred?.complete(false)
                assertionDeferred = null
            }
            else -> Log.d(TAG, "event ${o.optString("type")}")
        }
    }

    // ---- capture (mic -> 16kHz PCM16) ----------------------------------

    private val audioQueue = java.util.concurrent.LinkedBlockingQueue<ByteArray>(64)

    // Software gain — server PCM is quiet; ~+8dB with soft clipping.
    private val gainBuffer = ThreadLocal<ShortArray?>()

    private fun applyGain(pcm: ByteArray): ByteArray {
        var out = gainBuffer.get()
        if (out == null || out.size < pcm.size / 2) {
            out = ShortArray(pcm.size / 2)
            gainBuffer.set(out)
        }
        var i = 0
        while (i + 1 < pcm.size) {
            var s = (pcm[i].toInt() and 0xFF) or (pcm[i + 1].toInt() shl 8)
            if (s >= 32768) s -= 65536
            val v = (s * GAIN).toInt()
            out[i / 2] = v.coerceIn(Short.MIN_VALUE.toInt(), Short.MAX_VALUE.toInt()).toShort()
            i += 2
        }
        val bytes = ByteArray(pcm.size)
        val n = pcm.size / 2
        for (j in 0 until n) {
            bytes[j * 2] = (out[j].toInt() and 0xFF).toByte()
            bytes[j * 2 + 1] = (out[j].toInt() shr 8 and 0xFF).toByte()
        }
        return bytes
    }

    private suspend fun captureLoop() {
        val minBuf = AudioRecord.getMinBufferSize(
            SAMPLE_IN, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT
        ).coerceAtLeast(CHUNK_BYTES * 4)
        recorder = AudioRecord(
            // VOICE_COMMUNICATION: call-grade AEC/NS — required for
            // speakerphone playback or Ada's own TTS bleeds into the mic
            // and she converses with herself (2026-12-22 incident).
            MediaRecorder.AudioSource.VOICE_COMMUNICATION,
            SAMPLE_IN, AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT, minBuf
        ).also { it.startRecording() }
        streaming.set(true)
        val buf = ByteArray(CHUNK_BYTES)
        // Mic gating (spec item 6): "open" mode streams real audio always
        // (server VAD); gated modes ("ptt"/"wake") stream digital silence
        // until the hold button, a wake-word window, or a clip capture
        // opens the gate — the server VAD keeps its continuous stream.
        val silence = ByteArray(CHUNK_BYTES)
        while (scope.coroutineContext.isActive && streaming.get()) {
            syncWakeDetector()
            val n = recorder?.read(buf, 0, buf.size) ?: -1
            if (n > 0) {
                val data = buf.copyOf(n)
                activeClip?.add(data)
                // Feed the wake detector REAL mic audio — never while
                // Ada speaks, or her TTS could self-trigger the wake word.
                wakeDetector?.let { if (!assistantSpeaking.get()) it.feed(data) }
                val micOpen = !ChabaService.micGated || ChabaService.pttHeld ||
                    activeClip != null ||
                    ChabaService.wakeGateOpen(assistantSpeaking.get())
                sendAudio(if (micOpen) data else silence.copyOf(n))
            } else {
                delay(20) // read error/dead recorder — don't busy-spin the CPU
            }
        }
    }

    /** Lazily create/teardown the Porcupine detector as inputMode changes. */
    private fun syncWakeDetector() {
        val want = ChabaService.inputMode == "wake" && WakeWord.configured
        if (want == (wakeDetector != null)) return
        if (!want) {
            wakeDetector?.close()
            wakeDetector = null
            wakeInitFails = 0
            return
        }
        if (wakeInitFails >= MAX_WAKE_INIT_FAILS) return
        wakeDetector = runCatching {
            WakeWordDetector(context) { ChabaService.onWakeDetected() }
        }.onFailure {
            wakeInitFails++
            Log.w(TAG, "wake detector init failed (${it.message}) " +
                "attempt $wakeInitFails")
        }.getOrNull()
    }

    // ---- playback (24kHz PCM16 -> speaker) ------------------------------

    private fun playbackLoop() {
        var builtEpoch = -1
        var minBuf = 0
        while (scope.coroutineContext.isActive) {
            if (playerEpoch.get() != builtEpoch) {
                runCatching { player?.stop(); player?.release() }
                minBuf = AudioTrack.getMinBufferSize(
                    SAMPLE_OUT, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT
                ).coerceAtLeast(CHUNK_BYTES * 4)
                player = AudioTrack.Builder()
                    .setAudioAttributes(
                        android.media.AudioAttributes.Builder()
                            .setUsage(
                                if (earpiece) android.media.AudioAttributes.USAGE_VOICE_COMMUNICATION
                                else android.media.AudioAttributes.USAGE_MEDIA
                            )
                            .setContentType(android.media.AudioAttributes.CONTENT_TYPE_SPEECH)
                            .build()
                    )
                    .setAudioFormat(
                        AudioFormat.Builder()
                            .setSampleRate(SAMPLE_OUT)
                            .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                            .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                            .build()
                    )
                    .setBufferSizeInBytes(minBuf)
                    .setTransferMode(AudioTrack.MODE_STREAM)
                    .build().also { it.play() }
                builtEpoch = playerEpoch.get()
                Log.i(TAG, "player rebuilt epoch=$builtEpoch earpiece=$earpiece")
            }
            val chunk = audioQueue.poll(100, java.util.concurrent.TimeUnit.MILLISECONDS)
                ?: continue
            player?.write(applyGain(chunk), 0, chunk.size)
        }
    }
}
