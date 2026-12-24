package dev.timetrack.app.focus

import dev.timetrack.app.engine.RawEvent
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class LogContextTest {
    private val now = 1_800_000_000_000L
    private val min = 60_000L

    @Test
    fun noSessionMeansNoModeAndNoMinutes() {
        val c = ContextFacts.of(Session(), now, "com.x", 12, 3_600)
        assertFalse(c.inSession)
        assertNull(c.mode)
        assertNull(c.minutesIn)
        assertEquals("com.x", c.app)
        assertEquals(12, c.scrolls)
        assertEquals(60, c.screenMin)
    }

    @Test
    fun runningBlockGivesModeAndMinutesInMinusPauses() {
        val s = Session(startMs = now - 30 * min, endMs = now + 20 * min, minutes = 50, mode = "SHIP", pausedMs = 5 * min)
        val c = ContextFacts.of(s, now, null, null, null)
        assertTrue(c.inSession)
        assertEquals("SHIP", c.mode)
        assertEquals(25, c.minutesIn)
        assertNull(c.screenMin)
        assertNull(c.scrolls)
    }

    @Test
    fun aBreakOrPausedBlockIsNotActive() {
        val brk = Session(startMs = now - 60 * min, endMs = now - 10 * min, minutes = 50, breakUntil = now + 5 * min)
        assertFalse(ContextFacts.of(brk, now, null, 0, 0).inSession)
        val paused = Session(startMs = now - 20 * min, endMs = now + 20 * min, minutes = 40, pausedAt = now - min)
        assertFalse(ContextFacts.of(paused, now, null, 0, 0).inSession)
    }

    @Test
    fun jsonRoundTripKeepsEveryField() {
        val c = LogContext("DEEP", 12, "com.reddit.frontpage", 40, 135)
        assertEquals(c, LogContext.fromJson(JSONObject(c.toJson().toString())))
    }

    @Test
    fun missingOrPartialJsonIsEmptyContext() {
        assertEquals(LogContext(), LogContext.fromJson(null))
        assertEquals(LogContext(), LogContext.fromJson(JSONObject("{}")))
        assertEquals(LogContext(scrolls = 3), LogContext.fromJson(JSONObject("""{"scrolls":3,"minIn":-1,"mode":""}""")))
    }

    @Test
    fun finishedBlockAndQuietFieldsRoundTrip() {
        val c = LogContext(screenMin = 5, blockMode = "SHIP", blockMin = 50, blockStartMs = now, quietMin = 410)
        assertEquals(c, LogContext.fromJson(JSONObject(c.toJson().toString())))
        assertEquals("SHIP", c.toMap()["blockMode"])
        assertEquals(50, c.toMap()["blockMin"])
        assertEquals(now, c.toMap()["blockStartMs"])
        assertEquals(410, c.toMap()["quietMin"])
    }

    @Test
    fun oldRecordsHaveNoBlockAndNoQuiet() {
        val old = LogContext.fromJson(JSONObject("""{"mode":"SHIP","minIn":10,"screenMin":90}"""))
        assertEquals(LogContext(mode = "SHIP", minutesIn = 10, screenMin = 90), old)
        assertNull(old.blockMode)
        assertNull(old.blockStartMs)
        assertNull(old.quietMin)
    }

    @Test
    fun attachAddsTheFinishedBlockToWhateverWasCaptured() {
        val base = LogContext(screenMin = 90)
        assertEquals(
            LogContext(screenMin = 90, blockMode = "SHIP", blockMin = 50, blockStartMs = now, quietMin = 0),
            BlockFacts.attach(base, "SHIP", 50, now, 0),
        )
        // the old call, with only a level, adds nothing
        assertEquals(base, BlockFacts.attach(base, null, null, null, null))
        // nonsense is left out; an unknown mode counts as CUSTOM, as for sessions
        assertEquals(base, BlockFacts.attach(base, " ", -1, 0L, null))
        assertEquals("CUSTOM", BlockFacts.attach(base, "NAP", null, null, null).blockMode)
    }

    @Test
    fun lastAppSkipsOwnAndIgnoredAndOldEvents() {
        val ev = listOf(
            RawEvent(now - 40 * min, 1, "com.old", null),
            RawEvent(now - 5 * min, 1, "com.notes", null),
            RawEvent(now - 3 * min, 2, "com.notes", null), // paused: not a resume
            RawEvent(now - 2 * min, 1, "com.launcher", null),
            RawEvent(now - 1 * min, 1, "dev.timetrack.app", null),
        )
        assertEquals("com.notes", ContextFacts.lastApp(ev, setOf("com.launcher"), "dev.timetrack.app", now, 30 * min))
        assertNull(ContextFacts.lastApp(ev.take(1), emptySet(), "dev.timetrack.app", now, 30 * min))
        assertNull(ContextFacts.lastApp(emptyList(), emptySet(), "x", now, 30 * min))
    }
}
