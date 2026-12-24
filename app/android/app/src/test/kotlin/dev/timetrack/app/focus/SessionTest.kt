package dev.timetrack.app.focus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SessionTest {
    private val min = 60_000L
    private val t0 = 1_000_000_000_000L

    @Test
    fun breakScalesWithTheBlock() {
        assertEquals(5, SessionRules.breakMinutes(25))
        assertEquals(8, SessionRules.breakMinutes(26))
        assertEquals(8, SessionRules.breakMinutes(50))
        assertEquals(10, SessionRules.breakMinutes(51))
        assertEquals(10, SessionRules.breakMinutes(90))
    }

    @Test
    fun startSetsTheBlockAndItsBreak() {
        val s = SessionRules.start(t0, 50, strict = false)
        assertEquals(t0 + 50 * min, s.endMs)
        assertEquals(t0 + 58 * min, s.breakUntil)
        assertEquals(Phase.FOCUS, s.phase(t0))
        assertEquals(Phase.FOCUS, s.phase(t0 + 50 * min - 1))
        assertEquals(Phase.BREAK, s.phase(t0 + 50 * min))
        assertEquals(Phase.IDLE, s.phase(t0 + 58 * min))
        assertEquals(Phase.IDLE, Session().phase(t0))
    }

    @Test(expected = IllegalArgumentException::class)
    fun startRefusesSillyLengths() {
        SessionRules.start(t0, 181, strict = false)
    }

    @Test
    fun advancePostsEachNoticeOnce() {
        val s = SessionRules.start(t0, 25, strict = false)
        val (a, none) = SessionRules.advance(s, t0 + 10 * min)
        assertTrue(none.isEmpty())
        assertEquals(s, a)
        val (b, atEnd) = SessionRules.advance(a, t0 + 25 * min + 1000)
        assertEquals(listOf(SessionEffect.BREAK_STARTED, SessionEffect.SUMMARY), atEnd)
        assertTrue(b.needsNote)
        assertTrue(SessionRules.advance(b, t0 + 26 * min).second.isEmpty())
        val (c, back) = SessionRules.advance(b, t0 + 30 * min)
        assertEquals(listOf(SessionEffect.BACK_TO_WORK), back)
        assertTrue(SessionRules.advance(c, t0 + 31 * min).second.isEmpty())
    }

    @Test
    fun aLateWakeUpSkipsStaleNotices() {
        val s = SessionRules.start(t0, 25, strict = false)
        // phone off through the end and the whole break: only the question remains
        val (a, fx) = SessionRules.advance(s, t0 + 3 * 60 * min)
        assertTrue(fx.isEmpty())
        assertTrue(a.needsNote)
        assertTrue(a.backNotified)
        // woke up inside the break: the break notice, still within the summary window
        val (_, mid) = SessionRules.advance(s, t0 + 28 * min)
        assertEquals(listOf(SessionEffect.BREAK_STARTED, SessionEffect.SUMMARY), mid)
        // just after the break: back to work, no break notice
        val (_, after) = SessionRules.advance(s, t0 + 31 * min)
        assertEquals(listOf(SessionEffect.SUMMARY, SessionEffect.BACK_TO_WORK), after)
    }

    @Test
    fun stoppingEarlyBreaksByMinutesFocused() {
        val s = SessionRules.start(t0, 90, strict = true)
        val stopped = SessionRules.stop(s, t0 + 20 * min)
        assertEquals(t0 + 20 * min, stopped.endMs)
        assertEquals(t0 + 25 * min, stopped.breakUntil)
        assertEquals(Phase.BREAK, stopped.phase(t0 + 20 * min))
        assertEquals(SessionEffect.BREAK_STARTED, SessionRules.advance(stopped, t0 + 20 * min).second.first())
    }

    @Test
    fun aFalseStartStopsWithoutABreakOrQuestion() {
        val s = SessionRules.stop(SessionRules.start(t0, 50, strict = false), t0 + 2 * min)
        assertEquals(Phase.IDLE, s.phase(t0 + 2 * min))
        val (a, fx) = SessionRules.advance(s, t0 + 2 * min)
        assertTrue(fx.isEmpty())
        assertFalse(a.needsNote)
    }

    @Test
    fun stopDuringTheBreakEndsItQuietly() {
        val s = SessionRules.start(t0, 25, strict = false)
        val (inBreak, _) = SessionRules.advance(s, t0 + 26 * min)
        val ended = SessionRules.stop(inBreak, t0 + 27 * min)
        assertEquals(Phase.IDLE, ended.phase(t0 + 27 * min))
        assertTrue(SessionRules.advance(ended, t0 + 27 * min).second.isEmpty())
        assertTrue(ended.needsNote)
    }

    @Test
    fun extendAddsFiveMinutesOnceAndOnlyInTheBreak() {
        val s = SessionRules.start(t0, 50, strict = false)
        assertEquals(s, SessionRules.extend(s, t0 + min))
        val e1 = SessionRules.extend(s, t0 + 51 * min)
        assertEquals(t0 + 63 * min, e1.breakUntil)
        assertEquals(e1, SessionRules.extend(e1, t0 + 52 * min))
    }

    @Test
    fun strictAndTheLongerWaitOnlyWhileFocusing() {
        val s = SessionRules.start(t0, 25, strict = true)
        assertEquals(30, SessionRules.countdownS(s, t0))
        assertFalse(SessionRules.openAnyway(s, t0))
        assertTrue(SessionRules.wantsDnd(s, t0))
        val brk = t0 + 26 * min
        assertEquals(10, SessionRules.countdownS(s, brk))
        assertTrue(SessionRules.openAnyway(s, brk))
        assertFalse(SessionRules.wantsDnd(s, brk))
        assertEquals(10, SessionRules.countdownS(Session(), t0))
        assertFalse(SessionRules.setStrict(s, t0, false).strict)
        assertTrue(SessionRules.setStrict(s, brk, false).strict) // no effect outside the block
    }

    @Test
    fun nextAlarmIsTheNextEdge() {
        val s = SessionRules.start(t0, 25, strict = false)
        assertEquals(t0 + 25 * min, SessionRules.nextAlarm(s, t0))
        assertEquals(t0 + 30 * min, SessionRules.nextAlarm(s, t0 + 25 * min))
        assertNull(SessionRules.nextAlarm(s, t0 + 30 * min))
        assertNull(SessionRules.nextAlarm(Session(), t0))
    }

    @Test
    fun suggestionIsPhoneFree() {
        val s = SessionRules.start(t0, 25, strict = false)
        assertTrue(SessionRules.suggestion(s) in FocusModes.byId(s.mode).suggestions)
        assertEquals(SessionRules.suggestion(s), SessionRules.suggestion(s.copy(breakUntil = 1)))
    }
}

class SessionPauseTest {
    private val min = 60_000L
    private val t0 = 1_000_000_000_000L
    private val s0 = SessionRules.start(t0, 50, strict = true)

    @Test
    fun pauseFreezesFocusAndTurnsTheFocusRulesOff() {
        val p = SessionRules.pause(s0, t0 + 10 * min)
        assertEquals(Phase.PAUSED, p.phase(t0 + 30 * min))
        assertFalse(SessionRules.wantsDnd(p, t0 + 30 * min))
        assertEquals(PauseRules.COUNTDOWN_S, SessionRules.countdownS(p, t0 + 30 * min))
        assertTrue(SessionRules.openAnyway(p, t0 + 30 * min)) // strict only holds while focusing
        assertEquals(t0 + 25 * min, SessionRules.nextAlarm(p, t0 + 10 * min)) // only the 15 min limit
    }

    @Test
    fun resumeRestoresTheRemainingTime() {
        val p = SessionRules.pause(s0, t0 + 10 * min)
        val r = SessionRules.resume(p, t0 + 14 * min)
        assertEquals(Phase.FOCUS, r.phase(t0 + 14 * min))
        assertEquals(t0 + 54 * min, r.endMs) // 40 min were left, 4 paused
        assertEquals(t0 + 62 * min, r.breakUntil)
        assertEquals(4 * min, r.pausedMs)
        assertTrue(SessionRules.wantsDnd(r, t0 + 14 * min))
        assertEquals(t0 + 54 * min, SessionRules.nextAlarm(r, t0 + 14 * min))
    }

    @Test
    fun pauseOnlyWorksOnARunningBlock() {
        assertEquals(Session(), SessionRules.pause(Session(), t0))
        val inBreak = t0 + 52 * min
        assertEquals(s0, SessionRules.pause(s0, inBreak))
        assertEquals(s0, SessionRules.pause(s0, t0 + 60 * min))
        val p = SessionRules.pause(s0, t0 + 10 * min)
        assertEquals(p, SessionRules.pause(p, t0 + 12 * min)) // a second pause keeps the first moment
    }

    @Test
    fun resumeOfARunningBlockChangesNothing() {
        assertEquals(s0, SessionRules.resume(s0, t0 + 5 * min))
    }

    @Test
    fun theLimitEndsThePausedBlockOnceWithItsBreak() {
        val p = SessionRules.pause(s0, t0 + 20 * min)
        val (before, none) = SessionRules.advance(p, t0 + 20 * min + 15 * min - 1)
        assertEquals(p, before)
        assertTrue(none.isEmpty())
        val late = t0 + 36 * min
        val (ended, effects) = SessionRules.advance(p, late)
        assertEquals(t0 + 20 * min, ended.endMs) // ended when it was paused
        assertEquals(0L, ended.pausedAt)
        assertTrue(SessionEffect.PAUSE_ENDED in effects)
        assertTrue(SessionEffect.SUMMARY in effects)
        assertTrue(ended.needsNote)
        val (_, again) = SessionRules.advance(ended, late + min)
        assertTrue(again.none { it == SessionEffect.PAUSE_ENDED || it == SessionEffect.SUMMARY })
    }

    @Test
    fun resumeAfterTheLimitEndsInsteadOfResuming() {
        val p = SessionRules.pause(s0, t0 + 20 * min)
        val r = SessionRules.resume(p, t0 + 35 * min) // exactly 15 min: too late
        assertEquals(t0 + 20 * min, r.endMs)
        assertNotEquals(Phase.FOCUS, r.phase(t0 + 35 * min))
        val ok = SessionRules.resume(p, t0 + 35 * min - 1)
        assertEquals(Phase.FOCUS, ok.phase(t0 + 35 * min))
    }

    @Test
    fun resumeAfterARebootNeedsNoAlarm() {
        // prefs survive, the alarm does not: resuming from the stored times still works
        val p = SessionRules.pause(s0, t0 + 10 * min)
        val r = SessionRules.resume(p, t0 + 12 * min)
        assertEquals(t0 + 52 * min, r.endMs)
    }

    @Test
    fun aClockThatWentBackwardsCountsAsNoPause() {
        val p = SessionRules.pause(s0, t0 + 10 * min)
        val r = SessionRules.resume(p, t0 + 5 * min)
        assertEquals(s0.endMs, r.endMs)
        assertEquals(0L, r.pausedMs)
    }

    @Test
    fun pausedTimeIsNotFocusTimeWhenStopping() {
        val r = SessionRules.resume(SessionRules.pause(s0, t0 + 10 * min), t0 + 14 * min)
        // 16 min of real focus by t0 + 20 min (not 20): the 5 min break of a block up to 25
        val stopped = SessionRules.stop(r, t0 + 20 * min)
        assertEquals(t0 + 20 * min + 5 * min, stopped.breakUntil)
        val early = SessionRules.stop(SessionRules.resume(SessionRules.pause(s0, t0 + 3 * min), t0 + 8 * min), t0 + 9 * min)
        assertTrue(early.backNotified) // 4 min focused: a false start
    }

    @Test
    fun stoppingWhilePausedEndsAtThePauseAndStartsTheBreakNow() {
        val p = SessionRules.pause(s0, t0 + 10 * min)
        val st = SessionRules.stop(p, t0 + 12 * min)
        assertEquals(t0 + 10 * min, st.endMs)
        assertEquals(0L, st.pausedAt)
        assertEquals(Phase.BREAK, st.phase(t0 + 12 * min))
        assertEquals(t0 + 12 * min + 5 * min, st.breakUntil) // 10 min focused: a 5 min break
    }

    @Test
    fun undoStopBringsBackTheRemainingTime() {
        val stopped = SessionRules.stop(s0, t0 + 20 * min)
        val left = 30 * min
        val u = SessionRules.undoStop(stopped, left, t0 + 20 * min + 5_000)
        assertEquals(Phase.FOCUS, u.phase(t0 + 20 * min + 5_000))
        assertEquals(t0 + 20 * min + 5_000 + left, u.endMs)
        assertEquals(5_000L, u.pausedMs)
        assertEquals(0L, u.stoppedAt)
        assertFalse(u.breakNotified)
        // too late, never stopped, running block, nothing left
        assertEquals(stopped, SessionRules.undoStop(stopped, left, t0 + 20 * min + SessionRules.UNDO_MS + 1))
        assertEquals(s0, SessionRules.undoStop(s0, left, t0 + 5 * min))
        assertEquals(stopped, SessionRules.undoStop(stopped, 0, t0 + 20 * min + 1))
    }

    @Test
    fun startStoresModeAndGoalAndUsesItsBreak() {
        val s = SessionRules.start(t0, 45, strict = false, mode = "LEETCODE", goal = "  two\npointers ")
        assertEquals("LEETCODE", s.mode)
        assertEquals("two pointers", s.goal)
        assertEquals(t0 + 50 * min, s.breakUntil) // 45 min block + 5 min leetcode break
        val e = SessionRules.start(t0, 90, strict = true, mode = "EXAM")
        assertEquals(t0 + 102 * min, e.breakUntil)
        val stopped = SessionRules.stop(e, t0 + 60 * min)
        assertEquals(t0 + 72 * min, stopped.breakUntil) // 60 min focused: 10 + 2
    }

    @Test
    fun oldSessionsAndUnknownModesAreCustom() {
        assertEquals("CUSTOM", Session().mode)
        assertEquals("", Session().goal)
        assertEquals("CUSTOM", SessionRules.start(t0, 50, false, mode = "???").mode)
        assertEquals(t0 + 58 * min, SessionRules.start(t0, 50, false).breakUntil)
    }
}
