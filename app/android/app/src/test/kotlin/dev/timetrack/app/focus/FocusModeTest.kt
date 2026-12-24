package dev.timetrack.app.focus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FocusModeTest {
    @Test
    fun defaultsMatchTheTable() {
        val m = FocusModes.all.associateBy { it.id }
        assertEquals(listOf("SHIP", "LEETCODE", "EXAM", "STUDY", "CUSTOM"), FocusModes.all.map { it.id })
        assertEquals(50, m.getValue("SHIP").minutes)
        assertEquals(45, m.getValue("LEETCODE").minutes)
        assertEquals(90, m.getValue("EXAM").minutes)
        assertEquals(50, m.getValue("STUDY").minutes)
        assertEquals(50, m.getValue("CUSTOM").minutes)
        assertEquals(listOf("EXAM"), FocusModes.all.filter { it.strict }.map { it.id })
    }

    @Test
    fun unknownIdFallsBackToCustom() {
        assertEquals("CUSTOM", FocusModes.byId(null).id)
        assertEquals("CUSTOM", FocusModes.byId("nope").id)
        assertEquals("EXAM", FocusModes.byId("EXAM").id)
    }

    @Test
    fun everyModeHasTextAndASaneBreak() {
        for (m in FocusModes.all) {
            assertTrue(m.id, m.goalHint.isNotBlank())
            assertTrue(m.id, m.suggestions.isNotEmpty())
            assertTrue(m.id, m.breakMinutes(m.minutes) in 3..15)
        }
        assertEquals(5, FocusModes.byId("LEETCODE").breakMinutes(45))
        assertEquals(12, FocusModes.byId("EXAM").breakMinutes(90))
        assertEquals(8, FocusModes.byId("SHIP").breakMinutes(50))
    }

    @Test
    fun tagAndGoalCleaning() {
        assertEquals("SHIP", FocusModes.tag("SHIP", ""))
        assertEquals("SHIP · fix sync", FocusModes.tag("SHIP", "  fix sync "))
        assertEquals("a b", FocusModes.cleanGoal(" a\n b "))
        assertEquals(FocusModes.MAX_GOAL, FocusModes.cleanGoal("x".repeat(500)).length)
        assertFalse(FocusModes.cleanGoal(null).isNotEmpty())
    }
}
