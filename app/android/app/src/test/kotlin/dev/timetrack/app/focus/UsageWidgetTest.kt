package dev.timetrack.app.focus

import dev.timetrack.app.engine.AppDay
import org.junit.Test
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull

class UsageWidgetTest {
    private val apps = listOf(AppDay("ig", 1800, 3), AppDay("notes", 600, 1), AppDay("x", 300, 1))

    @Test
    fun screen_time_is_all_apps_and_distracting_is_the_negative_scores() {
        val n = WidgetNumbers.of(apps, 20, mapOf("ig" to -1.0, "x" to -2.0, "notes" to 2.0), 140)
        assertEquals(2700L, n.screenS)
        assertEquals(2100L, n.distractingS)
        assertEquals(20, n.unlocks)
        assertEquals(140, n.swipes)
    }

    @Test
    fun distracting_is_unknown_until_scores_arrive() {
        assertNull(WidgetNumbers.of(apps, 5, null, 0).distractingS)
        assertEquals("–", WidgetNumbers.dash(null))
        assertEquals("45m", WidgetNumbers.dash(2700))
    }
}
