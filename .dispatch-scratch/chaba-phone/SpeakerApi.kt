package dev.chaba.phone.data

import dev.chaba.phone.BuildConfig
import dev.chaba.phone.Persona
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/** Client for ada-voice speaker identity endpoints (spec item 3). */
object SpeakerApi {

    private val client = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .build()

    data class Match(
        val name: String?,
        val score: Double,
        val displayName: String?,
        val haPerson: String?,
        val best: String?,
        val bestScore: Double,
        val threshold: Double,
    )

    /**
     * POST /api/speakers/match — base64 PCM16 16kHz mono clip -> scored
     * identification (same threshold/margin decision as the live path).
     * Returns null on transport/HTTP failure; `name == null` means "no
     * confident match" (score below threshold), which is a valid answer.
     *
     * `lane` picks the speaker store to query — each persona backend
     * enrolls its own household members, so a claim check should ask the
     * TARGET lane first, then fall back to the tony lane (the most
     * populated store — kk is a member of tony-ha). First confident
     * match wins; a lane's negative answer is kept only if no lane
     * produces a confident one.
     */
    suspend fun match(pcm16k: ByteArray, lane: Persona? = null): Match? =
        withContext(Dispatchers.IO) {
            val lanes = buildList {
                lane?.takeIf { it.configured }?.let { add(it) }
                Persona.CHABA
                    .takeIf { it.configured && it != lane }
                    ?.let { add(it) }
            }.ifEmpty { listOf(Persona.CHABA) }

            var negative: Match? = null
            for (l in lanes) {
                val m = matchOn(l.restBase, l.apiKey, pcm16k) ?: continue
                if (m.name != null) return@withContext m
                if (negative == null) negative = m
            }
            negative
        }

    private fun matchOn(base: String, apiKey: String, pcm16k: ByteArray): Match? {
        val body = JSONObject()
            .put("audio", android.util.Base64.encodeToString(pcm16k, android.util.Base64.NO_WRAP))
            .toString()
            .toRequestBody("application/json".toMediaType())
        val req = Request.Builder()
            .url("$base/api/speakers/match")
            .header("x-api-key", apiKey)
            .header("x-device-id", BuildConfig.DEVICE_ID)
            .post(body)
            .build()
        return try {
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                val o = JSONObject(resp.body?.string().orEmpty())
                Match(
                    name = o.optString("match").ifEmpty { null },
                    score = o.optDouble("score", 0.0),
                    displayName = o.optString("display_name").ifEmpty { null },
                    haPerson = o.optString("ha_person").ifEmpty { null },
                    best = o.optString("best").ifEmpty { null },
                    bestScore = o.optDouble("best_score", 0.0),
                    threshold = o.optDouble("threshold", 0.0),
                )
            }
        } catch (e: Exception) {
            android.util.Log.w("SpeakerApi", "match failed: ${e.message}")
            null
        }
    }
}
