package dev.timetrack.app.focus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class StressStoreTest {
    @get:Rule
    val tmp = TemporaryFolder()

    private var now = 1_800_000_000_000L
    private fun store(f: File = File(tmp.root, "s.jsonl"), max: Int = StressStore.MAX) = StressStore(f, max) { now }

    @Test
    fun recordsWithContextThenSetsAndClearsACause() {
        val s = store()
        val ctx = LogContext("SHIP", 10, "com.x", 5, 90)
        val id = s.record(StressLevel.STRESSED) { ctx }
        var e = s.all().single()
        assertEquals(StressLevel.STRESSED, e.level)
        assertEquals(ctx, e.context)
        assertNull(e.cause)
        assertTrue(s.setCause(id, "deadline"))
        assertEquals("deadline", s.all().single().cause)
        assertTrue(s.setCause(id, null))
        assertNull(s.all().single().cause)
        assertTrue(s.setCause(id, "don't know"))
        assertEquals("don't know", s.all().single().cause)
        assertTrue(s.setCause(id, "nonsense"))
        e = s.all().single()
        assertNull(e.cause)
        assertFalse(s.setCause(999, "sleep"))
    }

    @Test
    fun aFailingContextStillLogsTheTap() {
        val s = store()
        s.record(StressLevel.CALM) { throw IllegalStateException("no usage access") }
        assertEquals(LogContext(), s.all().single().context)
    }

    @Test
    fun survivesARestartAndSkipsTornLines() {
        val f = File(tmp.root, "s.jsonl")
        val a = store(f)
        a.record(StressLevel.OK) { LogContext(scrolls = 2) }
        a.flush()
        f.appendText("{\"id\":5,\"t\n")
        val b = store(f)
        assertEquals(1, b.all().size)
        assertEquals(2, b.all().single().context.scrolls)
    }

    @Test
    fun capsTheHistoryKeepingTheNewest() {
        val s = store(max = 3)
        repeat(5) { now += 1000; s.record(StressLevel.OK) { LogContext() } }
        val all = s.all()
        assertEquals(3, all.size)
        assertEquals(now, all.last().timeMs)
        assertEquals(now - 2000, all.first().timeMs)
    }

    @Test
    fun idsStayUniqueInTheSameMillisecond() {
        val s = store()
        val a = s.record(StressLevel.OK) { LogContext() }
        val b = s.record(StressLevel.OK) { LogContext() }
        assertTrue(b > a)
    }

    @Test
    fun levelAndLineParsing() {
        assertEquals(StressLevel.CALM, StressLevel.of("calm"))
        assertNull(StressLevel.of("panic"))
        assertNull(StressStore.decode("not json"))
        assertNull(StressStore.decode("""{"id":1,"t":2,"level":"panic"}"""))
    }
}
