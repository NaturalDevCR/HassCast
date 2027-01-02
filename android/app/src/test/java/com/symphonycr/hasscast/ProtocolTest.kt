package com.symphonycr.hasscast

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class ProtocolTest {
    private val samples = Json.parseToJsonElement(File(System.getProperty("protocol")!!).readText()).jsonObject

    @Test
    fun everyServerMessageIsUnderstood() {
        for ((kind, sample) in samples.getValue("server").jsonObject) {
            val message = decode(sample.toString())
            val back = wire.encodeToString(ServerMessage.serializer(), message!!)
            assertEquals(kind, sample.jsonObject.keys, keys(back) + defaults(sample.jsonObject, back))
        }
    }

    @Test
    fun videosTravelInsideTheirPicture() {
        val show = decode(samples.getValue("server").jsonObject.getValue("show").toString()) as ServerMessage.Show
        val video = show.image.video!!
        assertEquals("/tv/video/a/original?v=r1", video.sources.first())
        assertEquals(3.5, video.position, 0.0)
        assertTrue(video.loop && !video.sound && !video.live)
        assertNull(show.next!!.video)
    }

    /** Values equal to their default are not written back. */
    private fun defaults(sample: JsonObject, back: String) =
        sample.filterValues { it.toString() in setOf("false", "[]", "null") }.keys - keys(back)

    private fun keys(text: String) = Json.parseToJsonElement(text).jsonObject.keys

    @Test
    fun clientMessagesMatchTheServer() {
        val sample = samples.getValue("client").jsonObject
        val show = "http://192.168.1.2:8786/show/x.jpg"
        val messages = mapOf(
            "auth" to ClientMessage.Auth(1, "tv:x", "hex", "idle", "", mapOf("h264" to 2160, "hevc10" to 2160), "1.2.0", "es"),
            "health" to ClientMessage.Health(6_000_000_000, 16_000_000_000, 0),
            "state" to ClientMessage.State("playing", show, problem = true),
            "command" to ClientMessage.Command("play", "p"),
        )
        assertEquals(sample.keys, messages.keys)
        for ((kind, message) in messages) {
            assertEquals(sample[kind], Json.parseToJsonElement(encode(message)))
        }
    }

    @Test
    fun unknownMessagesAreSkipped() {
        assertNull(decode("""{"type":"future","x":1}"""))
        assertNull(decode("not json"))
        assertTrue(decode("""{"type":"stop","extra":1}""") is ServerMessage.Stop)
    }

    @Test
    fun proofMatchesPython() {
        // hmac.new(b"secret", b"nonce:tv:1", "sha256").hexdigest()
        assertEquals("e325e8bdc48a2cb9b891f4ffe527076da223937d1928943c09b3012a0604d62d", proof("secret", "nonce", "tv:1"))
    }

    @Test
    fun apiRange() {
        assertTrue(ApiRange(1, 3).supported)
        assertTrue(!ApiRange(2, 3).supported)
    }
}
