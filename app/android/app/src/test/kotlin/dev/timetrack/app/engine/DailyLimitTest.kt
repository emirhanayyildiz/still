package dev.timetrack.app.engine

import java.time.LocalDateTime
import java.time.ZoneId
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class DailyLimitTest {
    private val zone = ZoneId.of("Asia/Kolkata")
    private fun ms(y: Int, mo: Int, d: Int, h: Int, mi: Int = 0) =
        LocalDateTime.of(y, mo, d, h, mi).atZone(zone).toInstant().toEpochMilli()

    private val now = ms(2026, 12, 14, 15, 30)
    private val scores = """[{"package": "ig", "label": "Instagram", "score": -2},
        {"package": "claude", "label": "Claude", "score": 2}, {"package": "wa", "label": "WhatsApp", "score": 0}]"""

    private fun snap(date: String = "2026-12-14", distracting: Long? = 2400, covered: Long? = ms(2026, 12, 14, 15),
                     apps: String? = scores, limits: String? = """{"distracting_s": 3600}"""): String =
        """{"schema": 1, "day_start_hour": 4, "phone_covered_until": ${covered ?: "null"},
            "today": {"date": "$date"${if (distracting != null) ", \"distracting_s\": $distracting" else ""}}
            ${if (apps != null) ", \"phone_apps\": $apps" else ""}${if (limits != null) ", \"limits\": $limits" else ""}}"""

    private val phone = listOf(AppDay("ig", 900, 3), AppDay("claude", 600, 1), AppDay("wa", 300, 2))
    private var askedFrom: Long? = null
    private fun distracting(json: String?): Long? =
        DailyLimit.distractingToday(SnapshotFacts.parse(json), now, zone) { askedFrom = it; phone }

    @Test
    fun todaysSnapshotPlusPhoneDistractingSinceItCovered() {
        assertEquals(2400L + 900, distracting(snap()))
        assertEquals(ms(2026, 12, 14, 15), askedFrom)
    }

    @Test
    fun aFractionalNegativeScoreIsDistractingAsOnThePauseScreen() {
        val apps = """[{"package": "ig", "label": "Instagram", "score": -0.5}]"""
        assertEquals(2400L + 900, distracting(snap(apps = apps)))
    }

    @Test
    fun withoutScoresOnlyTheLaptopNumberCounts() {
        assertEquals(2400L, distracting(snap(apps = null)))
    }

    @Test
    fun staleSnapshotMeansThePhoneAloneFromDayStart() {
        assertEquals(900L, distracting(snap(date = "2026-12-13")))
        assertEquals(ms(2026, 12, 14, 4), askedFrom)               // day_start_hour 4
        assertNull("no scores: can't tell", distracting(snap(date = "2026-12-13", apps = null)))
        assertNull("no snapshot: no scores", distracting(null))
    }

    @Test
    fun before4amIsStillYesterday() {
        val night = ms(2026, 12, 15, 2)
        assertEquals("2026-12-14", DailyLimit.logicalDay(night, zone, 4).toString())
        assertEquals(ms(2026, 12, 14, 4), DailyLimit.dayStartMs(night, zone, 4))
        assertEquals("2026-12-15", DailyLimit.logicalDay(night, zone, 0).toString())
    }

    @Test
    fun limitsParse() {
        assertEquals(3600L, SnapshotFacts.parse(snap())!!.limitS)
        assertEquals(DailyLimit.DEFAULT_LIMIT_S, SnapshotFacts.parse(snap(limits = null))!!.limitS)   // older laptop
        assertNull(SnapshotFacts.parse(snap(limits = """{"distracting_s": null}"""))!!.limitS)       // turned off
        assertEquals(2700L, SnapshotFacts.parse(snap(limits = """{"distracting_s": 2700}"""))!!.limitS)
        assertNull(SnapshotFacts.parse("not json"))
        assertEquals(mapOf("ig" to -2.0, "claude" to 2.0, "wa" to 0.0), SnapshotFacts.parse(snap())!!.scores)
    }

    @Test
    fun notifiesOncePerDayWhenCrossed() {
        assertFalse("under", DailyLimit.shouldNotify(3599, 3600, null, "2026-12-14"))
        assertTrue("at", DailyLimit.shouldNotify(3600, 3600, null, "2026-12-14"))
        assertTrue("over, notified yesterday", DailyLimit.shouldNotify(4000, 3600, "2026-12-13", "2026-12-14"))
        assertFalse("already today", DailyLimit.shouldNotify(9000, 3600, "2026-12-14", "2026-12-14"))
        assertFalse("unknown", DailyLimit.shouldNotify(null, 3600, null, "2026-12-14"))
        assertFalse("line off", DailyLimit.shouldNotify(9000, null, null, "2026-12-14"))
    }

    @Test
    fun stateRemembersTheDay() {
        val st = MemoryEngineState()
        assertNull(st.lastLimitNotifyDay)
        st.lastLimitNotifyDay = "2026-12-14"
        assertEquals("2026-12-14", st.lastLimitNotifyDay)
    }
}
