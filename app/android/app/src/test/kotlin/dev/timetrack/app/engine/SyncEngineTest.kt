package dev.timetrack.app.engine

import java.io.File
import java.io.IOException
import java.nio.file.Files
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class FakeRelay(val info: PairingInfo) : Relay {
    val up = sortedMapOf<Int, ByteArray>()
    val puts = ArrayList<Int>()
    val down = HashMap<String, Pair<ByteArray, String>>()
    var fail: IOException? = null
    var failAfterPuts = Int.MAX_VALUE
    var refreshes = 0

    private fun check() {
        fail?.let { throw it }
    }

    override fun putUp(seq: Int, blob: ByteArray) {
        check()
        if (puts.size >= failAfterPuts) throw IOException("relay went away")
        puts += seq
        up.putIfAbsent(seq, blob)
    }

    override fun getDown(name: String, etag: String?): Pair<ByteArray?, String?> {
        check()
        val d = down[name] ?: return null to null
        return if (d.second == etag) null to etag else d.first to d.second
    }

    override fun listUpSeqs(): List<Int> {
        check()
        return up.keys.toList()
    }

    override fun refresh() {
        check()
        refreshes++
    }

    val cmds = sortedMapOf<Long, ByteArray>()
    var listeners = 1

    override fun putCmd(seq: Long, blob: ByteArray): Int {
        check()
        cmds.putIfAbsent(seq, blob)
        return listeners
    }

    fun command(seq: Long): org.json.JSONObject =
        org.json.JSONObject(String(Crypto.openGz(info.key, Crypto.aad(info.mailboxId, "cmd", "$seq"), cmds.getValue(seq))))

    fun ack(through: Int, etag: String = "a$through") {
        down["ack"] = Crypto.sealGz(info.key, Crypto.aad(info.mailboxId, "down", "ack"),
            """{"through_seq": $through}""".toByteArray()) to etag
    }

    fun snapshot(json: String, etag: String) {
        down["snapshot"] = Crypto.sealGz(info.key, Crypto.aad(info.mailboxId, "down", "snapshot"), json.toByteArray()) to etag
    }

    fun opened(seq: Int): List<String> =
        String(Crypto.openGz(info.key, Crypto.aad(info.mailboxId, "up", "$seq"), up.getValue(seq))).trimEnd('\n').split('\n')
}

class SyncEngineTest {
    private val dir: File = Files.createTempDirectory("eng").toFile()
    private val info = PairingInfo("https://r.example", "ab".repeat(16), "T".repeat(43), ByteArray(32) { 3 })
    private val store = MemoryPairingStore().also { it.save(info) }
    private val buffer = Buffer(File(dir, "buf"))
    private val state = MemoryEngineState()
    private var now = 1_800_000_000_000L
    private val relays = HashMap<String, FakeRelay>()
    private var toCollect = listOf<String>()
    private var access = true
    private val collected = ArrayList<Pair<Long, Long>>()
    private val installed = mapOf("com.instagram.android" to 1_700_000_000_000L, "com.reddit.frontpage" to null)

    private fun relay(p: PairingInfo = info) = relays.getOrPut(p.mailboxId) { FakeRelay(p) }

    private val engine = SyncEngine(
        store, buffer, { relay(it) },
        { from, to -> collected += from to to; toCollect.also { toCollect = emptyList() } },
        { installed }, state, { now }, dir,
        hasUsageAccess = { access }, sleep = { now += it },
    )

    @After
    fun cleanup() {
        dir.deleteRecursively()
    }

    private fun lines(from: Int, n: Int) = (from until from + n).map { "time=$it type=ACTIVITY_RESUMED package=p$it" }

    @Test
    fun firstRunBackfillsThirtyDays() {
        engine.runOnce()
        assertEquals(listOf(now - 30L * 24 * 3600 * 1000 to now), collected)
        assertEquals(now, state.lastCollectedMs)
        now += 1000
        engine.runOnce()
        assertEquals(now - 1000 to now, collected.last())
    }

    @Test
    fun withoutUsageAccessCollectionDoesNotAdvance() {
        access = false
        engine.runOnce()
        assertNull(state.lastCollectedMs)
        assertFalse(engine.status().usageAccess)
    }

    @Test
    fun uploadsBatchesInSeqOrderAndDecryptable() {
        toCollect = lines(0, 3)
        val s = engine.runOnce()
        assertEquals(listOf(1), relay().puts)
        val got = relay().opened(1)
        val h = JSONObject(got[0])
        assertEquals(1, h.get("v"))
        assertEquals(now, h.getLong("now_ms"))
        assertTrue(h.getJSONObject("installed").isNull("com.reddit.frontpage"))
        assertEquals(lines(0, 3), got.drop(1))
        toCollect = lines(3, 2)
        engine.runOnce()
        assertEquals(listOf(1, 2), relay().puts)
        assertEquals(lines(3, 2), relay().opened(2).drop(1))
        assertEquals(now, s.lastUploadMs)
        assertTrue(s.relayOk)
        assertNull(s.lastError)
        assertEquals(3, s.buffered)                      // not acked yet
    }

    @Test
    fun nothingPendingUploadsNothing() {
        engine.runOnce()
        engine.runOnce()
        assertEquals(emptyList<Int>(), relay().puts)
        assertEquals(1, state.nextSeq)
        assertEquals(now, state.lastSyncOkMs)
    }

    @Test
    fun prunesOnAck() {
        toCollect = lines(0, 3)
        engine.runOnce()
        relay().ack(1)
        val s = engine.runOnce()
        assertEquals(emptyList<Pair<Int, File>>(), buffer.unacked(0))
        assertEquals(1, s.lastAckSeq)
        assertEquals(now, s.lastAckMs)
        assertEquals(0, s.buffered)
    }

    @Test
    fun unackedSentBatchesAreResent() {
        buffer.append(lines(0, 4))
        buffer.takeBatch(1, 100)
        buffer.takeBatch(2, 1 shl 20)
        state.nextSeq = 3
        relay().ack(1)
        engine.runOnce()
        assertEquals(listOf(2), relay().puts)
        assertEquals(lines(2, 2), relay().opened(2).drop(1))
        assertEquals(listOf(2), buffer.unacked(0).map { it.first })
    }

    @Test
    fun confirmedBatchesAreNotPutAgain() {
        toCollect = lines(0, 2)
        engine.runOnce()
        engine.runOnce()
        engine.runOnce()
        assertEquals(listOf(1), relay().puts)
        assertEquals(1, state.lastPutSeq)
    }

    @Test
    fun ioErrorKeepsEverything() {
        buffer.append(lines(0, 2))
        buffer.takeBatch(1, 1 shl 20)
        state.nextSeq = 2
        toCollect = lines(2, 2)
        relay().fail = IOException("no network")
        val s = engine.runOnce()
        assertEquals(2, buffer.pendingCount())
        assertEquals(listOf(1), buffer.unacked(0).map { it.first })
        assertEquals("no network", s.lastError)
        assertFalse(s.relayOk)
        assertEquals(4, s.buffered)
        relay().fail = null
        val ok = engine.runOnce()
        assertNull(ok.lastError)
        assertEquals(listOf(1, 2), relay().puts)
    }

    @Test
    fun failedPutStopsTheRoundBeforeTheNextSeq() {
        buffer.append(lines(0, 6))
        buffer.takeBatch(1, 100)
        state.nextSeq = 2
        relay().failAfterPuts = 0
        engine.runOnce()
        assertEquals(emptyList<Int>(), relay().puts)
        assertEquals(listOf(1), buffer.unacked(0).map { it.first })   // nothing new taken after the failure
        relay().failAfterPuts = Int.MAX_VALUE
        engine.runOnce()
        assertEquals(listOf(1, 2), relay().puts)
    }

    @Test
    fun crashAfterTakeBatchDoesNotReuseSeq() {
        buffer.append(lines(0, 2))
        buffer.takeBatch(1, 1 shl 20)       // nextSeq was never bumped
        toCollect = lines(2, 1)
        engine.runOnce()
        assertEquals(listOf(1, 2), relay().puts)
        assertEquals(lines(2, 1), relay().opened(2).drop(1))
    }

    @Test
    fun repairRequeuesUnackedLines() {
        toCollect = lines(0, 3)
        engine.runOnce()
        toCollect = lines(3, 2)
        relay().fail = IOException("down")
        engine.runOnce()
        state.snapshotEtag = "old"
        File(dir, "snapshot.json").writeText("{}")
        val other = PairingInfo("https://r.example", "cd".repeat(16), "U".repeat(43), ByteArray(32) { 9 })
        engine.repair(other)
        assertEquals(other, store.load())
        assertEquals(emptyList<Pair<Int, File>>(), buffer.unacked(0))
        assertEquals(5, buffer.pendingCount())
        assertEquals(1, state.nextSeq)
        assertEquals(0, state.lastAckSeq)
        assertNull(state.snapshotEtag)
        assertFalse(File(dir, "snapshot.json").exists())
        engine.runOnce()
        assertEquals(listOf(1), relay(other).puts)
        assertEquals(lines(0, 5), relay(other).opened(1).drop(1))
    }

    @Test
    fun repairToSameMailboxKeepsSentBatches() {
        toCollect = lines(0, 3)
        engine.runOnce()
        engine.repair(info)
        assertEquals(listOf(1), buffer.unacked(0).map { it.first })
        assertEquals(2, state.nextSeq)
    }

    @Test
    fun reinstallLearnsNextSeqFromRelay() {
        relay().up[7] = byteArrayOf(1)
        relay().ack(5)
        state.seqChecked = false
        toCollect = lines(0, 1)
        engine.runOnce()
        assertEquals(listOf(8), relay().puts)
        assertEquals(9, state.nextSeq)
    }

    @Test
    fun snapshotWrittenDecrypted() {
        val json = """{"schema": 1, "generated_at": 1799999000000}"""
        relay().snapshot(json, "e1")
        val s = engine.runOnce()
        assertEquals(json, File(dir, "snapshot.json").readText())
        assertEquals("e1", state.snapshotEtag)
        assertEquals(1799999000000, s.snapshotMs)
        assertEquals(json, engine.snapshotJson())
        relay().down.remove("snapshot")
        relay().snapshot("""{"schema": 1, "generated_at": 1}""", "e1")   // same etag: not re-read
        engine.runOnce()
        assertEquals(json, File(dir, "snapshot.json").readText())
    }

    @Test
    fun unreadableAckIsAnErrorNotACrash() {
        relay().down["ack"] = byteArrayOf(1, 2, 3) to "x"
        val s = engine.runOnce()
        assertNotNull(s.lastError)
        assertFalse(s.relayOk)
    }

    @Test
    fun refreshAndWaitReturnsWhenSnapshotChanges() {
        val r = relay()
        r.snapshot("""{"schema": 1, "generated_at": 1}""", "e1")
        var polls = 0
        val waiting = SyncEngine(
            store, buffer, { relay(it) }, { _, _ -> emptyList() }, { installed }, state, { now }, dir,
            hasUsageAccess = { true },
            // the laptop answers the refresh on the third one-second poll
            sleep = { ms -> now += ms; if (++polls == 3) r.snapshot("""{"schema": 1, "generated_at": 2}""", "e2") },
        )
        val start = now
        val s = waiting.refreshAndWait(10_000)
        assertEquals(1, r.refreshes)
        assertEquals(2L, s.snapshotMs)
        assertEquals(start + 3000, now)
    }

    @Test
    fun refreshAndWaitReadsTheAckThatCameWithTheSnapshot() {
        val r = relay()
        var polls = 0
        val waiting = SyncEngine(
            store, buffer, { relay(it) }, { _, _ -> lines(0, 3) }, { installed }, state, { now }, dir,
            hasUsageAccess = { true },
            // the laptop ingests seq 1, acks it, then publishes the snapshot
            sleep = { ms ->
                now += ms
                if (++polls == 2) {
                    r.ack(1)
                    r.snapshot("""{"schema": 1, "generated_at": 5}""", "e5")
                }
            },
        )
        val s = waiting.refreshAndWait(10_000)
        assertEquals(listOf(1), r.puts)
        assertEquals(1, s.lastAckSeq)
        assertEquals(now, s.lastAckMs)
        assertEquals(0, s.buffered)
        assertEquals(emptyList<Pair<Int, File>>(), buffer.unacked(0))
    }

    @Test
    fun refreshAndWaitGivesUpAtTimeout() {
        val start = now
        val s = engine.refreshAndWait(10_000)
        assertEquals(1, relay().refreshes)
        assertTrue(now - start in 10_000..11_000)
        assertNull(s.snapshotMs)
    }

    @Test
    fun notPairedDoesNothing() {
        store.clear()
        toCollect = lines(0, 1)
        val s = engine.runOnce()
        assertFalse(s.paired)
        assertTrue(relays.isEmpty())
    }

    @Test
    fun largeBacklogIsSplitIntoSeqs() {
        val rnd = java.util.Random(1)
        val abc = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
        toCollect = (0 until 60_000).map { i -> "time=$i type=ACTIVITY_RESUMED package=p class=" + String(CharArray(40) { abc[rnd.nextInt(abc.length)] }) }
        val all = toCollect
        engine.runOnce()
        assertTrue(relay().puts.size > 1)
        assertTrue(relay().up.values.all { it.size <= MAX_BLOB_BYTES })
        assertEquals(all, relay().puts.flatMap { relay().opened(it).drop(1) })
    }

    /**
     * now_ms tells the laptop how far the events are complete: it closes an app still open at the
     * end of a batch at now_ms. Only the newest batch reaches the collection time; an earlier piece
     * of a split backlog stops at its last event (else an app open there is counted until today).
     */
    @Test
    fun onlyTheNewestBatchIsStampedWithTheCollectionTime() {
        val rnd = java.util.Random(2)
        val abc = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
        toCollect = (0 until 60_000).map { i -> "time=$i type=ACTIVITY_RESUMED package=p class=" + String(CharArray(40) { abc[rnd.nextInt(abc.length)] }) }
        engine.runOnce()
        val seqs = relay().puts
        assertTrue(seqs.size > 1)
        for (seq in seqs.dropLast(1)) {
            val got = relay().opened(seq)
            val lastTime = got.last().substringAfter("time=").substringBefore(' ').toLong()
            assertEquals(lastTime, JSONObject(got[0]).getLong("now_ms"))
        }
        assertEquals(now, JSONObject(relay().opened(seqs.last())[0]).getLong("now_ms"))
    }

    @Test
    fun resentOlderBatchIsStampedWithItsLastEvent() {
        state.lastCollectedMs = now - 5000
        buffer.append(lines(0, 4))
        buffer.takeBatch(1, 100)
        buffer.takeBatch(2, 1 shl 20)
        state.nextSeq = 3
        access = false                                   // nothing new: the collection time stays
        engine.runOnce()
        assertEquals(listOf(1, 2), relay().puts)
        assertEquals(1L, JSONObject(relay().opened(1)[0]).getLong("now_ms"))
        assertEquals(now - 5000, JSONObject(relay().opened(2)[0]).getLong("now_ms"))
    }

    /** S7: leaves a real sealed upload for tests/test_phone_app_interop.py to open and ingest. */
    @Test
    fun writesInteropUploadForPython() {
        val sample = listOf(
            "time=1800000000000 type=ACTIVITY_RESUMED package=com.instagram.android class=com.instagram.mainactivity.MainActivity",
            "time=1800000060000 type=ACTIVITY_PAUSED package=com.instagram.android class=com.instagram.mainactivity.MainActivity",
        )
        toCollect = sample
        engine.runOnce()
        val out = File("../../build/interop/upload.json")
        out.parentFile.mkdirs()
        out.writeText(JSONObject()
            .put("key_b64u", Crypto.b64u(info.key))
            .put("mailbox_id", info.mailboxId)
            .put("seq", 1)
            .put("blob_b64u", Crypto.b64u(relay().up.getValue(1)))
            .put("lines", org.json.JSONArray(sample))
            .toString())
    }

    @Test
    fun commandIsSealedForItsSlotAndSeqsAlwaysGoUp() {
        val r1 = engine.command("volume", mapOf("action" to "up"), 0)
        val r2 = engine.command("lock", emptyMap(), 0)      // same clock: seq must still go up
        assertEquals(1, r1.listeners)
        assertEquals(null, r1.error)
        val seqs = relay().cmds.keys.toList()
        assertEquals(listOf(now, now + 1), seqs)
        val c = relay().command(seqs[0])
        assertEquals(1, c.getInt("v"))
        assertEquals("volume", c.getString("cmd"))
        assertEquals("up", c.getJSONObject("args").getString("action"))
        assertEquals(now, c.getLong("sent_ms"))
        assertEquals("lock", relay().command(seqs[1]).getString("cmd"))
    }

    @Test
    fun commandToAnOfflineLaptopReturnsAtOnce() {
        relay().listeners = 0
        val before = now
        val r = engine.command("screen_off", emptyMap(), 10_000)
        assertEquals(0, r.listeners)
        assertEquals(before, now)                       // didn't sit waiting for a snapshot
    }

    @Test
    fun commandWaitsForTheLaptopsNewSnapshot() {
        relay().snapshot("""{"schema":1,"n":1}""", "e1")
        engine.runOnce()
        val start = now
        relay().snapshot("""{"schema":1,"n":2}""", "e2")
        engine.command("screen_off", emptyMap(), 10_000)
        assertTrue(engine.snapshotJson()!!.contains("\"n\":2"))
        assertTrue(now - start <= 2_000)
    }

    @Test
    fun commandReportsRelayErrors() {
        relay().fail = IOException("no network")
        assertEquals("no network", engine.command("lock", emptyMap(), 0).error)
    }

    @Test
    fun commandWithoutPairingSaysSo() {
        store.clear()
        assertEquals("not paired", engine.command("lock", emptyMap(), 0).error)
    }
}
