package dev.timetrack.app.engine

import org.junit.Assert.assertEquals
import org.junit.Test

class PhoneSinceTest {
    private val min = 60_000L
    private fun resume(t: Long, pkg: String) = RawEvent(t, 1, pkg, "$pkg.Main")
    private fun pause(t: Long, pkg: String) = RawEvent(t, 2, pkg, "$pkg.Main")
    private fun screenOff(t: Long) = RawEvent(t, 16, "android", null)

    @Test
    fun countsOnlyTimeAfterFrom() {
        // instagram open 10 min before `from` and 5 min after: only the 5 min count
        val got = PhoneSince.compute(listOf(resume(0, "ig"), pause(15 * min, "ig")), from = 10 * min, now = 60 * min, own = "me")
        assertEquals(listOf("ig" to 300L), got)
    }

    @Test
    fun anotherResumeOrScreenOffEndsTheApp() {
        val ev = listOf(resume(0, "ig"), resume(2 * min, "wa"), screenOff(5 * min), resume(6 * min, "ig"), pause(7 * min, "ig"))
        assertEquals(listOf("ig" to 180L, "wa" to 180L), PhoneSince.compute(ev, from = 0, now = 60 * min, own = "me"))
    }

    @Test
    fun stillOpenCountsUntilNowAndSkipsOwnAppAndShortBlips() {
        val ev = listOf(resume(0, "me"), resume(1 * min, "x"), resume(1 * min + 10_000, "ig"))
        assertEquals(listOf("ig" to 290L), PhoneSince.compute(ev, from = 0, now = 6 * min, own = "me"))
    }
}

class PhoneSinceScreensTest {
    private val min = 60_000L

    @Test
    fun movingBetweenPagesOfAnAppKeepsCounting() {
        // Android reports the old page "stopped" (23) after the new one has resumed
        val ev = listOf(
            RawEvent(0, 1, "ig", "ig.Feed"),
            RawEvent(1 * min, 2, "ig", "ig.Feed"), RawEvent(1 * min, 1, "ig", "ig.Reels"),
            RawEvent(1 * min + 500, 23, "ig", "ig.Feed"),
            RawEvent(9 * min, 2, "ig", "ig.Reels"),
        )
        assertEquals(listOf("ig" to 540L), PhoneSince.compute(ev, from = 0, now = 60 * min, own = "me"))
    }
}

class PhoneDayTest {
    private val min = 60_000L
    private val sec = 1_000L
    private fun resume(t: Long, pkg: String) = RawEvent(t, 1, pkg, "$pkg.Main")
    private fun pause(t: Long, pkg: String) = RawEvent(t, 2, pkg, "$pkg.Main")
    private fun unlock(t: Long) = RawEvent(t, 18, "android", null)

    @Test
    fun opensMergeShortGapsAndSplitOnOtherApps() {
        // the laptop's test: ig 5 min, 10 s gap, ig 5 min, reddit 2 min, ig 8 min → ig opened twice
        val ev = listOf(
            resume(0, "ig"), pause(5 * min, "ig"),
            resume(5 * min + 10 * sec, "ig"), resume(10 * min, "rd"),
            resume(12 * min, "ig"), pause(20 * min, "ig"),
        )
        val d = PhoneSince.day(ev, from = 0, now = 60 * min, own = "me")
        assertEquals(listOf(AppDay("ig", 1070, 2), AppDay("rd", 120, 1)), d.apps)
        assertEquals(3, d.opens)
    }

    @Test
    fun aLongGapIsANewOpen() {
        val ev = listOf(resume(0, "ig"), pause(1 * min, "ig"), resume(2 * min, "ig"), pause(3 * min, "ig"))
        assertEquals(2, PhoneSince.day(ev, 0, 60 * min, "me").apps.single().opens)
    }

    @Test
    fun ignoredAppsAreLeftOutAndDoNotSplitARun() {
        // home screen for 10 s between two Instagram stretches: one open, launcher time not counted
        val ev = listOf(resume(0, "ig"), resume(1 * min, "launcher"), resume(1 * min + 10 * sec, "ig"), pause(2 * min, "ig"))
        val d = PhoneSince.day(ev, 0, 60 * min, "me", ignored = setOf("launcher"))
        assertEquals(listOf(AppDay("ig", 110, 1)), d.apps)
        assertEquals(1, d.opens)
        assertEquals(listOf("ig" to 110L), PhoneSince.compute(ev, 0, 60 * min, "me", setOf("launcher")))
    }

    @Test
    fun shortAppsCountAsOpensButAreNotListed() {
        val ev = listOf(resume(0, "x"), resume(10 * sec, "ig"), pause(2 * min, "ig"))
        val d = PhoneSince.day(ev, 0, 60 * min, "me")
        assertEquals(listOf("ig"), d.apps.map { it.pkg })
        assertEquals(2, d.opens)
    }

    @Test
    fun unlocksAreKeyguardHiddenSinceFrom() {
        val ev = listOf(unlock(1 * min), unlock(20 * min), unlock(30 * min), unlock(70 * min))
        assertEquals(2, PhoneSince.day(ev, from = 10 * min, now = 60 * min, own = "me").unlocks)
    }

    @Test
    fun mapShapeForTheChannel() {
        val m = PhoneDay(listOf(AppDay("ig", 90, 2)), 3, 4).toMap()
        assertEquals(listOf(mapOf("package" to "ig", "seconds" to 90, "opens" to 2)), m["apps"])
        assertEquals(3, m["opens"])
        assertEquals(4, m["unlocks"])
    }

    @Test
    fun opensOfCountsTheOpenHappeningNow() {
        val ev = listOf(resume(0, "ig"), pause(2 * min, "ig"), resume(3 * min, "wa"), pause(4 * min, "wa"))
        // ig opened once before; the accessibility event for the second open came before its resume
        assertEquals(2, PhoneSince.opensOf(ev, from = 0, now = 10 * min, own = "me", ignored = emptySet(), pkg = "ig"))
    }

    @Test
    fun opensOfSeesALoggedCurrentOpenOnce() {
        val ev = listOf(resume(0, "ig"), pause(2 * min, "ig"), resume(5 * min, "ig"))
        assertEquals(2, PhoneSince.opensOf(ev, from = 0, now = 6 * min, own = "me", ignored = emptySet(), pkg = "ig"))
    }

    @Test
    fun opensOfMatchesTodayForAQuickTripHome() {
        // ig → launcher (ignored) → ig within 30 s is one run, as Today counts it
        val ev = listOf(resume(0, "ig"), resume(60_000, "home"), resume(70_000, "ig"))
        val ignored = setOf("home")
        assertEquals(1, PhoneSince.opensOf(ev, from = 0, now = 2 * min, own = "me", ignored = ignored, pkg = "ig"))
        assertEquals(1, PhoneSince.day(ev, 0, 2 * min, "me", ignored).apps.single { it.pkg == "ig" }.opens)
    }

    @Test
    fun opensOfIgnoresTimeBeforeFrom() {
        val ev = listOf(resume(0, "ig"), pause(1 * min, "ig"), resume(30 * min, "wa"))
        assertEquals(1, PhoneSince.opensOf(ev, from = 10 * min, now = 31 * min, own = "me", ignored = emptySet(), pkg = "ig"))
    }
}
