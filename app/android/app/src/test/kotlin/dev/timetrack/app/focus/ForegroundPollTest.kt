package dev.timetrack.app.focus

import dev.timetrack.app.engine.RawEvent
import org.junit.Assert.assertEquals
import org.junit.Test

class ForegroundPollTest {
    private fun resume(t: Long, pkg: String) = RawEvent(t, 1, pkg, "$pkg.Main")
    private fun pause(t: Long, pkg: String) = RawEvent(t, 2, pkg, "$pkg.Main")

    @Test
    fun reportsResumedAppsInOrder() {
        val p = ForegroundPoll(0)
        assertEquals(listOf("ig", "wa"), p.next(listOf(resume(20, "wa"), resume(10, "ig"), pause(15, "ig"))))
    }

    @Test
    fun aQuickTripBetweenPollsIsStillSeen() {
        val p = ForegroundPoll(0)
        assertEquals(listOf("ig", "chrome", "ig"), p.next(listOf(resume(1, "ig"), resume(2, "chrome"), resume(3, "ig"))))
    }

    @Test
    fun eachPollReadsOnlyNewEvents() {
        val p = ForegroundPoll(0)
        p.next(listOf(resume(10, "ig")))
        assertEquals(10L, p.sinceMs)
        // the same event comes back when the next query starts at sinceMs; it is not reported twice
        assertEquals(emptyList<String>(), p.next(listOf(resume(10, "ig"))))
        assertEquals(listOf("wa"), p.next(listOf(resume(10, "ig"), resume(12, "wa"))))
    }

    @Test
    fun eventsBeforeTheStartAreIgnored() {
        val p = ForegroundPoll(100)
        assertEquals(listOf("wa"), p.next(listOf(resume(50, "ig"), resume(150, "wa"))))
    }

    @Test
    fun repeatsOfTheSameAppCollapse() {
        val p = ForegroundPoll(0)
        assertEquals(listOf("ig"), p.next(listOf(resume(1, "ig"), resume(2, "ig"))))
    }

    @Test
    fun aNewEventAtTheSameTimeAsTheLastOneIsStillSeen() {
        val p = ForegroundPoll(0)
        assertEquals(listOf("ig"), p.next(listOf(resume(10, "ig"))))
        // the next query starts at 10 and returns the old event plus a new one with the same stamp
        assertEquals(listOf("wa"), p.next(listOf(resume(10, "ig"), resume(10, "wa"))))
        assertEquals(emptyList<String>(), p.next(listOf(resume(10, "ig"), resume(10, "wa"))))
    }
}
