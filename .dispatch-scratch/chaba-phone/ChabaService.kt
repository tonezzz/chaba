package dev.chaba.phone

import android.app.Service
import android.content.Intent
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.SystemClock
import android.util.Log
import androidx.core.content.ContextCompat
import dev.chaba.phone.agent.HeartbeatAgent
import dev.chaba.phone.agent.InboxAgent
import dev.chaba.phone.agent.LocationTracker
import dev.chaba.phone.agent.PhoneCmdAgent

/**
 * ChabaService — the foreground service that survives doze where Termux dies.
 * Phase-1 pilot: holds the mic foreground type, owns the WS voice loop
 * (implemented in VoiceSession), posts a persistent notification.
 */
class ChabaService : Service() {

    companion object {
        const val TAG = "ChabaService"
        @Volatile var running = false
            private set
        @Volatile var earpiecePref = false

        /** Live voice session — same-process handle for the identity gate. */
        @Volatile var voiceSession: VoiceSession? = null
            private set

        /** Active Ada lane — UI persists the pref; VoiceSession reads it
         *  at connect time. Switching reconnects the live session. */
        @Volatile var persona = Persona.CHABA
            private set

        fun setPersona(p: Persona) {
            persona = p
            voiceSession?.switchPersona(p)
        }

        /** Restore the persisted lane at service start. */
        fun loadPersona(prefs: SharedPreferences) {
            persona = Persona.byId(prefs.getString("persona", null))
        }

        /** Wall-clock ms when the service last entered onStartCommand —
         *  heartbeat uptime reporting (OPS-3032). */
        @Volatile var serviceStartElapsedMs: Long? = null
            private set

        /** Mic input mode (spec item 6): "open" streams real audio always
         *  (server VAD answers any speech), "ptt" streams silence until
         *  the hold button is pressed, "wake" streams silence until the
         *  Porcupine wake word opens a timed window. */
        @Volatile var inputMode = "open"
        val micGated: Boolean get() = inputMode != "open"

        /** Push-to-talk hold override — opens the gate in any gated mode. */
        @Volatile var pttHeld = false

        val INPUT_MODES = setOf("open", "ptt", "wake")

        // Wake-word open window (elapsedRealtime deadlines). A detection
        // arms WAKE_BASE_MS; server-side speech activity (speech_started
        // events, TTS for barge-in) extends it, capped at WAKE_MAX_MS from
        // the wake that opened the session.
        @Volatile private var wakeOpenUntil = 0L
        @Volatile private var wakeSessionStart = 0L
        private const val WAKE_BASE_MS = 15_000L
        private const val WAKE_MAX_MS = 60_000L
        private const val WAKE_ACTIVITY_MS = 8_000L
        private const val WAKE_TAIL_MS = 3_000L

        /** Read the persisted mode, migrating the v0.4.0 ptt_mode bool. */
        fun loadInputMode(prefs: SharedPreferences): String {
            prefs.getString("input_mode", null)
                ?.takeIf { it in INPUT_MODES }
                ?.let { return it }
            return if (prefs.getBoolean("ptt_mode", false)) "ptt" else "open"
        }

        /** Porcupine fired — open the mic window. */
        fun onWakeDetected() {
            val now = SystemClock.elapsedRealtime()
            wakeSessionStart = now
            wakeOpenUntil = now + WAKE_BASE_MS
            Log.i(TAG, "wake word — mic open for ${WAKE_BASE_MS}ms")
        }

        /** Server heard user speech (speech_started) — keep the window
         *  rolling so a wake-word turn survives barge-in/follow-ups. */
        fun noteUserActivity() {
            if (inputMode != "wake") return
            val now = SystemClock.elapsedRealtime()
            if (now - wakeSessionStart < WAKE_MAX_MS) {
                wakeOpenUntil = maxOf(wakeOpenUntil, now + WAKE_ACTIVITY_MS)
            }
        }

        /** True while the post-wake mic window is open. While Ada speaks
         *  the window extends (barge-in) up to the session cap. */
        fun wakeGateOpen(assistantSpeaking: Boolean): Boolean {
            if (inputMode != "wake") return false
            val now = SystemClock.elapsedRealtime()
            if (assistantSpeaking && now - wakeSessionStart < WAKE_MAX_MS) {
                wakeOpenUntil = maxOf(wakeOpenUntil, now + WAKE_TAIL_MS)
            }
            return now < wakeOpenUntil
        }
    }

    private var session: VoiceSession? = null
    private var phoneCmd: PhoneCmdAgent? = null
    private var locationTracker: LocationTracker? = null
    private var heartbeatAgent: HeartbeatAgent? = null
    private var inboxAgent: InboxAgent? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == "STOP") {
            Log.i(TAG, "STOP requested")
            stopSelf()
            return START_NOT_STICKY
        }
        if (intent?.action == "SET_EARPIECE") {
            earpiecePref = intent.getBooleanExtra("on", false)
            session?.setEarpiece(earpiecePref)
            return START_STICKY
        }
        Log.i(TAG, "onStartCommand action=${intent?.action}")
        val prefs = getSharedPreferences("chaba", MODE_PRIVATE)
        inputMode = loadInputMode(prefs)
        loadPersona(prefs)
        startInForeground()
        running = true
        if (session == null) {
            session = VoiceSession(this).also {
                it.persona = persona
                it.start()
                voiceSession = it
            }
            phoneCmd = PhoneCmdAgent(this).also { it.start() }
            locationTracker = LocationTracker(this).also { it.start() }
            serviceStartElapsedMs = System.currentTimeMillis()
            heartbeatAgent = HeartbeatAgent(this).also { it.start() }
            inboxAgent = InboxAgent(this).also { it.start() }
        } else {
            // Repeat start intents (activity resume, STICKY redelivery)
            // must not spawn a twin VoiceSession — its orphaned socket
            // would keep streaming mic + audio alongside the live one
            // (double-voice bug, ada-dev 2026-12-23).
            voiceSession?.switchPersona(persona)
        }
        return START_STICKY
    }

    /**
     * FGS type mask must only include types whose while-in-use permission
     * is granted — startForeground throws SecurityException on API34+
     * otherwise. Camera/location are added once the user grants them.
     */
    private fun fgTypeMask(): Int {
        var mask = ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
        if (Build.VERSION.SDK_INT >= 34) {
            if (granted(android.Manifest.permission.CAMERA)) {
                mask = mask or ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA
            }
            if (granted(android.Manifest.permission.ACCESS_FINE_LOCATION) ||
                granted(android.Manifest.permission.ACCESS_COARSE_LOCATION)
            ) {
                mask = mask or ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION
            }
        }
        return mask
    }

    private fun granted(perm: String): Boolean =
        ContextCompat.checkSelfPermission(this, perm) == PackageManager.PERMISSION_GRANTED

    private fun startInForeground() {
        val notification = ChabaNotifications.build(this)
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(ChabaNotifications.ID, notification, fgTypeMask())
        } else {
            startForeground(ChabaNotifications.ID, notification)
        }
    }

    override fun onDestroy() {
        Log.i(TAG, "onDestroy")
        running = false
        pttHeld = false
        locationTracker?.stop()
        locationTracker = null
        phoneCmd?.stop()
        phoneCmd = null
        heartbeatAgent?.stop()
        heartbeatAgent = null
        inboxAgent?.stop()
        inboxAgent = null
        session?.stop()
        session = null
        voiceSession = null
        super.onDestroy()
    }
}
