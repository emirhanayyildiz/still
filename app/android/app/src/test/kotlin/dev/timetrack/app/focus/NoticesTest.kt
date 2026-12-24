package dev.timetrack.app.focus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The one session notification: what it says in each phase, and when it is left alone. */
class NoticesTest {
    private val min = 60_000L
    private val t0 = 1_800_000_000_000L
    private val block = SessionRules.start(t0, 50, false, "SHIP", "fix bug")
    private val idea = SessionRules.suggestion(block)

    /** Advance [s] to [now] and ask for the step, as reconcile does. */
    private fun step(s: Session, now: Long, shown: NoticeKind?, summary: String? = null, heldS: Long = 0): Pair<Session, NoticeStep> {
        val (after, effects) = SessionRules.advance(s, now)
        return after to SessionNotices.step(after, now, effects, shown, summary, heldS)
    }

    private fun posted(step: NoticeStep): Notice = (step as NoticeStep.Post).notice

    @Test
    fun titleIsModeAndGoal() {
        assertEquals("SHIP · fix bug", NoticeText.title("SHIP", "fix bug"))
        assertEquals("SHIP", NoticeText.title("SHIP", ""))
        assertEquals("Focus block", NoticeText.title(FocusModes.DEFAULT_ID, ""))
    }

    @Test
    fun focusAndPausedAreQuiet() {
        val focus = posted(step(block, t0 + min, null).second)
        assertEquals(Notice(NoticeKind.FOCUS, "SHIP · fix bug", "focus"), focus)
        val paused = posted(step(SessionRules.pause(block, t0 + min), t0 + 2 * min, NoticeKind.FOCUS).second)
        assertEquals(Notice(NoticeKind.PAUSED, "SHIP · fix bug", "paused"), paused)
    }

    @Test
    fun theBlockEndingTurnsItIntoALoudBreak() {
        val n = posted(step(block, block.endMs, NoticeKind.FOCUS).second)
        assertEquals(Notice(NoticeKind.BREAK, "SHIP · fix bug", "break: $idea", loud = true), n)
    }

    @Test
    fun theBreakSaysHowLongNotificationsWereHeld() {
        val n = posted(step(block, block.endMs, NoticeKind.FOCUS, heldS = 3000).second)
        assertEquals("break: $idea\nnotifications held for 50 min", n.more)
    }

    @Test
    fun aLaterCheckLeavesTheBreakAlone() {
        val (onBreak, _) = step(block, block.endMs, NoticeKind.FOCUS)
        assertEquals(NoticeStep.Keep, step(onBreak, block.endMs + min, NoticeKind.BREAK).second)
        assertEquals("swiped away stays away", NoticeStep.Keep, step(onBreak, block.endMs + min, null).second)
        val healed = posted(step(onBreak, block.endMs + min, NoticeKind.FOCUS).second)
        assertEquals(NoticeKind.BREAK to false, healed.kind to healed.loud)
    }

    @Test
    fun theBreakEndingPostsOneLoudDoneNoticeThatStays() {
        val (onBreak, _) = step(block, block.endMs, NoticeKind.FOCUS)
        val (over, end) = step(onBreak, onBreak.breakUntil, NoticeKind.BREAK)
        assertEquals(Notice(NoticeKind.DONE, "SHIP · fix bug", "break over", loud = true), posted(end))
        assertEquals(NoticeStep.Keep, step(over, over.breakUntil + 15 * min, NoticeKind.DONE).second)
        assertEquals(NoticeStep.Keep, step(over, over.breakUntil + 15 * min, null).second)
    }

    @Test
    fun aBreakEndFoundTooLateRemovesTheBreakNotice() {
        val (onBreak, _) = step(block, block.endMs, NoticeKind.FOCUS)
        assertEquals(NoticeStep.Cancel, step(onBreak, onBreak.breakUntil + 60 * min, NoticeKind.BREAK).second)
    }

    @Test
    fun aFalseStartRemovesTheFocusNotice() {
        val stopped = SessionRules.stop(block, t0 + min)
        assertEquals(NoticeStep.Cancel, step(stopped, t0 + min, NoticeKind.FOCUS).second)
    }

    @Test
    fun aPauseRunningOutIsSaidOnTheBreakItStarts() {
        val paused = SessionRules.pause(block, t0 + 20 * min)
        val n = posted(step(paused, t0 + 35 * min, NoticeKind.PAUSED).second)
        assertEquals(NoticeKind.BREAK to true, n.kind to n.loud)
        assertEquals("paused too long · break: $idea", n.text)
    }

    @Test
    fun aPauseRunningOutWithNoBreakIsDone() {
        val paused = SessionRules.pause(block, t0 + 2 * min)
        val n = posted(step(paused, t0 + 17 * min, NoticeKind.PAUSED).second)
        assertEquals(Notice(NoticeKind.DONE, "SHIP · fix bug", "ended: paused over 15 min", loud = true), n)
    }

    @Test
    fun theLaptopSummaryJoinsTheBreakWithoutReplacingIt() {
        val (onBreak, _) = step(block, block.endMs, NoticeKind.FOCUS)
        val now = block.endMs + min
        val n = SessionNotices.withSummary(onBreak, now, NoticeKind.BREAK, t0, "laptop: 42 min", 0)!!
        assertEquals(NoticeKind.BREAK to false, n.kind to n.loud)
        assertEquals("break: $idea\nlaptop: 42 min", n.more)
        assertNull("swiped away: wait for the done notice", SessionNotices.withSummary(onBreak, now, null, t0, "x", 0))
    }

    @Test
    fun theDoneNoticeCarriesTheSummaryWheneverItArrives() {
        val (onBreak, _) = step(block, block.endMs, NoticeKind.FOCUS)
        val (over, end) = step(onBreak, onBreak.breakUntil, NoticeKind.BREAK, summary = "laptop: 42 min")
        assertEquals("break over · laptop: 42 min", posted(end).text)
        val late = SessionNotices.withSummary(over, over.breakUntil + min, NoticeKind.DONE, t0, "laptop: 42 min", 0)
        assertEquals(Notice(NoticeKind.DONE, "SHIP · fix bug", "break over · laptop: 42 min"), late)
        assertNull("nothing up: a new notice would ring", SessionNotices.withSummary(over, over.breakUntil + min, null, t0, "x", 0))
    }

    @Test
    fun aSummaryNeverCoversARunningBlockOrSpeaksForAnOlderOne() {
        assertNull(SessionNotices.withSummary(block, t0 + min, NoticeKind.FOCUS, t0, "x", 0))
        val paused = SessionRules.pause(block, t0 + min)
        assertNull(SessionNotices.withSummary(paused, t0 + 2 * min, NoticeKind.PAUSED, t0, "x", 0))
        assertNull(SessionNotices.withSummary(block, block.breakUntil + min, NoticeKind.DONE, t0 - 60 * min, "x", 0))
    }

    @Test
    fun theOtherNoticesAreShortAndConcrete() {
        assertEquals("Watching apps", NoticeText.WATCHING)
        assertEquals("Past your 1h line", NoticeText.limitTitle(3600))
        assertEquals("1h 02m distracting today", NoticeText.limitText(3720))
        assertEquals("No sync for a day", NoticeText.staleTitle(usageAccess = true))
        assertEquals("Screen time is off", NoticeText.staleTitle(usageAccess = false))
        assertTrue(NoticeText.title("EXAM", "a".repeat(500)).length <= "EXAM · ".length + FocusModes.MAX_GOAL)
    }
}
