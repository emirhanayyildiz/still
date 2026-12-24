package dev.timetrack.app.engine

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class EventsTest {
    @Test
    fun lineFormatMatchesProtocol() {
        assertEquals(
            "time=1730361000123 type=ACTIVITY_RESUMED package=com.instagram.android class=com.instagram.mainactivity.MainActivity",
            Events.line(1730361000123, "ACTIVITY_RESUMED", "com.instagram.android", "com.instagram.mainactivity.MainActivity"),
        )
        assertEquals(
            "time=5 type=SCREEN_INTERACTIVE package=android",
            Events.line(5, "SCREEN_INTERACTIVE", "android", null),
        )
        assertEquals(
            "time=5 type=ACTIVITY_PAUSED package=p class=c instanceId=9",
            Events.line(5, "ACTIVITY_PAUSED", "p", "c", "9"),
        )
    }

    @Test
    fun headerIsJson() {
        val h = JSONObject(Events.header("SM-S928B", 1730361000123, linkedMapOf("com.a" to 1700000000000L, "com.b" to null)))
        assertEquals(1, h.get("v"))
        assertEquals("SM-S928B", h.getString("device"))
        assertEquals(1730361000123, h.getLong("now_ms"))
        val installed = h.getJSONObject("installed")
        assertEquals(1700000000000L, installed.getLong("com.a"))
        assertTrue(installed.has("com.b") && installed.isNull("com.b"))
        assertTrue(!Events.header("d", 1, emptyMap()).contains('\n'))
    }

    @Test
    fun typesMatchOldCollector() {
        assertEquals(
            mapOf(
                1 to "ACTIVITY_RESUMED", 2 to "ACTIVITY_PAUSED", 23 to "ACTIVITY_STOPPED",
                12 to "NOTIFICATION_INTERRUPTION", 15 to "SCREEN_INTERACTIVE", 16 to "SCREEN_NON_INTERACTIVE",
                17 to "KEYGUARD_SHOWN", 18 to "KEYGUARD_HIDDEN", 26 to "DEVICE_SHUTDOWN", 27 to "DEVICE_STARTUP",
            ),
            Events.TYPES,
        )
    }

    private class FakeSource(val access: Boolean, val events: List<RawEvent>) : UsageSource {
        var queried = false
        override fun hasAccess() = access
        override fun events(fromMs: Long, toMs: Long): Sequence<RawEvent> {
            queried = true
            return events.asSequence().filter { it.ts in fromMs until toMs }
        }
    }

    private val sample = listOf(
        RawEvent(10, 1, "com.a", "com.a.Main"),
        RawEvent(11, 7, "com.a", null),          // USER_INTERACTION: not tracked
        RawEvent(12, 2, "com.a", "com.a.Main"),
        RawEvent(13, 15, "android", null),
    )

    @Test
    fun collectorWithoutAccessReturnsZero() {
        val src = FakeSource(false, sample)
        assertEquals(emptyList<String>(), Events.collect(src, 0, 100))
        assertTrue("must not query without access", !src.queried)
    }

    @Test
    fun collectKeepsTrackedTypesInRange() {
        assertEquals(
            listOf(
                "time=10 type=ACTIVITY_RESUMED package=com.a class=com.a.Main",
                "time=12 type=ACTIVITY_PAUSED package=com.a class=com.a.Main",
            ),
            Events.collect(FakeSource(true, sample), 0, 13),
        )
    }
}
