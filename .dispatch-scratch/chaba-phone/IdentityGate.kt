package dev.chaba.phone

import android.os.SystemClock
import android.util.Log
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricPrompt
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import dev.chaba.phone.data.SpeakerApi
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Identity gate (spec item 3 / M3):
 *   fingerprint = the enrolled-member GATE (BiometricPrompt
 *   BIOMETRIC_STRONG on launch), voice = WHO (~3 s clip ->
 *   /api/speakers/match, same scoring as the live session path).
 *
 * On biometric success the gate also sends the WS `owner_assertion`
 * control so the backend elevates the session to the key-pinned owner
 * (via=biometric, device-verified). Live voice ID keeps refining
 * afterwards — the assertion is a prior, not a lock.
 *
 * `status` is Compose-observable so VoiceScreen can render progress
 * without a callback plumbing layer.
 */
object IdentityGate {

    private const val TAG = "IdentityGate"

    var status by mutableStateOf("idle")
        private set
    var running by mutableStateOf(false)
        private set

    /** Last completed gate outcome, for the UI badge. */
    var lastResult by mutableStateOf<String?>(null)
        private set

    // -- persona claims (card chaba-phone-persona-icon-menu) -------------
    //
    // The voice match — NOT the biometric prompt and NOT the backend
    // owner_assertion — is the "who" for persona claims: fingerprint
    // proves an enrolled member is holding the device, the voice clip
    // says which member. owner_asserted is deliberately NOT fed in here:
    // it elevates to the key-pinned owner regardless of whose finger
    // passed, which would let any enrolled finger unlock every lane.

    /** Normalized speaker of the last confident voice match
     *  ('person.tony'/'Tony'/'tony' all collapse to 'tony'). Compose
     *  state so the home persona row re-locks/unlocks live. */
    var verifiedSpeaker by mutableStateOf<String?>(null)
        private set

    @Volatile private var verifiedAtMs = 0L
    private const val VERIFY_TTL_MS = 10 * 60_000L

    private fun speakerTokens(vararg raws: String?): Set<String> {
        val out = mutableSetOf<String>()
        for (raw in raws) {
            val s = raw?.trim()?.lowercase()
                ?.substringAfterLast('.')?.substringAfterLast('/')
                ?.trim().orEmpty()
            if (s.isNotEmpty()) out += s
        }
        return out
    }

    /** Record the identity a voice match settled on. Prefers the enrolled
     *  speaker name, falls back to ha_person then display_name. */
    fun noteMatch(m: SpeakerApi.Match?) {
        if (m == null) return
        val spk = speakerTokens(m.name).firstOrNull()
            ?: speakerTokens(m.haPerson).firstOrNull()
            ?: speakerTokens(m.displayName).firstOrNull()
        if (spk != null) {
            verifiedSpeaker = spk
            verifiedAtMs = SystemClock.elapsedRealtime()
        }
    }

    /** True when the last verified voice identity may claim this lane:
     *  open lanes (empty claimants) always; 'tony' unlocks all; anyone
     *  else must be in the persona's claimant set within the TTL. */
    fun canClaim(p: Persona): Boolean {
        if (p.claimants.isEmpty()) return true
        val spk = verifiedSpeaker ?: return false
        if (SystemClock.elapsedRealtime() - verifiedAtMs > VERIFY_TTL_MS) {
            return false
        }
        return spk == "tony" || p.claimants.contains(spk)
    }

    /**
     * Persona claim entry point for the home icon row and the voice
     * screen chips. Applies the switch itself on success.
     *
     * - Same persona / unconfigured lane -> status message, no switch.
     * - Service not running -> nothing live to constrain; the pref
     *   applies at next start where the auto identity gate runs anyway.
     * - Restricted lane + stale/missing identity -> runs the full gate
     *   (biometric + ~3 s voice clip matched against the TARGET lane's
     *   speaker store, falling back to the tony lane) and re-checks.
     */
    suspend fun claimFor(activity: FragmentActivity, p: Persona): Boolean {
        if (p == ChabaService.persona) return true
        if (!p.configured) {
            status = "${p.person} lane isn't provisioned yet " +
                "(no API key baked in)"
            return false
        }
        val session = ChabaService.voiceSession
        if (!ChabaService.running || session == null || !session.isConnected) {
            PersonaBus.apply(activity, p)
            return true
        }
        if (!canClaim(p)) run(activity, p)
        if (!canClaim(p)) {
            status = "can't claim ${p.label} (${p.person}) — voice didn't " +
                "match an allowed member; staying on " +
                ChabaService.persona.label
            return false
        }
        PersonaBus.apply(activity, p)
        status = "verified ${verifiedSpeaker} — switched to " +
            "${p.label} (${p.person})"
        return true
    }

    suspend fun run(activity: FragmentActivity, forPersona: Persona? = null) {
        if (running) return
        running = true
        // Every gate run re-establishes identity from scratch — a stale
        // 'tony' token must not outlive the person now holding the phone.
        // noteMatch() below repopulates only on a confident voice match.
        verifiedSpeaker = null
        verifiedAtMs = 0L
        try {
            // The gate fires ~1 s after the service starts but the WS
            // handshake takes a few seconds — wait for it (bounded).
            val deadline = System.currentTimeMillis() + 20_000
            var session = ChabaService.voiceSession
            while (session != null && !session.isConnected &&
                System.currentTimeMillis() < deadline
            ) {
                kotlinx.coroutines.delay(500)
                session = ChabaService.voiceSession
            }
            if (session == null || !session.isConnected) {
                status = "voice session not connected — start the service first"
                return
            }

            // -- step 1: fingerprint gate ---------------------------------
            val bm = BiometricManager.from(activity)
            val can = bm.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG)
            if (can != BiometricManager.BIOMETRIC_SUCCESS) {
                status = "biometric unavailable (code $can) — voice match only"
                Log.w(TAG, "BIOMETRIC_STRONG unavailable: $can")
            } else {
                status = "fingerprint gate…"
                val ok = authenticate(activity)
                if (!ok) {
                    status = "fingerprint cancelled/failed — session stays unasserted"
                    lastResult = "gate failed"
                    return
                }
            }

            // -- step 2: ~3 s voice clip -> speaker match ------------------
            if (session.isAssistantSpeaking) {
                status = "Ada is speaking — retry the voice check in a moment"
                return
            }
            status = "SPEAK NOW — 3 s voice clip"
            val pcm = session.captureClip(3)
            if (pcm == null) {
                status = "clip failed (timeout or Ada started speaking)"
                return
            }
            status = "matching voice…"
            val match = SpeakerApi.match(
                pcm, forPersona ?: ChabaService.persona)
            noteMatch(match)
            if (match == null) {
                status = "voice match request failed"
            } else {
                val who = match.displayName ?: match.name ?: "no confident match"
                status = "voice: $who (score ${"%.2f".format(match.score)}" +
                    ", best ${match.best ?: "?"} ${"%.2f".format(match.bestScore)})"
                lastResult = "voice=$who bio=${if (can == BiometricManager.BIOMETRIC_SUCCESS) "ok" else "n/a"}"
            }

            // -- step 3: owner assertion over the live WS ------------------
            // Only meaningful when the fingerprint gate actually passed —
            // it is the device-verified half of "fingerprint=gate".
            if (can == BiometricManager.BIOMETRIC_SUCCESS) {
                status += " · asserting owner…"
                val asserted = session.sendOwnerAssertion(true)
                status = if (asserted) {
                    "$status\nowner asserted (via=biometric)"
                } else {
                    "$status\nowner assertion rejected/timeout"
                }
                lastResult = (lastResult ?: "") +
                    if (asserted) " asserted" else " assert-failed"
            }
        } catch (e: Exception) {
            Log.w(TAG, "gate error: ${e.message}")
            status = "gate error: ${e.message}"
        } finally {
            running = false
        }
    }

    private suspend fun authenticate(activity: FragmentActivity): Boolean {
        val deferred = CompletableDeferred<Boolean>()
        val executor = ContextCompat.getMainExecutor(activity)
        val prompt = BiometricPrompt(activity, executor,
            object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(
                    result: BiometricPrompt.AuthenticationResult,
                ) {
                    deferred.complete(true)
                }
                override fun onAuthenticationError(code: Int, err: CharSequence) {
                    Log.i(TAG, "biometric error $code: $err")
                    deferred.complete(false)
                }
                // onAuthenticationFailed = bad fingerprint, prompt stays up.
            })
        val info = BiometricPrompt.PromptInfo.Builder()
            .setTitle("Chaba identity gate")
            .setSubtitle("Fingerprint opens the gate — your voice says who")
            .setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG)
            .setNegativeButtonText("Cancel")
            .build()
        prompt.authenticate(info)
        return try {
            withTimeoutOrNull(120_000) { deferred.await() } ?: false
        } finally {
            runCatching { prompt.cancelAuthentication() }
        }
    }
}
