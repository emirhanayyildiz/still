package dev.timetrack.app.engine

import java.io.File
import java.nio.file.Files
import java.util.Random
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class BufferTest {
    private val dir: File = Files.createTempDirectory("buf").toFile()
    private val buf = Buffer(dir)

    @After
    fun cleanup() {
        dir.deleteRecursively()
    }

    private fun lines(from: Int, n: Int) = (from until from + n).map { "time=$it type=ACTIVITY_RESUMED package=p$it" }

    @Test
    fun appendTakeBatchPrune() {
        buf.append(lines(0, 5))
        assertEquals(5, buf.pendingCount())
        val f = buf.takeBatch(1, 4 * 1024 * 1024)!!
        assertEquals(lines(0, 5), f.readLines())
        assertEquals(0, buf.pendingCount())
        assertNull(buf.takeBatch(2, 1024))
        buf.prune(1)
        assertTrue(!f.exists())
        assertEquals(0, buf.pendingCount())
        assertEquals(emptyList<Pair<Int, File>>(), buf.unacked(0))
    }

    @Test
    fun takeBatchRespectsLimitButTakesAtLeastOneLine() {
        buf.append(lines(0, 10))
        val one = lines(0, 1)[0].toByteArray().size + 1
        assertEquals(3, buf.takeBatch(1, one * 3)!!.readLines().size)
        assertEquals(1, buf.takeBatch(2, 1)!!.readLines().size)
        assertEquals(6, buf.pendingCount())
        assertEquals(lines(4, 6), buf.takeBatch(3, 1 shl 20)!!.readLines())
    }

    @Test
    fun appendKeepsOrderAcrossCalls() {
        buf.append(lines(0, 2))
        buf.append(emptyList())
        buf.append(lines(2, 2))
        assertEquals(lines(0, 4), buf.takeBatch(1, 1 shl 20)!!.readLines())
    }

    @Test
    fun unackedSentBatchesListedInOrder() {
        buf.append(lines(0, 30))
        for (seq in listOf(1, 2, 3, 10)) buf.takeBatch(seq, 200)
        assertEquals(listOf(1, 2, 3, 10), buf.unacked(0).map { it.first })
        assertEquals(listOf(3, 10), buf.unacked(2).map { it.first })
        buf.prune(2)
        assertEquals(listOf(3, 10), buf.unacked(0).map { it.first })
        assertTrue(buf.unacked(0).all { it.second.exists() })
    }

    @Test
    fun requeueAllPutsSentFirst() {
        buf.append(lines(0, 6))
        buf.takeBatch(1, 100)
        buf.takeBatch(2, 100)
        buf.append(lines(6, 2))
        buf.requeueAll()
        assertEquals(emptyList<Pair<Int, File>>(), buf.unacked(0))
        assertEquals(8, buf.pendingCount())
        assertEquals(lines(0, 8), buf.takeBatch(1, 1 shl 20)!!.readLines())
    }

    @Test
    fun splitLastReturnsSecondHalfToFront() {
        buf.append(lines(0, 5))
        buf.takeBatch(1, 1 shl 20)
        buf.append(lines(5, 1))
        assertTrue(buf.splitLast(1))
        assertEquals(lines(0, 2), buf.unacked(0).single().second.readLines())
        assertEquals(lines(2, 4), buf.takeBatch(2, 1 shl 20)!!.readLines())
        buf.append(lines(9, 1))
        buf.takeBatch(3, 1 shl 20)
        assertTrue("a one-line batch cannot split", !buf.splitLast(3))
    }

    @Test
    fun noTempFilesLeftBehind() {
        buf.append(lines(0, 5))
        buf.takeBatch(1, 100)
        buf.requeueAll()
        assertTrue(dir.walk().none { it.name.endsWith(".tmp") })
    }

    @Test
    fun largeBacklogSplitsUnderOneMegabyte() {
        val rnd = Random(42)
        val alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
        fun junk(n: Int) = String(CharArray(n) { alphabet[rnd.nextInt(alphabet.length)] })
        val all = (0 until 200_000).map { "time=${1_700_000_000_000L + it * 997L} type=ACTIVITY_RESUMED package=com.${junk(8)} class=${junk(30)}" }
        buf.append(all)
        val key = ByteArray(32) { 1 }
        var seq = 1
        val seen = ArrayList<String>()
        var splits = 0
        while (true) {
            val blob = buf.takeBatchUnder(seq, MAX_PLAIN_BYTES, MAX_BLOB_BYTES) { f ->
                Crypto.sealGz(key, Crypto.aad("m", "up", "$seq"), f.readBytes())
            } ?: break
            splits += blob.splits
            assertTrue("blob ${blob.bytes.size} > 1 MiB", blob.bytes.size <= MAX_BLOB_BYTES)
            seen += String(Crypto.openGz(key, Crypto.aad("m", "up", "$seq"), blob.bytes)).trimEnd('\n').split('\n')
            seq++
        }
        assertTrue("the backlog should have needed a split", splits > 0)
        assertEquals(all, seen)
        assertEquals(0, buf.pendingCount())
    }
}
