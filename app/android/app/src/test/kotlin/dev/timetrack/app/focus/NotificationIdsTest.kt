package dev.timetrack.app.focus

import dev.timetrack.app.engine.DailyLimit
import dev.timetrack.app.engine.StaleCheck
import org.junit.Assert.assertEquals
import org.junit.Test

class NotificationIdsTest {
    @Test
    fun noTwoNotificationsShareAnId() {
        val ids = listOf(
            StaleCheck.NOTIFICATION_ID,
            DailyLimit.NOTIFICATION_ID,
            WatchService.NOTIFICATION_ID,
            Sessions.NOTE_SESSION,
            StressActions.NOTE_ID,
        )
        assertEquals(ids.size, ids.toSet().size)
    }
}
