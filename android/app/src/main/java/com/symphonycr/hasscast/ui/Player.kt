package com.symphonycr.hasscast.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusDirection
import androidx.compose.ui.focus.FocusManager
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEvent
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.tv.material3.MaterialTheme
import androidx.tv.material3.Text
import com.symphonycr.hasscast.Model
import com.symphonycr.hasscast.R
import com.symphonycr.hasscast.Stage
import com.symphonycr.hasscast.Target
import com.symphonycr.hasscast.Ui
import kotlinx.coroutines.delay

private enum class Panel { None, Controls, Settings }

@Composable
fun Player(model: Model, ui: Ui) {
    var panel by rememberSaveable { mutableStateOf(Panel.None) }
    val root = remember { FocusRequester() }
    val now = ui.presentation
    val view = LocalView.current
    val focus = LocalFocusManager.current
    val turned = ui.rotation != 0

    // The screensaver may appear when nothing is moving.
    DisposableEffect(now.active) {
        view.keepScreenOn = now.active
        onDispose { view.keepScreenOn = false }
    }
    LaunchedEffect(panel) { if (panel == Panel.None) root.requestFocus() }
    BackHandler(panel != Panel.None) {
        panel = if (panel == Panel.Settings) Panel.Controls else Panel.None
    }

    Box(
        Modifier
            .fillMaxSize()
            .onPreviewKeyEvent { event ->
                val open = { if (panel == Panel.None) panel = Panel.Controls }
                when {
                    mediaKey(model, event, open) -> true
                    panel == Panel.None -> arrows(model, now.stage, event, open)
                    else -> turned && steer(focus, ui.rotation, event)
                }
            }
            .focusRequester(root)
            .focusable(),
    ) {
        when (val stage = now.stage) {
            Stage.Blank -> Box(Modifier.fillMaxSize().turned(ui.rotation)) { Idle(ui) }
            is Stage.Slide -> Slides(
                stage,
                ui.base,
                ui.session,
                now.paused,
                ui.rotation,
                ui.volume,
                model::drawn,
                model::troubled,
            )

            is Stage.Live -> Countdown(stage, ui.base, ui.clock, now.frozen, ui.rotation, model::drawn)
        }
        Box(Modifier.fillMaxSize().turned(ui.rotation)) {
            // An old message may no longer be true. The time always is.
            now.status?.overlay?.takeIf { !ui.lost || it.style == "clock" }?.let { Caption(it, ui.clock) }
            if (panel == Panel.None && now.stage != Stage.Blank) Hints(ui)
            when (panel) {
                Panel.None -> Unit
                Panel.Controls -> Controls(model, ui) { panel = Panel.Settings }
                Panel.Settings -> Settings(model, ui) { panel = Panel.Controls }
            }
            if (ui.identifying) Identity(ui.name.ifEmpty { stringResource(R.string.app_name) })
        }
    }
}

private fun mediaKey(model: Model, event: KeyEvent, open: () -> Unit): Boolean {
    val mode = model.ui.value.presentation
    // With nothing to resume, the user has to choose a playlist.
    val play = if (mode.stage == Stage.Blank) open else model::toggle
    val action: () -> Unit = when (event.key) {
        Key.MediaPlayPause -> play
        Key.MediaPlay -> if (mode.active) ({}) else play
        Key.MediaPause -> ({ if (mode.active) model.toggle() })
        Key.MediaNext, Key.MediaFastForward -> ({ model.skip("next") })
        Key.MediaPrevious, Key.MediaRewind -> ({ model.skip("previous") })
        Key.MediaStop -> ({ model.command("stop") })
        else -> return false
    }
    if (fresh(event)) action()
    return true
}

private fun arrows(model: Model, stage: Stage, event: KeyEvent, open: () -> Unit): Boolean {
    val action: () -> Unit = when (event.key) {
        Key.DirectionCenter, Key.Enter, Key.NumPadEnter -> if (stage == Stage.Blank) open else model::toggle
        Key.DirectionLeft -> ({ model.skip("previous") })
        Key.DirectionRight -> ({ model.skip("next") })
        Key.DirectionUp, Key.DirectionDown, Key.Menu -> open
        else -> return false
    }
    if (fresh(event)) action()
    return true
}

/** Compose moves the focus as the panel is mounted. Follow what the person sees instead. */
private fun steer(focus: FocusManager, rotation: Int, event: KeyEvent): Boolean {
    val circle = listOf(FocusDirection.Up, FocusDirection.Right, FocusDirection.Down, FocusDirection.Left)
    val pressed = when (event.key) {
        Key.DirectionUp -> 0
        Key.DirectionRight -> 1
        Key.DirectionDown -> 2
        Key.DirectionLeft -> 3
        else -> return false
    }
    if (event.type == KeyEventType.KeyDown) focus.moveFocus(circle[(pressed + rotation / 90) % 4])
    return true
}

/** Holding a button must not skip a whole playlist. */
private fun fresh(event: KeyEvent) =
    event.type == KeyEventType.KeyDown && event.nativeKeyEvent.repeatCount == 0

@Composable
private fun Idle(ui: Ui) = Backdrop {
    Column(
        Modifier.align(Alignment.Center),
        Arrangement.spacedBy(16.dp),
        Alignment.CenterHorizontally,
    ) {
        Mark()
        Text(ui.name.ifEmpty { stringResource(R.string.app_name) }, style = MaterialTheme.typography.displaySmall)
        Muted(
            stringResource(
                when {
                    ui.incompatible -> R.string.incompatible
                    ui.online -> R.string.waiting
                    else -> R.string.connecting
                },
            ),
        )
    }
    Muted(stringResource(R.string.press_ok), Modifier.align(Alignment.BottomCenter))
}

@Composable
private fun BoxScope.Hints(ui: Ui) {
    val paused = ui.presentation.paused
    var visible by remember { mutableStateOf(false) }
    LaunchedEffect(paused) {
        visible = paused
        delay(3000)
        visible = false
    }
    Column(
        Modifier
            .align(if (ui.presentation.status?.overlay?.position == "bottom") Alignment.TopEnd else Alignment.BottomEnd)
            .padding(Safe),
        Arrangement.spacedBy(10.dp),
        Alignment.End,
    ) {
        if (visible) Pill(stringResource(R.string.paused))
        if (ui.lost) Pill(stringResource(if (ui.alone) R.string.offline_saved else R.string.offline))
    }
}

@Composable
private fun BoxScope.Controls(model: Model, ui: Ui, settings: () -> Unit) {
    val first = remember { FocusRequester() }
    val now = ui.presentation
    val status = now.status
    val allowed = status?.control != false
    val running = now.stage != Stage.Blank || status != null && status.mode != "stopped"
    val choose = status?.choose != false
    val lists = status?.playlists.orEmpty().takeIf { choose && ui.online && now.stage !is Stage.Live }
    val startable = allowed && !running && ui.online && status?.assigned == true
    // The focused button may be one that just disappeared.
    LaunchedEffect(allowed && running, startable, lists.isNullOrEmpty(), status?.held) { first.requestFocus() }
    Column(
        Modifier
            .align(Alignment.BottomCenter)
            .fillMaxWidth()
            .background(Brush.verticalGradient(listOf(Color.Transparent, Color(0xF2071624), Night)))
            .padding(Safe)
            .padding(top = 64.dp),
        Arrangement.spacedBy(18.dp),
    ) {
        Column(Modifier.padding(start = 8.dp)) {
            Text(ui.name.ifEmpty { stringResource(R.string.app_name) }, style = MaterialTheme.typography.headlineMedium)
            Muted(
                when {
                    !ui.online -> stringResource(R.string.connecting)
                    !allowed && !choose -> stringResource(R.string.locked)
                    now.stage is Stage.Live -> stringResource(R.string.countdown)
                    status?.temporary == true -> stringResource(R.string.temporary)
                    else -> status?.playlists?.find { it.id == status.playlist }?.name
                        ?: stringResource(R.string.waiting)
                },
            )
        }
        if (lists != null) {
            if (lists.isEmpty()) {
                Muted(stringResource(R.string.no_playlists))
            } else {
                LazyRow(
                    // Room for the focused button to grow without being cut.
                    contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    itemsIndexed(lists, { _, list -> list.id }) { n, list ->
                        Action(
                            list.name,
                            { model.command("play", list.id) },
                            if (n == 0 && !(allowed && running)) Modifier.focusRequester(first) else Modifier,
                            R.drawable.play,
                        )
                    }
                }
            }
        }
        // An upright screen needs two lines.
        FlowRow(Modifier.padding(start = 8.dp), Arrangement.spacedBy(12.dp), Arrangement.spacedBy(12.dp)) {
            if (startable) {
                Action(
                    stringResource(R.string.play),
                    { model.command("play") },
                    if (lists.isNullOrEmpty()) Modifier.focusRequester(first) else Modifier,
                    R.drawable.play,
                )
            }
            if (allowed && running) {
                Action(
                    stringResource(if (now.paused) R.string.resume else R.string.pause),
                    model::toggle,
                    Modifier.focusRequester(first),
                    if (now.paused) R.drawable.play else R.drawable.pause,
                )
                if (now.stage !is Stage.Live) {
                    Action(stringResource(R.string.previous), { model.skip("previous") }, icon = R.drawable.previous)
                    Action(stringResource(R.string.next), { model.skip("next") }, icon = R.drawable.next)
                }
                Action(stringResource(R.string.stop), { model.command("stop") }, icon = R.drawable.stop)
            }
            if (allowed && status?.automatic == true && status.held) {
                Action(stringResource(R.string.schedule), { model.command("auto") }, icon = R.drawable.calendar)
            }
            Action(
                stringResource(R.string.settings),
                settings,
                if (allowed && running || startable || !lists.isNullOrEmpty()) Modifier else Modifier.focusRequester(first),
                R.drawable.settings,
            )
            if (ui.target == Target.Demo) Action(stringResource(R.string.leave_demo), { model.go(Target.Setup) })
        }
    }
}
