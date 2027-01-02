package com.symphonycr.hasscast

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/** The HassCast television protocol, API 1. Samples live in tests/tv_protocol.json. */
const val API = 1

@Serializable
data class ApiRange(val min: Int, val max: Int) {
    val supported get() = API in min..max
}

/** Without a path, the screen stays black until the video starts. */
@Serializable
data class Picture(val id: String, val revision: String, val path: String, val video: Video? = null)

/** Sources come in order of preference. The first one that plays is used. */
@Serializable
data class Video(
    val sources: List<String>,
    val position: Double = 0.0,
    val duration: Double? = null,
    val loop: Boolean = false,
    val sound: Boolean = false,
    /** A stream that never ends. It always starts at the present. */
    val live: Boolean = false,
    val mime: String? = null,
)

/** The type stays as text, so a newer server cannot break this version. */
@Serializable
data class Transition(val type: String = "fade", val duration: Int = 800)

@Serializable
data class Playlist(val id: String, val name: String)

/** Text over the presentation. The style stays as text, like the type of a transition. */
@Serializable
data class Overlay(val style: String, val text: String = "", val position: String = "bottom", val zone: String? = null)

/** One element of a playlist and the seconds that it stays on screen. */
@Serializable
data class Element(val image: Picture, val seconds: Double)

@Serializable
sealed interface ServerMessage {
    @Serializable
    @SerialName("challenge")
    data class Challenge(val nonce: String, val api: ApiRange) : ServerMessage

    @Serializable
    @SerialName("welcome")
    data class Welcome(val session: String, val name: String, val time: Double = 0.0) : ServerMessage

    @Serializable
    @SerialName("show")
    data class Show(
        val content: String,
        val image: Picture,
        val next: Picture? = null,
        val transition: Transition = Transition(),
    ) : ServerMessage

    @Serializable
    @SerialName("countdown")
    data class Countdown(val content: String, val path: String) : ServerMessage

    @Serializable
    @SerialName("stop")
    data object Stop : ServerMessage

    @Serializable
    @SerialName("status")
    data class Status(
        val name: String,
        val mode: String,
        val playlist: String? = null,
        val playlists: List<Playlist> = emptyList(),
        val control: Boolean = false,
        val choose: Boolean = false,
        val assigned: Boolean = false,
        val automatic: Boolean = false,
        val held: Boolean = false,
        val temporary: Boolean = false,
        val countdown: Boolean = false,
        /** Degrees clockwise, for screens that hang upright. */
        val rotation: Int = 0,
        val volume: Int = 100,
        val overlay: Overlay? = null,
    ) : ServerMessage

    /** Shows the name of the screen, to tell several apart. */
    @Serializable
    @SerialName("identify")
    data class Identify(val seconds: Int) : ServerMessage

    /** The whole playlist, to repeat it when the server does not answer. */
    @Serializable
    @SerialName("playlist")
    data class Saved(val items: List<Element>, val transition: Transition = Transition()) : ServerMessage

    @Serializable
    @SerialName("revoked")
    data object Revoked : ServerMessage

    @Serializable
    @SerialName("error")
    data class Error(
        val code: String,
        val message: String = "",
        /** The language that this television asked for. Earlier servers only write in English. */
        val language: String? = null,
    ) : ServerMessage
}

@Serializable
sealed interface ClientMessage {
    @Serializable
    @SerialName("auth")
    data class Auth(
        val api: Int,
        val screen: String,
        val proof: String,
        val state: String,
        val content: String,
        val video: Map<String, Int>,
        val version: String,
        val language: String,
    ) : ClientMessage

    @Serializable
    @SerialName("state")
    data class State(val state: String, val content: String, val problem: Boolean = false) : ClientMessage

    /** Bytes of storage, and the heat from 0 to 6 as Android measures it. */
    @Serializable
    @SerialName("health")
    data class Health(val free: Long, val total: Long, val heat: Int?) : ClientMessage

    @Serializable
    @SerialName("command")
    data class Command(val command: String, val playlist: String? = null) : ClientMessage
}

val wire = Json {
    ignoreUnknownKeys = true
    explicitNulls = false
}

/** Messages added by newer servers are skipped. */
fun decode(text: String): ServerMessage? =
    try {
        wire.decodeFromString<ServerMessage>(text)
    } catch (_: SerializationException) {
        null
    } catch (_: IllegalArgumentException) {
        null
    }

fun encode(message: ClientMessage): String = wire.encodeToString(message)

/** The secret itself never travels after pairing. */
fun proof(secret: String, nonce: String, screen: String): String =
    Mac.getInstance("HmacSHA256").run {
        init(SecretKeySpec(secret.toByteArray(), "HmacSHA256"))
        doFinal("$nonce:$screen".toByteArray()).joinToString("") { "%02x".format(it) }
    }
