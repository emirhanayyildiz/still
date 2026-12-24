package dev.timetrack.app.focus

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PauseRulesTest {
    private val ig = "com.instagram.android"
    private val me = "dev.timetrack.app"
    private val home = "com.sec.android.app.launcher"
    private val distracting = setOf(ig, "com.reddit.frontpage")
    private val min = 60_000L

    private fun tracker() = PauseTracker(me)
    private fun PauseTracker.fg(pkg: String, t: Long = 0, enabled: Boolean = true) =
        onForeground(pkg, t, enabled, distracting, launchers = setOf(home))

    @Test
    fun pausesOnlyDistractingApps() {
        val t = tracker()
        assertFalse(t.fg("com.whatsapp"))
        assertTrue(t.fg(ig))
        assertFalse(t.fg("org.wikipedia"))
        assertTrue(t.fg("com.reddit.frontpage"))
    }

    @Test
    fun windowsInsideTheSameAppDoNotPauseAgain() {
        val t = tracker()
        assertTrue(t.fg(ig, 0))
        assertFalse(t.fg(ig, 1 * min)) // a dialog or another activity of the same app
        assertFalse(t.fg(ig, 20 * min))
    }

    @Test
    fun ownAppShadeAndKeyboardDoNotCountAsLeaving() {
        val t = tracker()
        assertTrue(t.fg(ig))
        assertFalse(t.fg(me)) // the pause screen itself
        assertFalse(t.fg(ig))
        assertFalse(t.fg("com.android.systemui"))
        assertFalse(t.fg(ig))
        assertFalse(t.onForeground("com.samsung.ime", 0, true, distracting, passthrough = PauseRules.PASSTHROUGH + "com.samsung.ime"))
        assertFalse(t.fg(ig))
    }

    @Test
    fun ignoredPackagesNeverPauseEvenIfListed() {
        val t = PauseTracker(me)
        val all = setOf(me, home, "com.android.systemui")
        assertFalse(t.onForeground(me, 0, true, all, launchers = setOf(home)))
        assertFalse(t.onForeground(home, 0, true, all, launchers = setOf(home)))
        assertFalse(t.onForeground("com.android.systemui", 0, true, all, launchers = setOf(home)))
    }

    @Test
    fun leavingAndComingBackPausesAgain() {
        val t = tracker()
        assertTrue(t.fg(ig, 0))
        assertFalse(t.fg(home, 1000))
        assertTrue(t.fg(ig, 2000))
    }

    @Test
    fun aShortTripToAnotherAppIsTheSameVisit() {
        val t = tracker()
        assertTrue(t.fg(ig, 0))
        assertFalse(t.fg("com.android.chrome", 1000)) // a link opened in a browser tab
        assertFalse("back within 30 s: still the same visit", t.fg(ig, 20_000))
        assertFalse(t.fg("com.android.chrome", 21_000))
        assertTrue("away longer than 30 s: a fresh open", t.fg(ig, 52_000))
    }

    @Test
    fun shareSheetAndPermissionDialogsAreNotLeaving() {
        val t = tracker()
        assertTrue(t.fg(ig, 0))
        assertFalse(t.fg("com.android.intentresolver", 6 * min))
        assertFalse(t.fg(ig, 8 * min))
        assertFalse(t.fg("com.google.android.permissioncontroller", 9 * min))
        assertFalse(t.fg(ig, 10 * min))
    }

    @Test
    fun theHomeScreenEndsTheVisitAtOnce() {
        val t = tracker()
        assertTrue(t.fg(ig, 0))
        assertFalse(t.fg("com.android.chrome", 1000))
        assertFalse(t.fg(home, 2000))
        assertTrue(t.fg(ig, 3000))
    }

    @Test
    fun openAnywayCoolsDownForFiveMinutes() {
        val t = tracker()
        assertTrue(t.fg(ig, 0))
        t.allow(ig, 0)
        assertFalse(t.fg(home, 1 * min))
        assertFalse(t.fg(ig, 2 * min))
        assertFalse(t.fg(home, 3 * min))
        assertTrue("other distracting apps still pause", t.fg("com.reddit.frontpage", 3 * min))
        assertFalse(t.fg(ig, 5 * min - 1))
        assertFalse(t.fg(home, 5 * min))
        assertTrue(t.fg(ig, 5 * min))
    }

    @Test
    fun disabledNeverPausesButStillTracks() {
        val t = tracker()
        assertFalse(t.fg(ig, 0, enabled = false))
        // turned on while already in the app: no pause until it is opened again
        assertFalse(t.fg(ig, 1, enabled = true))
        assertFalse(t.fg(home, 2))
        assertTrue(t.fg(ig, 3))
    }

    @Test
    fun screenOffMakesTheNextShowAFreshOpen() {
        val t = tracker()
        assertTrue(t.fg(ig))
        t.reset()
        assertTrue(t.fg(ig))
    }

    // ---- opens count

    @Test
    fun weekendBypassSkipsOnlySaturdayAndSunday() {
        val z = java.time.ZoneOffset.UTC
        fun at(d: Int) = java.time.LocalDate.of(2026, 12, d).atTime(12, 0).toInstant(z).toEpochMilli() // 14 Dec 2026 is a Monday
        for (d in 14..18) assertTrue("weekday $d", PauseRules.active(true, true, at(d), z))
        assertFalse(PauseRules.active(true, true, at(19), z))
        assertFalse(PauseRules.active(true, true, at(20), z))
        assertTrue(PauseRules.active(true, false, at(19), z))
        assertFalse(PauseRules.active(false, false, at(14), z))
    }
}
