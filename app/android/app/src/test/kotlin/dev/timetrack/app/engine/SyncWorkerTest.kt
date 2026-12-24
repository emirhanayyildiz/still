package dev.timetrack.app.engine

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SyncWorkerTest {
    private val h = 3600_000L
    private val now = 1_800_000_000_000L

    private fun should(lastOk: Long?, pairedSince: Long = now - 100 * h, access: Boolean = true,
                       lastDay: String? = null, today: String = "2027-01-15") =
        StaleCheck.shouldNotify(lastOk, pairedSince, access, now, lastDay, today)

    @Test
    fun staleUploadNotifiesOncePerDay() {
        assertFalse("23 h", should(now - 23 * h))
        assertTrue("25 h", should(now - 25 * h))
        assertTrue("exactly 24 h", should(now - 24 * h))
        assertFalse("already today", should(now - 25 * h, lastDay = "2027-01-15"))
        assertTrue("next day", should(now - 49 * h, lastDay = "2027-01-14"))
        assertTrue("never synced, paired 25 h ago", should(null, pairedSince = now - 25 * h))
        assertFalse("never synced, paired 2 h ago", should(null, pairedSince = now - 2 * h))
        assertFalse("old sync but re-paired 2 h ago", should(now - 300 * h, pairedSince = now - 2 * h))
        assertTrue("usage access off, fresh sync", should(now - 1 * h, access = false))
        assertFalse("usage access off, already today", should(now - 1 * h, access = false, lastDay = "2027-01-15"))
        assertFalse("nothing to upload but sync ok 1 h ago", should(now - 1 * h))
    }

    @Test
    fun reasonPrefersUsageAccess() {
        assertTrue(StaleCheck.reason(false, "relay busy").contains("usage access"))
        assertTrue(StaleCheck.reason(true, "relay busy (429)").contains("relay busy"))
        assertTrue(StaleCheck.reason(true, null).isNotEmpty())
    }
}
