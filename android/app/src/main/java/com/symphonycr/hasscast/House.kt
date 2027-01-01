package com.symphonycr.hasscast

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

const val PORT = 8786

@Serializable
data class Credential(val base: String, val screen: String, val secret: String)

enum class Readiness { Ready, Outdated, Missing }

/** Accepts 192.168.1.10, 192.168.1.10:8786 or http://homeassistant.local. */
fun address(text: String): String? {
    val clean = text.trim().trimEnd('/')
    val bare = clean.removePrefix("http://")
    if (bare.isEmpty() || "://" in bare || bare.any { it in "/?#@ " }) return null
    val url = "http://$bare".toHttpUrlOrNull() ?: return null
    val port = if (bare.substringAfterLast(':', "").toIntOrNull() != null) url.port else PORT
    return "http://${url.host}:$port"
}

/** Pairing calls to one HassCast app on the local network. */
class House(client: OkHttpClient) {
    private val client = client.newBuilder()
        .connectTimeout(3, TimeUnit.SECONDS)
        .callTimeout(6, TimeUnit.SECONDS)
        .followRedirects(false)
        .build()

    @Serializable
    private data class Hello(val app: String, val api: ApiRange)

    @Serializable
    data class Ticket(val id: String, val code: String, @SerialName("expires_in") val seconds: Int)

    @Serializable
    private data class Model(val model: String)

    @Serializable
    private data class Answer(val status: String, val screen: String = "", val secret: String = "")

    sealed interface Poll {
        data object Pending : Poll
        data object Expired : Poll
        data class Approved(val credential: Credential) : Poll
    }

    class Busy : IOException()

    suspend fun hello(base: String): Readiness = try {
        val (code, body) = call(Request.Builder().url("$base/tv/hello").build())
        val hello = if (code == 200) wire.decodeFromString<Hello>(body) else null
        when {
            hello?.app != "hasscast" -> Readiness.Missing
            hello.api.supported -> Readiness.Ready
            else -> Readiness.Outdated
        }
    } catch (_: IOException) {
        Readiness.Missing
    } catch (_: SerializationException) {
        Readiness.Missing
    }

    suspend fun ask(base: String, model: String): Ticket {
        val body = wire.encodeToString(Model(model)).toRequestBody("application/json".toMediaType())
        val (code, text) = call(Request.Builder().url("$base/tv/pair").post(body).build())
        if (code == 429) throw Busy()
        if (code != 200) throw IOException("HTTP $code")
        return parse(text)
    }

    suspend fun poll(base: String, ticket: Ticket): Poll {
        val (code, text) = call(Request.Builder().url("$base/tv/pair/${ticket.id}").build())
        if (code == 404) return Poll.Expired
        if (code != 200) throw IOException("HTTP $code")
        val answer = parse<Answer>(text)
        return if (answer.status == "approved") {
            Poll.Approved(Credential(base, answer.screen, answer.secret))
        } else {
            Poll.Pending
        }
    }

    private inline fun <reified T> parse(text: String): T = try {
        wire.decodeFromString<T>(text)
    } catch (error: SerializationException) {
        throw IOException(error)
    }

    private suspend fun call(request: Request) = withContext(Dispatchers.IO) {
        client.newCall(request).execute().use { it.code to it.peekBody(65_536).string() }
    }
}
