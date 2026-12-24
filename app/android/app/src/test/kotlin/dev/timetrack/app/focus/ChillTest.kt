package dev.timetrack.app.focus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId
import java.time.ZonedDateTime

class ChillTest {
    private val min = 60_000L

    @Test
    fun activeUntilTheEndAndNotAfter() {
        assertTrue(Chill.active(untilMs = 10 * min, nowMs = 9 * min))
        assertFalse(Chill.active(untilMs = 10 * min, nowMs = 10 * min))
        assertFalse(Chill.active(untilMs = 0, nowMs = 5 * min)) // never started
    }

    @Test
    fun leftIsNeverNegative() {
        assertEquals(3 * min, Chill.left(untilMs = 10 * min, nowMs = 7 * min))
        assertEquals(0L, Chill.left(untilMs = 10 * min, nowMs = 12 * min))
    }

    @Test
    fun lengthIsKeptInRange() {
        assertEquals(5, Chill.clampMinutes(1))
        assertEquals(60, Chill.clampMinutes(60))
        assertEquals(240, Chill.clampMinutes(900))
    }

    @Test
    fun theWeekdayPauseScreenStaysOffWhileChilling() {
        val z = ZoneId.of("UTC")
        val wed = ZonedDateTime.of(2026, 12, 16, 12, 0, 0, 0, z).toInstant().toEpochMilli()
        assertTrue(PauseRules.active(true, false, wed, z))
        assertFalse(PauseRules.active(true, false, wed, z, chilling = true))
    }
}
