package dev.timetrack.app.focus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PauseLineTest {
    private val min = 60_000L
    private val now = 1_000_000_000_000L
    private val work = WorkFacts("VS Code", now - 2 * min, streakS = 38 * 60, productiveTodayS = 3 * 3600)

    @Test
    fun recentWorkIsNamed() {
        assertEquals("you were in VS Code 2 min ago · 38 min focused", PauseLine.workLine(work, now, 0))
        assertEquals("VS Code was 2 min ago · 38 min focused", PauseLine.workLine(work, now, 1))
        assertEquals("38 min focused · VS Code is waiting (2 min ago)", PauseLine.workLine(work, now, 2))
        assertEquals(PauseLine.workLine(work, now, 0), PauseLine.workLine(work, now, 3))
    }

    @Test
    fun withoutAStreakTodaysTotalIsUsed() {
        val w = work.copy(streakS = 0, lastAtMs = now - 20_000)
        assertEquals("you were in VS Code just now · 3h 00m focused today", PauseLine.workLine(w, now, 0))
        assertEquals("VS Code is waiting (just now)", PauseLine.workLine(w.copy(productiveTodayS = 0), now, 2))
    }

    @Test
    fun oldOrMissingWorkSaysNothing() {
        assertNull(PauseLine.workLine(work.copy(lastAtMs = now - 30 * min), now, 0))
        assertNull(PauseLine.workLine(work.copy(lastAtMs = now + min), now, 0))
        assertNull(PauseLine.workLine(work.copy(lastLabel = null), now, 0))
        assertNull(PauseLine.workLine(null, now, 0))
        assertNull(PauseLine.text(Session(), null, now, 0))
    }

    @Test
    fun sessionLineCountsMinutesLeft() {
        val s = SessionRules.start(now - 27 * min, 50, strict = false)
        assertEquals("focus: 23 min left", PauseLine.sessionLine(s, now, 0))
        assertEquals("focus ends in 23 min", PauseLine.sessionLine(s, now, 2))
        assertEquals("focus: 1 min left", PauseLine.sessionLine(s, s.endMs - 1000, 0))
        assertEquals("break: 8 min left", PauseLine.sessionLine(s, s.endMs, 0))
        assertNull(PauseLine.sessionLine(s, s.breakUntil, 0))
    }

    @Test
    fun bothLinesSessionFirstAndTheyRotate() {
        val s = SessionRules.start(now - 27 * min, 50, strict = false)
        assertEquals("focus: 23 min left\nyou were in VS Code 2 min ago · 38 min focused", PauseLine.text(s, work, now, 0))
        assertNotEquals(PauseLine.text(s, work, now, 0), PauseLine.text(s, work, now, 1))
    }

    @Test
    fun readsTheSnapshotFieldsDefensively() {
        val json = """{"schema":1,"work":{"last_productive":{"label":"VS Code","at":$now},"streak_s":120,"productive_today_s":900},
            "focus":{"started":1,"until":2,"active":true,"productive_s":60,"distracted_s":5,"slips":1}}"""
        assertEquals(WorkFacts("VS Code", now, 120, 900), FocusFacts.work(json))
        assertEquals(LaptopFocus(1, 2, true, 60, 5, 1), FocusFacts.focus(json))
        assertNull(FocusFacts.work("""{"schema":1}"""))
        assertNull(FocusFacts.focus("""{"schema":1,"focus":null}"""))
        assertNull(FocusFacts.work("not json"))
        assertNull(FocusFacts.work(null))
        assertEquals(WorkFacts(null, null, 0, 0), FocusFacts.work("""{"work":{"last_productive":null}}"""))
    }

    @Test
    fun modeLineNamesTheModeAndGoalOnlyWhileFocusing() {
        val s = SessionRules.start(now - 5 * min, 50, strict = false, mode = "SHIP", goal = "fix sync")
        assertEquals("you're in SHIP: fix sync", PauseLine.modeLine(s, now))
        assertEquals("you're in SHIP", PauseLine.modeLine(s.copy(goal = ""), now))
        assertEquals("you're in SHIP: fix sync", PauseLine.modeLine(SessionRules.pause(s, now), now))
        assertNull(PauseLine.modeLine(s, now + 60 * min)) // on the break
        assertNull(PauseLine.modeLine(Session(), now))
        assertNull(PauseLine.modeLine(s.copy(mode = "CUSTOM", goal = ""), now)) // nothing to add
        assertEquals("you're in CUSTOM: mail", PauseLine.modeLine(s.copy(mode = "CUSTOM", goal = "mail"), now))
    }

    @Test
    fun textPutsTheModeLineFirst() {
        val s = SessionRules.start(now - 5 * min, 50, strict = false, mode = "EXAM", goal = "OS paper")
        assertEquals("you're in EXAM: OS paper\nfocus: 45 min left", PauseLine.text(s, null, now, 0))
    }
}

class SessionSummaryTest {
    private val t0 = 1_000_000_000_000L

    @Test
    fun summarisesTheMatchingLaptopSession() {
        val f = LaptopFocus(t0 + 3_000, t0 + 50 * 60_000, false, 42 * 60, 3 * 60, 1)
        assertEquals("laptop: 42 min productive · 3 min distracted · 1 slip", SessionSummary.text(f, t0))
        assertEquals("laptop: 42 min productive · no slips", SessionSummary.text(f.copy(distractedS = 20, slips = 0), t0))
        assertEquals("laptop: 0 min productive · 2 slips", SessionSummary.text(f.copy(productiveS = 0, distractedS = 0, slips = 2), t0))
    }

    @Test
    fun anotherSessionOrNoneSaysNothing() {
        assertNull(SessionSummary.text(LaptopFocus(t0 - 3_600_000, t0, false, 60, 0, 0), t0))
        assertNull(SessionSummary.text(null, t0))
    }
}
