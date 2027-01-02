package com.symphonycr.hasscast

import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.take
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import kotlin.time.Duration.Companion.milliseconds

class SourceTest {
    private val web = MockWebServer()
    private val client = OkHttpClient()
    private val got = LinkedBlockingQueue<String>()
    private val idle = ClientMessage.State("idle", "")

    @Before
    fun start() = web.start()

    @After
    fun stop() = web.close()

    private fun base(server: MockWebServer = web) = server.url("/").toString().trimEnd('/')

    private fun socket(api: String = """{"min":1,"max":1}""", answer: (WebSocket, String) -> Unit) =
        MockResponse.Builder().webSocketUpgrade(
            object : WebSocketListener() {
                override fun onOpen(webSocket: WebSocket, response: Response) {
                    webSocket.send("""{"type":"challenge","nonce":"n1","api":$api}""")
                }

                override fun onMessage(webSocket: WebSocket, text: String) {
                    got.add(text)
                    answer(webSocket, text)
                }

                override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                    webSocket.close(1000, null)
                }
            },
        ).build()

    private val welcome = """{"type":"welcome","session":"s1","name":"Sala"}"""

    private fun source(base: String = base(), find: suspend () -> List<String> = { emptyList() }) =
        LiveSource(client, Credential(base, "tv:1", "secret"), find, unit = 1.milliseconds)

    @Test
    fun addresses() {
        assertEquals("http://192.168.1.10:8786", address(" 192.168.1.10 "))
        assertEquals("http://192.168.1.10:9000", address("http://192.168.1.10:9000/"))
        assertEquals("http://homeassistant.local:8786", address("homeassistant.local"))
        assertEquals("http://10.0.0.2:80", address("10.0.0.2:80"))
        for (bad in listOf("", "https://x", "a b", "user@host", "host/path", "host:99999")) assertNull(address(bad))
    }

    @Test
    fun helloDistinguishesServers() = runBlocking {
        val house = House(client)
        for ((body, expected) in listOf(
            """{"app":"hasscast","api":{"min":1,"max":1}}""" to Readiness.Ready,
            """{"app":"hasscast","api":{"min":2,"max":3}}""" to Readiness.Outdated,
            """{"app":"other","api":{"min":1,"max":1}}""" to Readiness.Missing,
            "<html>" to Readiness.Missing,
        )) {
            web.enqueue(MockResponse(body = body))
            assertEquals(expected, house.hello(base()))
        }
        web.enqueue(MockResponse(code = 404))
        assertEquals(Readiness.Missing, house.hello(base()))
    }

    @Test
    fun pairing() = runBlocking {
        val house = House(client)
        web.enqueue(MockResponse(body = """{"id":"abc","code":"012345","expires_in":300}"""))
        val ticket = house.ask(base(), "Box \"1\"")
        assertEquals("012345", ticket.code)
        assertEquals("""{"model":"Box \"1\""}""", web.takeRequest().body?.utf8())
        web.enqueue(MockResponse(body = """{"status":"pending"}"""))
        assertEquals(House.Poll.Pending, house.poll(base(), ticket))
        web.enqueue(MockResponse(body = """{"status":"approved","screen":"tv:1","secret":"s"}"""))
        assertEquals(House.Poll.Approved(Credential(base(), "tv:1", "s")), house.poll(base(), ticket))
        web.enqueue(MockResponse(code = 404))
        assertEquals(House.Poll.Expired, house.poll(base(), ticket))
        web.enqueue(MockResponse(code = 429))
        assertTrue(runCatching { house.ask(base(), "x") }.exceptionOrNull() is House.Busy)
    }

    @Test
    fun authenticatesAndSendsCommands() = runBlocking {
        web.enqueue(socket { ws, text -> if ("auth" in text) ws.send(welcome) else ws.send("""{"type":"stop"}""") })
        val source = source()
        withTimeout(5000) {
            source.events { ClientMessage.State("playing", "old") }.first {
                if (it is Event.Online) assertTrue(source.send(ClientMessage.Command("next")))
                it == Event.Message(ServerMessage.Stop)
            }
        }
        val auth = got.poll(1, TimeUnit.SECONDS)!!
        assertTrue(proof("secret", "n1", "tv:1") in auth && """"content":"old"""" in auth && "secret" !in auth)
        assertTrue(""""language":"en"""" in auth && """"version":"${BuildConfig.VERSION_NAME}"""" in auth)
        assertEquals("""{"type":"command","command":"next"}""", got.poll(1, TimeUnit.SECONDS))
    }

    @Test
    fun reconnectsAfterALostConnection() = runBlocking {
        repeat(2) {
            web.enqueue(
                socket { ws, _ ->
                    ws.send(welcome)
                    ws.close(1000, null)
                },
            )
        }
        web.enqueue(socket { ws, _ -> ws.send(welcome) })
        val events = withTimeout(5000) { source().events { idle }.take(5).toList() }
        val online = Event.Online("s1", base())
        assertEquals(listOf(online, Event.Offline, online, Event.Offline, online), events)
    }

    @Test
    fun aRejectedPairingEnds() = runBlocking {
        web.enqueue(socket { ws, _ -> ws.send("""{"type":"error","code":"auth","message":""}""") })
        assertEquals(listOf(Event.Rejected), withTimeout(5000) { source().events { idle }.toList() })
    }

    @Test
    fun anOutdatedServerIsReportedWithoutSendingCredentials() = runBlocking {
        web.enqueue(socket("""{"min":2,"max":2}""") { _, _ -> })
        assertEquals(Event.Incompatible, withTimeout(5000) { source().events { idle }.first() })
        assertTrue(got.isEmpty())
    }

    @Test
    fun followsHomeAssistantToANewAddress() = runBlocking {
        val closed = MockWebServer().apply { start() }
        val old = base(closed)
        closed.close()
        val stranger = MockWebServer().apply {
            start()
            repeat(9) {
                enqueue(socket { ws, _ -> ws.send("""{"type":"error","code":"auth","message":""}""").also { ws.close(1000, null) } })
            }
        }
        web.enqueue(socket { ws, _ -> ws.send(welcome) })
        val found = listOf(base(stranger), base())
        val event = withTimeout(8000) { source(old) { found }.events { idle }.first { it != Event.Offline } }
        assertEquals(Event.Online("s1", base()), event)
        stranger.close()
    }

    @Test
    fun demoFollowsTheRemote() = runBlocking {
        val demo = DemoSource(listOf("Uno", "Dos"), 1.milliseconds)
        val shows = mutableListOf<ServerMessage.Show>()
        var mode = ""
        val job = launch {
            demo.events { idle }.collect {
                val message = (it as? Event.Message)?.message
                if (message is ServerMessage.Show) shows += message
                if (message is ServerMessage.Status) mode = message.mode
            }
        }
        withTimeout(5000) {
            while (shows.size < 3) kotlinx.coroutines.delay(1)
            assertEquals(listOf("0", "1", "2"), shows.take(3).map { it.image.id })
            assertEquals(shows[0].next, shows[1].image)
            demo.send(ClientMessage.Command("pause"))
            while (mode != "paused") kotlinx.coroutines.delay(1)
            val count = shows.size
            kotlinx.coroutines.delay(50)
            assertEquals(count, shows.size)
            demo.send(ClientMessage.Command("play", "1"))
            while (shows.size == count) kotlinx.coroutines.delay(1)
            assertEquals("2", shows[count].image.id)
        }
        job.cancel()
    }
}
