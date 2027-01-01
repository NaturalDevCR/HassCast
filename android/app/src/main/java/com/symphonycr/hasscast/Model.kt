package com.symphonycr.hasscast

import android.app.Application
import android.os.Build
import android.os.SystemClock
import androidx.annotation.StringRes
import androidx.lifecycle.AndroidViewModel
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
import kotlinx.coroutines.withTimeoutOrNull
import java.io.IOException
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
    val presentation: Presentation = Presentation(),
)

class Model(application: Application) : AndroidViewModel(application) {
    private val app = application as App
    private val house = House(app.http)
    private val discovery = Discovery(app, house)
    private val store = app.store

    private val state = MutableStateFlow(
        Ui(store.credential?.let { Target.Paired(it) } ?: Target.Setup),
    )
    val ui = state.asStateFlow()

    private val messages = MutableSharedFlow<Int>(extraBufferCapacity = 4)
    val notices = messages.asSharedFlow()

    private var source: Source? = null
    private var ticket: Pair<String, House.Ticket>? = null

    /** Runs while the app is on screen. Leaving it closes every connection. */
    suspend fun run() = state.map { it.target }.distinctUntilChanged().collectLatest {
        when (it) {
            Target.Setup -> search()
            is Target.Pairing -> pair(it.base)
            is Target.Paired -> follow(LiveSource(app.http, it.credential, ::relocate, app.decoders), it.credential)
            Target.Demo -> {
                val words = store.locale()?.let(app::createConfigurationContext) ?: app
                follow(DemoSource(listOf(words.getString(R.string.demo_one), words.getString(R.string.demo_two))), null)
            }
        }
    }

    fun go(target: Target) {
        ticket = ticket?.takeIf { target == Target.Pairing(it.first) }
        state.value = Ui(target)
    }

    fun disconnect() {
        store.credential = null
        go(Target.Setup)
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
        try {
            source.events { report() }.collect { event ->
                when (event) {
                    is Event.Online -> {
                        state.update {
                            it.copy(
                                online = true,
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
                        messages.emit(R.string.revoked)
                        disconnect()
                    }

                    is Event.Message -> receive(event.message)
                }
            }
        } finally {
            reports.cancel()
            patience.cancel()
            state.update { it.copy(online = false) }
            this@Model.source = null
        }
    }

    private fun report() = state.value.presentation.report() ?: ClientMessage.State("idle", "")

    private suspend fun receive(message: ServerMessage) {
        if (message is ServerMessage.Error) {
            messages.emit(if (message.code == "disabled") R.string.locked else R.string.rejected)
        }
        state.update {
            it.copy(
                presentation = it.presentation.receive(message),
                name = (message as? ServerMessage.Status)?.name ?: it.name,
            )
        }
    }

    // Remote control

    fun command(command: String, playlist: String? = null) {
        val now = state.value
        val status = now.presentation.status
        when {
            !now.online -> messages.tryEmit(R.string.not_connected)
            status != null && !(if (playlist != null) status.choose else status.control) ->
                messages.tryEmit(R.string.locked)

            source?.send(ClientMessage.Command(command, playlist)) != true ->
                messages.tryEmit(R.string.not_connected)
        }
    }

    fun toggle() {
        val now = state.value.presentation
        when {
            now.stage is Stage.Live ->
                state.update { it.copy(presentation = it.presentation.copy(frozen = !now.frozen)) }

            now.status?.mode == "playing" -> command("pause")
            now.status?.mode == "paused" -> command("resume")
        }
    }

    fun skip(command: String) {
        val now = state.value.presentation
        if (now.stage is Stage.Slide && now.status?.temporary != true) command(command)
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
