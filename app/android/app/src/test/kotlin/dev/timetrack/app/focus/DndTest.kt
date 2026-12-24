package dev.timetrack.app.focus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class DndTest {
    private class Filter(var value: Int, val fail: Boolean = false) : InterruptionFilter {
        val writes = ArrayList<Int>()
        override fun get() = value
        override fun set(filter: Int) {
            if (fail) throw SecurityException("no access")
            writes.add(filter)
            value = filter
        }
    }

    private class Memory : DndMemory {
        override var applied = false
        override var prev: Int? = null
    }

    @Test
    fun switchesToPriorityAndBack() {
        val f = Filter(DndApplier.ALL)
        val m = Memory()
        DndApplier.reconcile(true, f, m)
        assertEquals(DndApplier.PRIORITY, f.value)
        assertTrue(m.applied)
        DndApplier.reconcile(false, f, m)
        assertEquals(DndApplier.ALL, f.value)
        assertFalse(m.applied)
        assertNull(m.prev)
    }

    @Test
    fun repeatedCallsNeverSaveOurOwnDnd() {
        val f = Filter(DndApplier.ALL)
        val m = Memory()
        repeat(3) { DndApplier.reconcile(true, f, m) }
        assertEquals(listOf(DndApplier.PRIORITY), f.writes)
        assertEquals(DndApplier.ALL, m.prev)
        repeat(3) { DndApplier.reconcile(false, f, m) }
        assertEquals(listOf(DndApplier.PRIORITY, DndApplier.ALL), f.writes)
    }

    @Test
    fun dndTheUserAlreadyHadIsLeftAlone() {
        val f = Filter(4) // alarms only
        val m = Memory()
        DndApplier.reconcile(true, f, m)
        DndApplier.reconcile(false, f, m)
        assertTrue(f.writes.isEmpty())
        assertEquals(4, f.value)
    }

    @Test
    fun aChangeTheUserMadeDuringTheSessionIsKept() {
        val f = Filter(DndApplier.ALL)
        val m = Memory()
        DndApplier.reconcile(true, f, m)
        f.value = 3 // they switched to total silence by hand
        DndApplier.reconcile(false, f, m)
        assertEquals(3, f.value)
        assertFalse(m.applied)
    }

    @Test
    fun withoutAccessNothingIsRemembered() {
        val f = Filter(DndApplier.ALL, fail = true)
        val m = Memory()
        try {
            DndApplier.reconcile(true, f, m)
        } catch (e: SecurityException) {
            // expected
        }
        assertFalse(m.applied)
        assertNull(m.prev)
    }
}
