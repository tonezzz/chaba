package dev.chaba.phone

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.lifecycleScope
import dev.chaba.phone.ui.ChabaHome
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Chaba App home — a launcher of phone modules (voice, inbox, tools,
 * camera, screen, files, settings). The voice module wraps the existing
 * ChabaService FGS; other modules are stubs until their phase lands.
 */
class MainActivity : FragmentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        ensurePermissions()
        maybePromptBatteryExemption()
        // Mic-mode pref survives service restarts; mirror it into the
        // volatile flag so the UI shows the right state before start.
        ChabaService.inputMode = ChabaService.loadInputMode(
            getSharedPreferences("chaba", MODE_PRIVATE)
        )
        // Identity gate on launch (spec item 3): only when a live voice
        // session exists to assert against — the ChabaHome effect covers
        // the service-started-from-UI path.
        lifecycleScope.launch {
            delay(1200)
            if (ChabaService.running) IdentityGate.run(this@MainActivity)
        }
        setContent {
            ChabaTheme {
                Surface(color = MaterialTheme.colorScheme.background) {
                    ChabaHome(
                        initialModuleId = intent.getStringExtra("open_module"),
                        startVoiceService = {
                            ContextCompat.startForegroundService(
                                this, Intent(this, ChabaService::class.java)
                            )
                        },
                        stopVoiceService = {
                            startService(
                                Intent(this, ChabaService::class.java)
                                    .setAction("STOP")
                            )
                        },
                        setEarpiece = { on ->
                            ChabaService.earpiecePref = on
                            if (ChabaService.running) {
                                startService(
                                    Intent(this, ChabaService::class.java)
                                        .setAction("SET_EARPIECE")
                                        .putExtra("on", on)
                                )
                            }
                        },
                        onIdentityGate = {
                            lifecycleScope.launch { IdentityGate.run(this@MainActivity) }
                        },
                        // Persona icon row + voice chips both land here —
                        // claimFor applies the switch or runs the gate.
                        onPersonaRequest = { p ->
                            lifecycleScope.launch {
                                IdentityGate.claimFor(this@MainActivity, p)
                            }
                        },
                    )
                }
            }
        }
    }

    private fun ensurePermissions() {
        val need = mutableListOf(
            Manifest.permission.RECORD_AUDIO,
            Manifest.permission.CAMERA,
            Manifest.permission.ACCESS_FINE_LOCATION,
        )
        if (Build.VERSION.SDK_INT >= 33) {
            need += Manifest.permission.POST_NOTIFICATIONS
        }
        val missing = need.filter {
            ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty()) {
            ActivityCompat.requestPermissions(this, missing.toTypedArray(), 1)
        }
    }

    /** First-run battery-optimization exemption prompt (spec item 2). */
    private fun maybePromptBatteryExemption() {
        val prefs = getSharedPreferences("chaba", MODE_PRIVATE)
        if (prefs.getBoolean("battery_prompted", false)) return
        val pm = getSystemService(POWER_SERVICE) as android.os.PowerManager
        if (pm.isIgnoringBatteryOptimizations(packageName)) {
            prefs.edit().putBoolean("battery_prompted", true).apply()
            return
        }
        prefs.edit().putBoolean("battery_prompted", true).apply()
        try {
            startActivity(
                android.content.Intent(
                    android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                    android.net.Uri.parse("package:$packageName"),
                )
            )
        } catch (e: android.content.ActivityNotFoundException) {
            // Some builds lack the per-app request screen — fall back to
            // the exemption list (spec item 1 fallback).
            startActivity(
                android.content.Intent(
                    android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS
                )
            )
        }
    }
}

@Composable
private fun ChabaTheme(content: @Composable () -> Unit) {
    val light = lightColorScheme(
        primary = Color(0xFFB03060),
        secondary = Color(0xFF7A4A8C),
        tertiary = Color(0xFFD9A441),
    )
    val dark = darkColorScheme(
        primary = Color(0xFFE58BB0),
        secondary = Color(0xFFC9A0D6),
        tertiary = Color(0xFFE8C078),
    )
    MaterialTheme(
        colorScheme = if (androidx.compose.foundation.isSystemInDarkTheme()) dark else light,
        content = content,
    )
}
