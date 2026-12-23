package dev.chaba.phone

import android.content.Context

/**
 * Voice persona — which Ada lane the voice loop connects to.
 * One key per lane, baked per-build via BuildConfig; device_id is shared.
 * There is NO persona/session param on the wire — routing IS the
 * endpoint+key pair (verified against ada-voice auth.py
 * websocket_caller: ?api_key= + device_id only). Each lane is a
 * separate ada-voice backend with its own memory banks, CMS
 * collection and tool profile (ssot.apps.ada-persona-lanes.yml), so
 * lane isolation is server-side by construction.
 *
 * Lanes:
 *   chaba    -> ada-ha-tony  idc03 :8002  (tony-ha household, owner Tony)
 *   kaewta   -> ada-kk       idc03 :8007  (kk-ha household, member KK)
 *   guest    -> ada-guest    idc03 (planned :8010, CHABA_MEMORY=1 —
 *               docs/kb/chaba-guest-service.md; disabled until a guest
 *               key is baked in via ADA_API_KEY_GUEST)
 *   ada_dev  -> ada-dev      omen  :8005  (lab lane, tailnet-IP bind)
 *
 * claimants = speaker names the IdentityGate voice match may return
 * for this lane (normalized: 'person.tony'/'Tony'/'tony' -> 'tony').
 * Empty set = open lane (guest — anyone may claim). IdentityGate treats
 * 'tony' as unlock-all: he is a member of every household lane.
 * homeRow = show as a one-tap icon on the Chaba App home screen.
 */
enum class Persona(
    val id: String,
    val label: String,
    val hint: String,
    val person: String,
    val wsUrl: String,
    val apiKey: String,
    val claimants: Set<String>,
    val homeRow: Boolean,
) {
    CHABA(
        "chaba", "Chaba", "tony-ha", "Tony",
        "wss://idc03.taila0626a.ts.net/apps/ha/ada-tony/ws",
        BuildConfig.ADA_API_KEY_CHABA,
        claimants = setOf("tony", "kk"),
        homeRow = true,
    ),
    KAELWTA(
        "kaewta", "Kaewta", "kk-ha", "KK",
        "wss://idc03.taila0626a.ts.net/apps/ha/ada-kk/ws",
        BuildConfig.ADA_API_KEY_KK,
        claimants = setOf("tony", "kk"),
        homeRow = true,
    ),
    GUEST(
        "guest", "Guest", "guest lane", "Guest",
        "wss://idc03.taila0626a.ts.net/apps/ha/ada-guest/ws",
        BuildConfig.ADA_API_KEY_GUEST,
        claimants = emptySet(),
        homeRow = true,
    ),
    ADA_DEV(
        "ada_dev", "Ada Dev", "dev lane", "Dev",
        "ws://100.75.102.88:8005/ws",
        BuildConfig.ADA_API_KEY_DEV,
        claimants = setOf("tony"),
        homeRow = false,
    );

    /** False until a per-lane key is baked in — the tile renders "soon"
     *  and claims are refused instead of opening a dead socket. */
    val configured: Boolean get() = apiKey.isNotEmpty()

    /** REST base for the lane's api endpoints (speaker match etc.). */
    val restBase: String
        get() = wsUrl.removeSuffix("/ws")
            .replaceFirst("wss://", "https://")
            .replaceFirst("ws://", "http://")

    companion object {
        fun byId(id: String?): Persona =
            entries.firstOrNull { it.id == id } ?: CHABA
    }
}

/** Single write path for persona selection — persists the pref and
 *  pushes it into the live service (ChabaService.setPersona reconnects
 *  the WS session on switch). Used by the home icon row AND the voice
 *  screen chips so both go through the same IdentityGate claim check. */
object PersonaBus {
    fun apply(context: Context, p: Persona) {
        context.getSharedPreferences("chaba", Context.MODE_PRIVATE)
            .edit().putString("persona", p.id).apply()
        ChabaService.setPersona(p)
    }
}
