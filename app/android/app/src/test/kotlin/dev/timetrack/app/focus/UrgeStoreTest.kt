package dev.timetrack.app.focus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.util.concurrent.Executors

class UrgeStoreTest {
    @get:Rule
    val tmp = TemporaryFolder()

    private var now = 1_800_000_000_000L
    private fun store(f: File = File(tmp.root, "u.jsonl")) = UrgeStore(f) { now }

    @Test
    fun recordsThenFinishesAndTags() {
        val s = store()
        val id = s.record("com.instagram.android", "Instagram", 123L)
        var u = s.all().single()
        assertEquals(UrgeOutcome.LEFT, u.outcome)
        assertEquals(123L, u.session)
        s.finish(id, UrgeOutcome.CLOSED, 7)
        assertTrue(s.tag(id, "stress"))
        u = s.all().single()
        assertEquals(UrgeOutcome.CLOSED, u.outcome)
        assertEquals(7, u.seconds)
        assertEquals("stress", u.tag)
        assertTrue(u.held)
    }

    @Test
    fun tagCanBeClearedAndUnknownTagsAreIgnored() {
        val s = store()
        val id = s.record("p", "P", 0)
        s.tag(id, "bored")
        s.tag(id, "nonsense")
        assertNull(s.all().single().tag)
        assertFalse(s.tag(999, "stress"))
    }

    @Test
    fun survivesARestart() {
        val f = File(tmp.root, "u.jsonl")
        val a = store(f)
        val id = a.record("p", "Label, with \"quotes\"\nand a newline", 5)
        a.finish(id, UrgeOutcome.OPENED, 31)
        a.flush()
        val b = store(f)
        val u = b.all().single()
        assertEquals("Label, with \"quotes\"\nand a newline", u.label)
        assertEquals(UrgeOutcome.OPENED, u.outcome)
        assertEquals(31, u.seconds)
    }

    @Test
    fun idsStayUniqueInTheSameMillisecond() {
        val s = store()
        val ids = (1..5).map { s.record("p", "P", 0) }
        assertEquals(5, ids.toSet().size)
    }

    @Test
    fun dropsUrgesOlderThanNinetyDays() {
        val f = File(tmp.root, "u.jsonl")
        val a = store(f)
        a.record("p", "old", 0)
        now += 91L * 86_400_000
        a.record("p", "new", 0)
        assertEquals(listOf("new"), a.all().map { it.label })
        a.flush()
        assertEquals(listOf("new"), store(f).all().map { it.label })
    }

    @Test
    fun aTornLineLosesOnlyThatUrge() {
        val f = File(tmp.root, "u.jsonl")
        val a = store(f)
        a.record("p", "one", 0)
        a.record("p", "two", 0)
        a.flush()
        f.appendText("{\"id\":5,\"t\":\n")
        assertEquals(listOf("one", "two"), store(f).all().map { it.label })
    }

    @Test
    fun concurrentWritersLoseNothing() {
        val s = store()
        val pool = Executors.newFixedThreadPool(4)
        val futures = (1..40).map { pool.submit { s.record("p", "P", 0) } }
        futures.forEach { it.get() }
        pool.shutdown()
        assertEquals(40, s.all().size)
        s.flush()
        assertEquals(40, store().all().size)
    }

    @Test
    fun recordAppendsAndFinishRewrites() {
        val f = File(tmp.root, "u.jsonl")
        val s = store(f)
        val a = s.record("p", "one", 0)
        s.record("p", "two", 0)
        s.flush()
        assertEquals(2, f.readLines().size) // one line per urge, appended
        val before = f.readLines()[1]
        s.finish(a, UrgeOutcome.CLOSED, 4)
        s.flush()
        val lines = f.readLines()
        assertEquals(2, lines.size)
        assertTrue(lines[0].contains("\"closed\""))
        assertEquals(before, lines[1])
        assertFalse(File(f.path + ".tmp").exists())
    }

    @Test
    fun countSessionCountsHeldWithoutCopying() {
        val s = store()
        val a = s.record("p", "a", 7)
        val b = s.record("p", "b", 7)
        s.record("p", "c", 8)
        s.finish(a, UrgeOutcome.CLOSED, 3)
        s.finish(b, UrgeOutcome.OPENED, 40)
        assertEquals(2 to 1, s.countSession(7))
        assertEquals(0 to 0, s.countSession(99))
    }

    @Test
    fun recordsContextAndOldLinesWithoutItStillParse() {
        val s = store()
        val ctx = LogContext("DEEP", 4, "com.instagram.android", 7, 60)
        val id = s.record("com.instagram.android", "Instagram", 9L) { ctx }
        assertEquals(ctx, s.all().single().context)
        s.finish(id, UrgeOutcome.CLOSED, 3)
        assertEquals(ctx, s.all().single().context) // later rewrites keep it
        val old = UrgeStore.decode("""{"id":1,"t":2,"pkg":"p","label":"P","session":0,"outcome":"closed","secs":4}""")!!
        assertEquals(LogContext(), old.context)
        assertEquals(UrgeOutcome.CLOSED, old.outcome)
    }
}
