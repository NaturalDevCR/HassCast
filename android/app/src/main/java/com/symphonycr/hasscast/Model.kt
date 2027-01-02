package com.symphonycr.hasscast

import android.app.Application
import android.os.Build
import android.os.SystemClock
import androidx.annotation.StringRes
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.symphonycr.hasscast.ui.Shelf
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.filterNotNull
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.IOException
import java.util.Locale
import kotlin.time.Duration.Companion.minutes
import kotlin.time.Duration.Companion.seconds

sealed interface Target {
    data object Setup : Target

    data class Pairing(val base: String) : Target

    data class Paired(val credential: Credential) : Target

    data object Demo : Target
}

data class Ui(
    val target: Target,
    val servers: List<Server> = emptyList(),
    val searched: Boolean = false,
    val code: String? = null,
    @param:StringRes val trouble: Int? = null,
    val online: Boolean = false,
    /** Short drops are not worth a warning over the picture. */
    val lost: Boolean = false,
    val incompatible: Boolean = false,
    val session: String = "",
    val base: String = "",
    /** Turns the running time of this device into the clock of the server, in milliseconds. */
    val clock: Long? = null,
    val name: String = "",
    val rotation: Int = 0,
    val volume: Int = 100,
    /** Shows the name in large letters for a moment. */
    val identifying: Boolean = false,
    /** Repeats the saved playlist until the server answers. */
    val alone: Boolean = false,
    val presentation: Presentation = Presentation(),
)

/** A text of the app, or one that the server wrote in the language of the television. */
data class Notice(@param:StringRes val id: Int, val text: String? = null)

class Model(application: Application) : AndroidViewModel(application) {
    private val app = application as App
    private val house = House(app.http)
    private val discovery = Discovery(app, house)
    private val store = app.store

    private val shelf = Shelf(app)
    private val saved = MutableStateFlow<ServerMessage.Saved?>(null)

    private val state = MutableStateFlow(
        initial(store.credential?.let { Target.Paired(it) } ?: Target.Setup),
    )
    val ui = state.asStateFlow()

    private val messages = MutableSharedFlow<Notice>(extraBufferCapacity = 4)
    val notices = messages.asSharedFlow()

    private var source: Source? = null
    private var ticket: Pair<String, House.Ticket>? = null
    private var identification: Job? = null

    /** A television that starts first needs these before the server answers. */
    private fun initial(target: Target) = if (target is Target.Paired) {
        Ui(target, base = target.credential.base, rotation = store.rotation, volume = store.volume)
    } else {
        Ui(target)
    }

    private fun notice(id: Int) = messages.tryEmit(Notice(id))

    /** Runs while the app is on screen. Leaving it closes every connection. */
    suspend fun run() = state.map { it.target }.distinctUntilChanged().collectLatest {
        when (it) {
            Target.Setup -> search()
            is Target.Pairing -> pair(it.base)
            is Target.Paired -> follow(
                LiveSource(app.http, it.credential, ::relocate, { decoders(app) }, ::spoken),
                it.credential,
            )

            Target.Demo -> {
                val words = store.locale()?.let(app::createConfigurationContext) ?: app
                follow(DemoSource(listOf(words.getString(R.string.demo_one), words.getString(R.string.demo_two))), null)
            }
        }
    }

    fun go(target: Target) {
        ticket = ticket?.takeIf { target == Target.Pairing(it.first) }
        state.value = initial(target)
    }

    fun disconnect() {
        store.credential = null
        store.rotation = 0
        store.volume = 100
        keep(null)
        go(Target.Setup)
        viewModelScope.launch { shelf.empty() }
    }

    fun drawn(content: String, ok: Boolean) =
        state.update { it.copy(presentation = it.presentation.drawn(content, ok)) }

    fun troubled(content: String, problem: Boolean) =
        state.update { it.copy(presentation = it.presentation.troubled(content, problem)) }

    private suspend fun search() = coroutineScope {
        launch {
            delay(8.seconds)
            state.update { it.copy(searched = true) }
        }
        discovery.servers().collect { found -> state.update { it.copy(servers = found) } }
    }

    private suspend fun relocate() = withTimeoutOrNull(6.seconds) {
        discovery.servers().map { list -> list.filter { it.readiness == Readiness.Ready }.map { it.base } }
            .first { it.isNotEmpty() }
    }.orEmpty()

    private suspend fun pair(base: String) {
        while (true) {
            try {
                // Keep the same code when the user leaves the app to look for Home Assistant.
                val current = ticket?.second ?: house.ask(base, "${Build.MANUFACTURER} ${Build.MODEL}")
                ticket = base to current
                state.update { it.copy(code = current.code, trouble = null) }
                when (val answer = house.poll(base, current)) {
                    House.Poll.Pending -> delay(2.seconds)
                    House.Poll.Expired -> ticket = null
                    is House.Poll.Approved -> {
                        store.credential = answer.credential
                        go(Target.Paired(answer.credential))
                        return
                    }
                }
            } catch (_: House.Busy) {
                state.update { it.copy(code = null, trouble = R.string.busy) }
                delay(15.seconds)
            } catch (_: IOException) {
                state.update { it.copy(trouble = R.string.unreachable) }
                delay(4.seconds)
            }
        }
    }

    private suspend fun follow(source: Source, credential: Credential?) = coroutineScope {
        this@Model.source = source
        val reports = launch {
            state.map { it.presentation.report() }.distinctUntilChanged().filterNotNull().collect { source.send(it) }
        }
        val patience = launch {
            state.map { it.online }.distinctUntilChanged().collectLatest { online ->
                state.update { it.copy(lost = false) }
                if (!online) {
                    delay(60.seconds)
                    state.update { it.copy(lost = true) }
                }
            }
        }
        val company = launch {
            state.map { it.online }.distinctUntilChanged().collectLatest { online ->
                if (credential == null) return@collectLatest
                if (online) {
                    while (true) {
                        source.send(app.health())
                        delay(5.minutes)
                    }
                }
                perform()
            }
        }
        val supplies = launch {
            state.map { it.online to it.session }.distinctUntilChanged().collectLatest { (online, session) ->
                if (credential == null || !online) return@collectLatest
                saved.filterNotNull().collectLatest { shelf.fill(it) { state.value.base to session } }
            }
        }
        try {
            source.events { report() }.collect { event ->
                when (event) {
                    is Event.Online -> {
                        state.update {
                            it.copy(
                                online = true,
                                alone = false,
                                incompatible = false,
                                session = event.session,
                                base = event.base,
                                clock = event.time.takeIf { it > 0 }
                                    ?.let { (it * 1000).toLong() - SystemClock.elapsedRealtime() },
                            )
                        }
                        source.send(report())
                        if (credential != null && event.base != credential.base) {
                            store.credential = credential.copy(base = event.base)
                        }
                    }

                    Event.Offline -> state.update { it.copy(online = false) }
                    Event.Incompatible -> state.update { it.copy(incompatible = true) }
                    Event.Rejected -> {
                        notice(R.string.revoked)
                        disconnect()
                    }

                    is Event.Message -> {
                        receive(event.message)
                        if (credential != null) remember(event.message)
                    }
                }
            }
        } finally {
            reports.cancel()
            patience.cancel()
            company.cancel()
            supplies.cancel()
            state.update { it.copy(online = false) }
            this@Model.source = null
        }
    }

    private fun report() = state.value.presentation.report() ?: ClientMessage.State("idle", "")

    private fun spoken() = store.language ?: Locale.getDefault().toLanguageTag()

    private fun keep(playlist: ServerMessage.Saved?) {
        saved.value = playlist
        store.playlist = playlist
    }

    /** What the television needs when it starts before the server. */
    private suspend fun remember(message: ServerMessage) = withContext(Dispatchers.IO) {
        when (message) {
            is ServerMessage.Status -> {
                if (store.rotation != message.rotation) store.rotation = message.rotation
                if (store.volume != message.volume) store.volume = message.volume
            }

            is ServerMessage.Saved -> keep(message.takeIf { it.items.isNotEmpty() })
            // Nothing should play, so there is nothing to recover.
            ServerMessage.Stop -> keep(null)
            else -> Unit
        }
    }

    /** Repeats the saved playlist. Runs until the server answers. */
    private suspend fun perform() {
        val empty = state.value.presentation.stage == Stage.Blank
        // A server that only restarts comes back before this.
        delay(if (empty) 10.seconds else 60.seconds)
        val (stage, status) = state.value.presentation.run { stage to status }
        val stopped = status != null && (status.mode != "playing" || status.temporary || status.countdown)
        if (stopped || stage is Stage.Live || state.value.incompatible) return
        val playlist = withContext(Dispatchers.IO) { store.playlist?.let { shelf.ready(it) } } ?: return
        val items = playlist.after((stage as? Stage.Slide)?.image)
        if (items.isEmpty()) return
        var n = 0
        while (true) {
            val item = items[n % items.size]
            val next = items[(n + 1) % items.size].image.takeIf { items.size > 1 }
            val show = ServerMessage.Show("alone-${SystemClock.elapsedRealtime()}", item.image, next, playlist.transition)
            state.update { it.copy(alone = true, presentation = it.presentation.receive(show)) }
            if (next == null) awaitCancellation()
            delay(item.seconds.seconds)
            n++
        }
    }

    private fun identify(time: Int) {
        identification?.cancel()
        identification = viewModelScope.launch {
            state.update { it.copy(identifying = true) }
            delay(time.coerceIn(1, 60).seconds)
            state.update { it.copy(identifying = false) }
        }
    }

    private fun receive(message: ServerMessage) {
        if (message is ServerMessage.Identify) identify(message.seconds)
        if (message is ServerMessage.Error) {
            val text = message.message.takeIf { message.language != null && it.isNotBlank() }
            messages.tryEmit(
                if (message.code == "disabled") Notice(R.string.locked) else Notice(R.string.rejected, text),
            )
        }
        state.update {
            it.copy(
                presentation = it.presentation.receive(message),
                name = (message as? ServerMessage.Status)?.name ?: it.name,
                rotation = (message as? ServerMessage.Status)?.rotation ?: it.rotation,
                volume = (message as? ServerMessage.Status)?.volume ?: it.volume,
            )
        }
    }

    // Remote control

    fun command(command: String, playlist: String? = null) {
        val now = state.value
        val status = now.presentation.status
        when {
            !now.online -> notice(R.string.not_connected)
            status != null && !(if (playlist != null) status.choose else status.control) ->
                notice(R.string.locked)

            source?.send(ClientMessage.Command(command, playlist)) != true ->
                notice(R.string.not_connected)
        }
    }

    fun toggle() {
        val now = state.value.presentation
        when {
            now.stage is Stage.Live ->
                state.update { it.copy(presentation = it.presentation.copy(frozen = !now.frozen)) }

            now.status?.mode == "playing" -> command("pause")
            now.status?.mode == "paused" -> command("resume")
            !state.value.online -> notice(R.string.not_connected)
        }
    }

    fun skip(command: String) {
        // The next of temporary content is the presentation that it interrupted.
        if (state.value.presentation.stage is Stage.Slide) command(command)
    }

    var autostart
        get() = store.autostart
        set(value) {
            store.autostart = value
        }

    var language
        get() = store.language
        set(value) {
            store.language = value
        }
}
