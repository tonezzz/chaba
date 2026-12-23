package dev.chaba.phone.ui

import android.content.Intent
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Face
import androidx.compose.material.icons.filled.Group
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Person
import androidx.compose.material3.AssistChip
import androidx.compose.material3.AssistChipDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.chaba.phone.BuildConfig
import dev.chaba.phone.ChabaService
import dev.chaba.phone.IdentityGate
import dev.chaba.phone.Persona
import dev.chaba.phone.modules.ChabaModule
import dev.chaba.phone.modules.Modules

/**
 * Home = module launcher. Voice is the primary tile; everything else is
 * a stub screen until its phase lands (see Modules.kt).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChabaHome(
    initialModuleId: String? = null,
    startVoiceService: () -> Unit,
    stopVoiceService: () -> Unit,
    setEarpiece: (Boolean) -> Unit,
    onIdentityGate: () -> Unit,
    onPersonaRequest: (Persona) -> Unit = {},
) {
    var openModule by remember {
        mutableStateOf(initialModuleId?.let { Modules.byId(it) })
    }
    var serviceRunning by remember { mutableStateOf(ChabaService.running) }
    var inputMode by remember { mutableStateOf(ChabaService.inputMode) }
    var persona by remember { mutableStateOf(ChabaService.persona) }
    var linkStatus by remember { mutableStateOf("link: —") }
    val context = androidx.compose.ui.platform.LocalContext.current

    // Cheap poll — ChabaService.running/inputMode are plain @Volatile flags.
    androidx.compose.runtime.LaunchedEffect(Unit) {
        while (true) {
            serviceRunning = ChabaService.running
            inputMode = ChabaService.inputMode
            persona = ChabaService.persona
            linkStatus = run {
                val vs = ChabaService.voiceSession
                when {
                    vs == null -> "link: —"
                    !vs.isConnected -> "link: reconnecting…"
                    !vs.isReady -> "link: connecting…"
                    else -> "link: live"
                }
            }
            kotlinx.coroutines.delay(1000)
        }
    }

    // Identity gate auto-runs when the voice service comes up — the
    // biometric step-up only means something against a live session.
    var wasRunning by remember { mutableStateOf(serviceRunning) }
    androidx.compose.runtime.LaunchedEffect(serviceRunning) {
        if (serviceRunning && !wasRunning) onIdentityGate()
        wasRunning = serviceRunning
    }

    val module = openModule
    if (module == null) {
        Scaffold(
            topBar = {
                TopAppBar(
                    title = {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("Chaba App", fontWeight = FontWeight.Bold)
                            Spacer(Modifier.width(8.dp))
                            Text(
                                BuildConfig.VERSION_NAME,
                                fontSize = 12.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            Spacer(Modifier.width(12.dp))
                            Text(
                                if (serviceRunning) "voice running"
                                else "voice stopped",
                                fontSize = 12.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            Spacer(Modifier.width(8.dp))
                            Text(
                                personaBadge(persona),
                                fontSize = 12.sp,
                                fontWeight = FontWeight.SemiBold,
                                color = MaterialTheme.colorScheme.primary,
                            )
                        }
                    },
                    colors = TopAppBarDefaults.topAppBarColors(
                        containerColor = MaterialTheme.colorScheme.surface,
                    ),
                )
            }
        ) { pad ->
            Column(Modifier.fillMaxSize().padding(pad)) {
                PersonaRow(
                    active = persona,
                    onSelect = onPersonaRequest,
                )
                LazyVerticalGrid(
                    columns = GridCells.Fixed(3),
                    contentPadding = PaddingValues(16.dp),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .weight(1f),
                ) {
                    items(Modules.all, key = { it.id }) { m ->
                        ModuleTile(m) { openModule = m }
                    }
                }
            }
        }
    } else {
        Scaffold(
            topBar = {
                TopAppBar(
                    title = { Text(module.title) },
                    navigationIcon = {
                        IconButton(onClick = { openModule = null }) {
                            Icon(
                                Icons.AutoMirrored.Filled.ArrowBack,
                                contentDescription = "Back",
                            )
                        }
                    },
                    colors = TopAppBarDefaults.topAppBarColors(
                        containerColor = MaterialTheme.colorScheme.surface,
                    ),
                )
            }
        ) { pad ->
            when (module.id) {
                "voice" -> VoiceScreen(
                    running = serviceRunning,
                    linkStatus = linkStatus,
                    persona = persona,
                    earpiece = ChabaService.earpiecePref,
                    inputMode = inputMode,
                    onToggleService = {
                        if (serviceRunning) stopVoiceService() else startVoiceService()
                    },
                    onEarpiece = setEarpiece,
                    onInputMode = { mode ->
                        ChabaService.inputMode = mode
                        ChabaService.pttHeld = false
                        context.getSharedPreferences("chaba", android.content.Context.MODE_PRIVATE)
                            .edit().putString("input_mode", mode).apply()
                        inputMode = mode
                    },
                    onPersona = { p -> onPersonaRequest(p) },
                    onPttHeld = { held -> ChabaService.pttHeld = held },
                    onIdentityGate = onIdentityGate,
                    modifier = Modifier.padding(pad),
                )
                "inbox" -> InboxScreen(Modifier.padding(pad))
                "tools" -> ToolsScreen(Modifier.padding(pad))
                else -> ModulePlaceholder(module, Modifier.padding(pad))
            }
        }
    }
}

/** Active-persona caption for the top bar — "Kaewta · KK". */
private fun personaBadge(p: Persona): String =
    if (p.person.isNotEmpty()) "${p.label} · ${p.person}" else p.label

private fun personaIcon(p: Persona) = when (p) {
    Persona.CHABA -> Icons.Filled.Person
    Persona.KAELWTA -> Icons.Filled.Face
    Persona.GUEST -> Icons.Filled.Group
    Persona.ADA_DEV -> Icons.Filled.Person
}

/**
 * Home persona row (card chaba-phone-persona-icon-menu): one tap selects
 * the active Ada lane — no sub-page navigation. The row goes through
 * IdentityGate.claimFor via onPersonaRequest, so restricted lanes demand
 * a fresh fingerprint+voice match; the lock badge shows which lanes the
 * current verified identity can't claim yet.
 */
@Composable
private fun PersonaRow(
    active: Persona,
    onSelect: (Persona) -> Unit,
) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceEvenly,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Persona.entries.filter { it.homeRow }.forEach { p ->
                PersonaIcon(p, selected = active == p, onClick = { onSelect(p) })
            }
        }
        val gateStatus = IdentityGate.status
        if (gateStatus.isNotEmpty() && gateStatus != "idle") {
            Text(
                gateStatus,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(top = 4.dp),
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PersonaIcon(p: Persona, selected: Boolean, onClick: () -> Unit) {
    val claimable = IdentityGate.canClaim(p)
    val locked = p.configured && !claimable
    Surface(
        onClick = onClick,
        shape = RoundedCornerShape(14.dp),
        color = if (selected) MaterialTheme.colorScheme.primaryContainer
        else MaterialTheme.colorScheme.surfaceVariant,
        border = if (selected) BorderStroke(2.dp, MaterialTheme.colorScheme.primary)
        else null,
    ) {
        Column(
            modifier = Modifier.padding(horizontal = 18.dp, vertical = 8.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Box {
                Icon(
                    personaIcon(p),
                    contentDescription = p.label,
                    tint = if (p.configured) MaterialTheme.colorScheme.primary
                    else MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.4f),
                    modifier = Modifier.size(30.dp),
                )
                if (locked) {
                    Surface(
                        shape = CircleShape,
                        color = MaterialTheme.colorScheme.surface,
                        modifier = Modifier.align(Alignment.BottomEnd),
                    ) {
                        Icon(
                            Icons.Filled.Lock,
                            contentDescription = "locked — verify identity",
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.size(13.dp),
                        )
                    }
                }
            }
            Spacer(Modifier.height(2.dp))
            Text(
                p.person.ifEmpty { p.label },
                fontSize = 12.sp,
                fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal,
                color = if (p.configured) MaterialTheme.colorScheme.onSurface
                else MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text(
                if (!p.configured) "soon" else p.label,
                fontSize = 9.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
private fun ModuleTile(module: ChabaModule, onClick: () -> Unit) {
    Card(
        onClick = onClick,
        shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceVariant,
        ),
        modifier = Modifier
            .fillMaxWidth()
            .height(110.dp),
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(12.dp),
            verticalArrangement = Arrangement.SpaceBetween,
        ) {
            Icon(
                module.icon,
                contentDescription = module.title,
                tint = MaterialTheme.colorScheme.primary,
                modifier = Modifier.size(28.dp),
            )
            Column {
                Text(
                    module.title,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 14.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        module.subtitle,
                        fontSize = 11.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f, fill = false),
                    )
                    Spacer(Modifier.width(4.dp))
                    PhaseChip(module.phase)
                }
            }
        }
    }
}

@Composable
private fun PhaseChip(phase: String) {
    val live = phase == "live"
    AssistChip(
        onClick = {},
        label = { Text(phase, fontSize = 10.sp) },
        colors = AssistChipDefaults.assistChipColors(
            containerColor = if (live) MaterialTheme.colorScheme.primaryContainer
            else MaterialTheme.colorScheme.surface,
        ),
    )
}

@Composable
private fun ModulePlaceholder(module: ChabaModule, modifier: Modifier = Modifier) {
    Column(
        modifier = modifier
            .fillMaxSize()
            .padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Icon(
            module.icon,
            contentDescription = null,
            tint = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.size(64.dp),
        )
        Spacer(Modifier.height(16.dp))
        Text(module.title, style = MaterialTheme.typography.titleLarge)
        Spacer(Modifier.height(8.dp))
        Text(
            "${module.subtitle} — lands in ${module.phase}",
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}
