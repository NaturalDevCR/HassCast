package com.symphonycr.hasscast

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PresentationTest {
    private val a = Picture("a", "1", "/a")
    private val b = Picture("b", "1", "/b")

    @Test
    fun aPictureIsReportedOnlyOnceVisible() {
        var p = Presentation().receive(ServerMessage.Show("one", a, b))
        assertNull(p.report())
        p = p.drawn("one", true)
        assertEquals(ClientMessage.State("playing", "one"), p.report())
        p = p.receive(ServerMessage.Show("two", b, a))
        assertEquals(p, p.drawn("one", true))
        assertEquals(ClientMessage.State("error", "two"), p.drawn("two", false).report())
    }

    @Test
    fun videoTroubleIsReportedUntilTheNextElement() {
        val p = Presentation().receive(ServerMessage.Show("one", a, b)).drawn("one", true)
        assertEquals(p, p.troubled("old", true))
        val bad = p.troubled("one", true)
        assertEquals(ClientMessage.State("playing", "one", true), bad.report())
        assertEquals(p, bad.troubled("one", false))
        assertFalse(bad.receive(ServerMessage.Show("two", b, a)).problem)
    }

    @Test
    fun serverPauseKeepsThePictureAndAllowsAmbientMode() {
        val p = Presentation().receive(ServerMessage.Show("one", a, b)).drawn("one", true)
        assertTrue(p.active)
        val paused = p.receive(ServerMessage.Status("Sala", "paused"))
        assertTrue(paused.paused)
        assertFalse(paused.active)
        // The picture is still confirmed while the server holds the time.
        assertEquals("playing", paused.report()?.state)
    }

    @Test
    fun countdownPausesLocally() {
        val p = Presentation().receive(ServerMessage.Countdown("live", "/x")).drawn("live", true)
        assertEquals("playing", p.report()?.state)
        assertEquals("paused", p.copy(frozen = true).report()?.state)
        assertFalse(p.copy(frozen = true).receive(ServerMessage.Show("one", a, null)).frozen)
    }

    @Test
    fun stopAndRevokeClearTheStage() {
        for (end in listOf(ServerMessage.Stop, ServerMessage.Revoked)) {
            val p = Presentation().receive(ServerMessage.Show("one", a, b)).receive(end)
            assertEquals(Stage.Blank, p.stage)
            assertEquals(ClientMessage.State("idle", ""), p.report())
            assertFalse(p.active)
        }
    }
}
