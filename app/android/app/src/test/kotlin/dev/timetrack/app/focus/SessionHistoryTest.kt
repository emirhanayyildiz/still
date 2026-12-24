package dev.timetrack.app.focus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SessionHistoryTest {
    private val day = 86_400_000L
    private val now = 1_800_000_000_000L
    private fun r(mode: String, min: Int, ago: Long, goal: String = "") = FinishedSession(now - ago, mode, goal, min)

    @Test
    fun weekSumsMinutesPerModeNewestWeekOnly() {
        val h = listOf(r("SHIP", 50, day), r("SHIP", 30, 2 * day), r("EXAM", 90, 3 * day), r("STUDY", 50, 8 * day))
        assertEquals(mapOf("SHIP" to 80, "EXAM" to 90), SessionHistory.weekByMode(h, now))
    }

    @Test
    fun recordDedupesByStartAndCaps() {
        var h = SessionHistory.record(emptyList(), r("SHIP", 20, day))
        h = SessionHistory.record(h, r("SHIP", 50, day)) // same start: replaced (undo then stop again)
        assertEquals(1, h.size)
        assertEquals(50, h[0].minutes)
        for (i in 1..400) h = SessionHistory.record(h, r("SHIP", 10, day - i))
        assertEquals(SessionHistory.MAX, h.size)
        assertEquals(day - 101, now - h.last().startMs)
    }

    @Test
    fun falseStartsAreNotKept() {
        val s = SessionRules.start(now - 60 * 60_000L, 50, false, "SHIP", "x").copy(endMs = now - 58 * 60_000L)
        assertEquals(null, SessionHistory.finished(s))
        val ok = SessionRules.start(now - 60 * 60_000L, 50, false, "SHIP", "x")
        val f = SessionHistory.finished(ok)!!
        assertEquals(50, f.minutes)
        assertEquals("x", f.goal)
        val paused = ok.copy(pausedMs = 10 * 60_000L)
        assertEquals(40, SessionHistory.finished(paused)!!.minutes)
    }

    @Test
    fun jsonRoundTripSurvivesJunk() {
        val h = listOf(r("SHIP", 50, day, "a \"quoted\" goal"), r("EXAM", 90, 2 * day))
        assertEquals(h, SessionHistory.parse(SessionHistory.toJson(h)))
        assertTrue(SessionHistory.parse("not json").isEmpty())
        assertTrue(SessionHistory.parse(null).isEmpty())
    }
}
