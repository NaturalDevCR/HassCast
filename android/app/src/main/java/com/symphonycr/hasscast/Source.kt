package com.symphonycr.hasscast

import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.buffer
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.emitAll
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.transformWhile
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import kotlin.time.Duration
import kotlin.time.Duration.Companion.seconds

sealed interface Event {
    data class Online(val session: String, val base: String, val time: Double = 0.0) : Event

    data object Offline : Event

    /** The server answers but this app or the server needs an update. */
    data object Incompatible : Event

    /** The pairing no longer exists. */
    data object Rejected : Event

    data class Message(val message: ServerMessage) : Event
}

/** Where orders come from: a HassCast server or the built-in demo. */
interface Source {
    fun events(report: () -> ClientMessage.State): Flow<Event>

    fun send(message: ClientMessage): Boolean
}

class LiveSource(
    private val client: OkHttpClient,
    private val credential: Credential,
    /** Home Assistant may have a new address. Ask after repeated failures. */
    private val find: suspend () -> List<String> = { emptyList() },
    /** Read on each connection. The HDMI input or the HDR setting may have changed. */
    private val decoders: () -> Map<String, Int> = { emptyMap() },
    private val language: () -> String = { "en" },
    private val unit: Duration = 1.seconds,
) : Source {
    @Volatile
    private var socket: WebSocket? = null

    override fun send(message: ClientMessage) = socket?.send(encode(message)) ?: false

    override fun events(report: () -> ClientMessage.State): Flow<Event> = flow {
        var base = credential.base
        var failures = 0
        var rejected = false
        while (!rejected) {
            var outdated = false
            val events = connect(base, report).transformWhile { message ->
                when {
                    message is ServerMessage.Welcome -> {
                        failures = 0
                        emit(Event.Online(message.session, base, message.time))
                    }

                    message is ServerMessage.Error && message.code == "version" -> {
                        outdated = true
                        emit(Event.Incompatible)
                    }

                    message is ServerMessage.Revoked || message is ServerMessage.Error && message.code == "auth" -> {
                        // Another HassCast found while searching does not know this screen.
                        rejected = base == credential.base
                        if (rejected) emit(Event.Rejected)
                        return@transformWhile false
                    }

                    else -> emit(Event.Message(message))
                }
                !outdated
            }
            emitAll(events)
            if (rejected) return@flow
            emit(Event.Offline)
            failures++
            delay(unit * if (outdated) 30 else (1 shl (failures - 1).coerceAtMost(5)).coerceAtMost(30))
            if (failures >= 3) {
                val options = (listOf(credential.base) + find()).distinct()
                base = options[(options.indexOf(base) + 1) % options.size]
            }
        }
    }

    private fun connect(base: String, report: () -> ClientMessage.State): Flow<ServerMessage> = callbackFlow {
        val listener = object : WebSocketListener() {
            override fun onMessage(webSocket: WebSocket, text: String) {
                val message = decode(text) ?: return
                if (message !is ServerMessage.Challenge) {
                    if (message is ServerMessage.Welcome) socket = webSocket
                    trySend(message)
                } else if (!message.api.supported) {
                    trySend(ServerMessage.Error("version"))
                    channel.close()
                } else {
                    val state = report()
                    val proof = proof(credential.secret, message.nonce, credential.screen)
                    webSocket.send(
                        encode(
                            ClientMessage.Auth(
                                API,
                                credential.screen,
                                proof,
                                state.state,
                                state.content,
                                decoders(),
                                BuildConfig.VERSION_NAME,
                                language(),
                            ),
                        ),
                    )
                }
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(1000, null)
                channel.close()
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                channel.close()
            }
        }
        val current = client.newWebSocket(Request.Builder().url("$base/tv/ws").build(), listener)
        awaitClose {
            if (socket === current) socket = null
            if (!current.close(1000, null)) current.cancel()
        }
    }.buffer(Channel.UNLIMITED)
}

/** A presentation stored in the app, for trying it without Home Assistant. */
class DemoSource(private val names: List<String>, private val unit: Duration = 1.seconds) : Source {
    private val commands = Channel<ClientMessage.Command>(Channel.UNLIMITED)

    private val orders = listOf(listOf(0, 1, 2), listOf(2, 0))
    private val transitions = listOf(Transition("fade", 1500), Transition("slide", 800))

    override fun send(message: ClientMessage) =
        message !is ClientMessage.Command || commands.trySend(message).isSuccess

    private fun picture(list: Int, position: Int) = orders[list].let {
        val n = it[position.mod(it.size)]
        Picture("$n", "1", "file:///android_asset/demo/$n.jpg")
    }

    override fun events(report: () -> ClientMessage.State): Flow<Event> = flow {
        var list = 0
        var position = 0
        var mode = "playing"
        var count = 0

        suspend fun tell(message: ServerMessage) = emit(Event.Message(message))

        suspend fun status() = tell(
            ServerMessage.Status(
                name = "Demo",
                mode = mode,
                playlist = "$list".takeIf { mode != "stopped" },
                playlists = names.mapIndexed { i, name -> Playlist("$i", name) },
                control = true,
                choose = true,
                assigned = true,
            ),
        )

        suspend fun show() =
            tell(
                ServerMessage.Show(
                    "demo-${count++}",
                    picture(list, position),
                    picture(list, position + 1),
                    transitions[list],
                ),
            )

        emit(Event.Online("", ""))
        status()
        show()
        while (true) {
            val command = if (mode == "playing") {
                withTimeoutOrNull(unit * SLIDE) { commands.receive() }
            } else {
                commands.receive()
            }
            when (command?.command) {
                null, "next" -> position++
                "previous" -> position--
                "pause" -> mode = "paused"
                "resume" -> mode = "playing"
                "stop" -> mode = "stopped"
                "play" -> {
                    mode = "playing"
                    position = 0
                    list = command.playlist?.toIntOrNull()?.coerceIn(orders.indices) ?: list
                }
            }
            if (mode == "stopped") position = 0
            status()
            when (command?.command) {
                "stop" -> tell(ServerMessage.Stop)
                null, "next", "previous", "play" -> if (mode != "stopped") show()
            }
        }
    }

    private companion object {
        const val SLIDE = 8
    }
}
