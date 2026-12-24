package dev.timetrack.app.focus

import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZonedDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class GreyWindowTest {
    private val utc = ZoneId.of("UTC")
    private fun at(h: Int, m: Int, day: Int = 14, zone: ZoneId = utc): ZonedDateTime =
        LocalDateTime.of(2026, 12, day, h, m).atZone(zone)
    private fun min(h: Int, m: Int = 0) = h * 60 + m

    private val night = GreyWindow.DEFAULT // 22:00–08:00

    @Test
    fun crossesMidnight() {
        assertTrue(night.inside(at(22, 0)))
        assertTrue(night.inside(at(23, 59)))
        assertTrue(night.inside(at(0, 0)))
        assertTrue(night.inside(at(7, 59)))
        assertFalse(night.inside(at(8, 0)))
        assertFalse(night.inside(at(12, 0)))
        assertFalse(night.inside(at(21, 59)))
    }

    @Test
    fun sameDayWindow() {
        val w = GreyWindow(min(13), min(14, 30))
        assertFalse(w.inside(min(12, 59)))
        assertTrue(w.inside(min(13)))
        assertTrue(w.inside(min(14, 29)))
        assertFalse(w.inside(min(14, 30)))
    }

    @Test
    fun equalStartAndEndIsEmpty() {
        val w = GreyWindow(min(9), min(9))
        assertTrue(w.empty)
        assertFalse(w.inside(min(9)))
        assertFalse(w.inside(min(3)))
        assertNull(w.nextTransition(at(10, 0)))
    }

    @Test
    fun nextTransitionOutsideIsTodaysStart() {
        assertEquals(at(22, 0), night.nextTransition(at(12, 0)))
    }

    @Test
    fun nextTransitionInsideBeforeMidnightIsTomorrowsEnd() {
        assertEquals(at(8, 0, day = 15), night.nextTransition(at(23, 0)))
    }

    @Test
    fun nextTransitionInsideAfterMidnightIsTodaysEnd() {
        assertEquals(at(8, 0), night.nextTransition(at(2, 0)))
    }

    @Test
    fun nextTransitionIsStrictlyAfterNow() {
        assertEquals(at(8, 0, day = 15), night.nextTransition(at(22, 0)))
        assertEquals(at(22, 0), night.nextTransition(at(8, 0)))
    }

    @Test
    fun nextTransitionAcrossDstKeepsLocalTime() {
        val berlin = ZoneId.of("Europe/Berlin")
        // clocks go back on 2026-10-25 at 03:00; the 08:00 end is still 08:00 local
        val now = LocalDateTime.of(2026, 10, 24, 23, 0).atZone(berlin)
        assertEquals(LocalDateTime.of(2026, 10, 25, 8, 0).atZone(berlin), night.nextTransition(now))
        // a start inside the spring-forward gap (02:30 on 2026-03-29) fires at 03:30
        val gap = GreyWindow(min(2, 30), min(6))
        val t = gap.nextTransition(LocalDateTime.of(2026, 3, 29, 1, 0).atZone(berlin))!!
        assertEquals(LocalDateTime.of(2026, 3, 29, 3, 30), t.toLocalDateTime())
    }

    @Test(expected = IllegalArgumentException::class)
    fun rejectsOutOfRangeMinutes() {
        GreyWindow(1440, 0)
    }

    // ---- applying

    private class FakeSettings(val m: MutableMap<String, String> = HashMap()) : SecureSettings {
        var fail = false
        override fun get(key: String) = m[key]
        override fun put(key: String, value: String) {
            if (fail) throw SecurityException("no permission")
            m[key] = value
        }
    }

    private class Mem : GreyMemory {
        override var applied = false
        override var prevEnabled: String? = null
        override var prevMode: String? = null
    }

    private val en = GreyApplier.ENABLED
    private val mode = GreyApplier.MODE

    @Test
    fun applyTwiceThenRestoreGivesTheOriginalValues() {
        val s = FakeSettings(mutableMapOf(en to "1", mode to "12")) // user had deuteranomaly correction on
        val m = Mem()
        GreyApplier.reconcile(true, s, m)
        assertEquals(mapOf(en to "1", mode to "0"), s.m)
        GreyApplier.reconcile(true, s, m) // alarm, boot and sync all call it
        GreyApplier.reconcile(true, s, m)
        GreyApplier.reconcile(false, s, m)
        assertEquals(mapOf(en to "1", mode to "12"), s.m)
        assertFalse(m.applied)
    }

    @Test
    fun absentValuesRestoreAsOff() {
        val s = FakeSettings()
        val m = Mem()
        GreyApplier.reconcile(true, s, m)
        assertTrue(m.applied)
        GreyApplier.reconcile(false, s, m)
        assertEquals("0", s.m[en])
        assertEquals("the absent mode is left as it is", "0", s.m[mode])
    }

    @Test
    fun outsideWithoutHavingAppliedTouchesNothing() {
        val s = FakeSettings(mutableMapOf(en to "1", mode to "11"))
        GreyApplier.reconcile(false, s, Mem())
        assertEquals(mapOf(en to "1", mode to "11"), s.m)
    }

    @Test
    fun failedWriteDoesNotRememberApplied() {
        val s = FakeSettings().apply { fail = true }
        val m = Mem()
        try {
            GreyApplier.reconcile(true, s, m)
        } catch (e: SecurityException) {
            // expected
        }
        assertFalse(m.applied)
        s.fail = false
        GreyApplier.reconcile(true, s, m)
        assertTrue(m.applied)
        assertEquals("1", s.m[en])
    }
}
