package dev.timetrack.app.focus

import dev.timetrack.app.engine.RawEvent
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.ZoneId
import java.time.ZonedDateTime

class PhoneQuietTest {
    private val zone = ZoneId.of("Asia/Kolkata")
    private fun at(day: Int, h: Int, m: Int = 0) = ZonedDateTime.of(2026, 12, day, h, m, 0, 0, zone).toInstant().toEpochMilli()

    private val resumed = 1
    private val paused = 2
    private val stopped = 23
    private val screenOff = 16

    private val from = at(16, 20)
    private val to = at(17, 12)

    private fun use(start: Long, end: Long, pkg: String = "com.x", cls: String = "Main") =
        listOf(RawEvent(start, resumed, pkg, cls), RawEvent(end, paused, pkg, cls))

    @Test
    fun windowRunsFromEightLastEveningToNoonOrNow() {
        assertEquals(from to to, PhoneQuiet.window(at(17, 15), zone))
        assertEquals(from to at(17, 9, 30), PhoneQuiet.window(at(17, 9, 30), zone))
        assertEquals(from to to, PhoneQuiet.window(at(17, 23, 59), zone))
    }

    @Test
    fun beforeFourTheNightIsNotOverSoItIsUnknown() {
        assertNull(PhoneQuiet.window(at(17, 1), zone))
        assertNull(PhoneQuiet.window(at(17, 3, 59), zone))
        assertEquals(from to at(17, 4), PhoneQuiet.window(at(17, 4), zone))
    }

    @Test
    fun longestStretchWithNothingInFront() {
        val events = use(at(16, 21), at(16, 23)) + use(at(17, 6, 40), at(17, 7)) + use(at(17, 9), at(17, 9, 5))
        assertEquals(7 * 60 + 40, PhoneQuiet.longestMin(events, from, to))
    }

    @Test
    fun edgesOfTheWindowCountAndAnAppOpenedBeforeItIsSeen() {
        // in front from before 20:00 until 22:00, then nothing until noon
        assertEquals(14 * 60, PhoneQuiet.longestMin(use(at(16, 19), at(16, 22)), from, to))
        // only old events: the whole window was quiet
        assertEquals(16 * 60, PhoneQuiet.longestMin(use(at(16, 15), at(16, 16)), from, to))
        // still in front at the end of the window
        assertEquals(60, PhoneQuiet.longestMin(listOf(RawEvent(at(16, 21), resumed, "com.x", "Main")), from, to))
    }

    @Test
    fun screenOffEndsUseEvenWithoutAPause() {
        val events = listOf(RawEvent(at(16, 22), resumed, "com.x", "Main"), RawEvent(at(16, 23), screenOff, "android", null)) +
            use(at(17, 7), at(17, 11, 59))
        assertEquals(8 * 60, PhoneQuiet.longestMin(events, from, to))
    }

    @Test
    fun aLateStopOfTheOldScreenDoesNotEndTheNewOne() {
        val events = listOf(
            RawEvent(at(16, 20), resumed, "com.x", "Main"),
            RawEvent(at(16, 20, 1), paused, "com.x", "Main"),
            RawEvent(at(16, 20, 1), resumed, "com.x", "Main"),
            RawEvent(at(16, 20, 2), stopped, "com.x", "Main"),
            RawEvent(at(17, 11), paused, "com.x", "Main"),
        )
        assertEquals(60, PhoneQuiet.longestMin(events, from, to))
    }

    @Test
    fun noEventsIsUnknownNotAQuietNight() {
        assertNull(PhoneQuiet.longestMin(emptyList(), from, to))
        assertNull(PhoneQuiet.longestMin(use(at(17, 13), at(17, 14)), from, to))
    }
}
