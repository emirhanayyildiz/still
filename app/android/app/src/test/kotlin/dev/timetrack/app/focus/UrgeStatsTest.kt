package dev.timetrack.app.focus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDateTime
import java.time.ZoneId

class UrgeStatsTest {
    private val zone = ZoneId.of("UTC")
    private fun at(day: Int, hour: Int, min: Int = 0): Long =
        LocalDateTime.of(2026, 12, day, hour, min).atZone(zone).toInstant().toEpochMilli()

    private var n = 0L
    private fun urge(t: Long, o: UrgeOutcome = UrgeOutcome.CLOSED, tag: String? = null, session: Long = 0) =
        Urge(++n, t, "p", "Instagram", session, o, 10, tag)

    private val now = at(15, 18)

    @Test
    fun countsTodayAndHeld() {
        val u = listOf(
            urge(at(15, 9)), urge(at(15, 10), UrgeOutcome.OPENED), urge(at(15, 11), UrgeOutcome.LEFT),
            urge(at(14, 23)),
        )
        val s = UrgeStats.summary(u, now, zone)
        assertEquals(3, s.today)
        assertEquals(2, s.todayHeld) // closed and left are held; only open-anyway is not
        assertEquals(4, s.week)
        assertEquals(3, s.weekHeld)
    }

    @Test
    fun sessionCountsOnlyThatSession() {
        val start = at(15, 14)
        val u = listOf(urge(at(15, 14, 5), session = start), urge(at(15, 14, 9), UrgeOutcome.OPENED, session = start), urge(at(15, 12)))
        val s = UrgeStats.summary(u, now, zone, sessionStart = start)
        assertEquals(2, s.session)
        assertEquals(1, s.sessionHeld)
        assertTrue(s.inSession)
        val idle = UrgeStats.summary(u, now, zone)
        assertEquals(0, idle.session)
        assertEquals(false, idle.inSession)
    }

    @Test
    fun weekAndPreviousWeekAreSplitOnDayStarts() {
        val u = listOf(
            urge(at(9, 0)), // first moment of the 7-day window (9..15)
            urge(at(8, 23, 59)), // last of the week before
            urge(at(2, 0)), // first of the week before
            urge(at(1, 23, 59)), // too old
        )
        val s = UrgeStats.summary(u, now, zone)
        assertEquals(1, s.week)
        assertEquals(2, s.prevWeek)
    }

    @Test
    fun byHourCountsTheWeek() {
        val u = listOf(urge(at(15, 15)), urge(at(14, 15, 30)), urge(at(13, 4)), urge(at(1, 4)))
        val s = UrgeStats.summary(u, now, zone)
        assertEquals(24, s.byHour.size)
        assertEquals(2, s.byHour[15])
        assertEquals(1, s.byHour[4])
        assertEquals(3, s.byHour.sum())
    }

    @Test
    fun dayStartHourShiftsTheDay() {
        // day starts at 4: 02:00 on the 15th still belongs to the 14th
        val u = listOf(urge(at(15, 2)), urge(at(15, 5)))
        val s = UrgeStats.summary(u, at(15, 18), zone, startHour = 4)
        assertEquals(1, s.today)
    }

    @Test
    fun tagSplitCountsUntaggedAndIgnoresUnknownTags() {
        val u = listOf(urge(at(15, 9), tag = "stress"), urge(at(15, 10), tag = "stress"), urge(at(15, 11), tag = "bored"), urge(at(15, 12)), urge(at(15, 13), tag = "weird"))
        val t = UrgeStats.summary(u, now, zone).tags
        assertEquals(2, t["stress"])
        assertEquals(1, t["bored"])
        assertEquals(0, t["habit"])
        assertEquals(2, t["untagged"])
    }

    @Test
    fun insightNamesTheBusiestTwoHoursAndTheMainTag() {
        val u = listOf(
            urge(at(15, 15), tag = "stress"), urge(at(14, 16), tag = "stress"), urge(at(13, 15), tag = "stress"),
            urge(at(12, 9), tag = "bored"),
        )
        assertEquals("most urges 3–5 pm, mostly stress", UrgeStats.summary(u, now, zone).insight)
    }

    @Test
    fun insightSkipsTheTagWhenNoneDominates() {
        val u = listOf(urge(at(15, 15), tag = "stress"), urge(at(14, 15), tag = "bored"), urge(at(13, 16)))
        assertEquals("most urges 3–5 pm", UrgeStats.summary(u, now, zone).insight)
    }

    @Test
    fun insightIsHonestWithLittleData() {
        assertEquals("no urges in the last 7 days", UrgeStats.summary(emptyList(), now, zone).insight)
        assertEquals("too few urges to see a pattern yet", UrgeStats.summary(listOf(urge(at(15, 9))), now, zone).insight)
    }

    @Test
    fun hourRangesReadNaturally() {
        assertEquals("3–5 pm", UrgeStats.hours(15, 17))
        assertEquals("11 am–1 pm", UrgeStats.hours(11, 13))
        assertEquals("11 pm–1 am", UrgeStats.hours(23, 1))
        assertEquals("12–2 am", UrgeStats.hours(0, 2))
    }

    @Test
    fun streakCountsDaysThatDroppedBelowTheDayBefore() {
        // 14th: 1, 13th: 2, 12th: 3, 11th: 1
        fun many(day: Int, k: Int) = (0 until k).map { urge(at(day, 8 + it)) }
        val u = many(11, 1) + many(12, 3) + many(13, 2) + many(14, 1)
        assertEquals(2, UrgeStats.streak(u, now, zone, 0))
    }

    @Test
    fun streakIsZeroWithoutDataOrWhenYesterdayRose() {
        assertEquals(0, UrgeStats.streak(emptyList(), now, zone, 0))
        val u = listOf(urge(at(13, 9)), urge(at(14, 9)), urge(at(14, 10)))
        assertEquals(0, UrgeStats.streak(u, now, zone, 0))
    }

    @Test
    fun sessionLineSaysUrgesAndHeld() {
        val s = 5L
        val u = listOf(urge(1, session = s), urge(2, UrgeOutcome.OPENED, session = s), urge(3, session = 9))
        assertEquals("urges 2 · held 1", UrgeStats.sessionLine(u, s))
        assertEquals("no urges", UrgeStats.sessionLine(u, 77))
        assertEquals("no urges", UrgeStats.sessionLine(u, 0))
    }

    @Test
    fun onlyOpeningAnywayIsNotHeld() {
        assertEquals(true, urge(1, UrgeOutcome.CLOSED).held)
        assertEquals(true, urge(1, UrgeOutcome.LEFT).held)
        assertEquals(false, urge(1, UrgeOutcome.OPENED).held)
        val u = listOf(urge(1, UrgeOutcome.LEFT, session = 5), urge(2, UrgeOutcome.OPENED, session = 5))
        assertEquals("urges 2 · held 1", UrgeStats.sessionLine(u, 5))
    }

    @Test
    fun outcomeAndTagParsingAreForgiving() {
        assertEquals(UrgeOutcome.CLOSED, UrgeOutcome.of("closed"))
        assertEquals(UrgeOutcome.LEFT, UrgeOutcome.of("nonsense"))
        assertEquals("stress", UrgeTags.clean(" Stress "))
        assertNull(UrgeTags.clean("x"))
        assertNull(UrgeTags.clean(null))
    }

    @Test
    fun summaryTextAddsUrgesToTheLaptopLine() {
        val u = listOf(urge(1, session = 5), urge(2, UrgeOutcome.OPENED, session = 5))
        assertEquals("laptop: 40 min productive · no slips · urges 2 · held 1", SessionSummary.withUrges("laptop: 40 min productive · no slips", u, 5))
        assertEquals("laptop: x · no urges", SessionSummary.withUrges("laptop: x", u, 6))
        assertEquals("urges 2 · held 1", SessionSummary.withUrges(null, u, 5))
        assertNull(SessionSummary.withUrges(null, u, 6))
    }
}
