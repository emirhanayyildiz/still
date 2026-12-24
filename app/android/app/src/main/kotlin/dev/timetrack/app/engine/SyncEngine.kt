package dev.timetrack.app.engine

import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import org.json.JSONException
import org.json.JSONObject

/** What Setup and Status show; the `status` channel method returns [toMap]. */
data class Status(
    val paired: Boolean,
    val usageAccess: Boolean,
    val lastCollectedMs: Long?,
    val lastUploadMs: Long?,
    val lastAckSeq: Int,
    val lastAckMs: Long?,
    val buffered: Int,
    val snapshotMs: Long?,
    val lastSyncOkMs: Long?,
    val pairedSinceMs: Long?,
    val relayOk: Boolean,
    val lastError: String?,
) {
    fun toMap(): Map<String, Any?> = mapOf(
        "paired" to paired,
        "usageAccess" to usageAccess,
        "lastCollectedMs" to lastCollectedMs,
        "lastUploadMs" to lastUploadMs,
        "lastAckSeq" to lastAckSeq,
        "lastAckMs" to lastAckMs,
        "buffered" to buffered,
        "snapshotMs" to snapshotMs,
        "lastSyncOkMs" to lastSyncOkMs,
        "pairedSinceMs" to pairedSinceMs,
        "relayOk" to relayOk,
        "lastError" to lastError,
    )
}

/**
 * One sync round: collect → buffer → read the laptop's ack and prune → re-PUT unacked batches →
 * PUT new batches → fetch the snapshot. PUTs go strictly in seq order and the first failure ends
 * the round (S2): the laptop treats a late seq below one it has already seen as a duplicate.
 */
/** How a remote-control command went: laptops that heard it (0 = offline), or what failed. */
data class CommandResult(val listeners: Int, val error: String?) {
    fun toMap(): Map<String, Any?> = mapOf("listeners" to listeners, "error" to error)
}

class SyncEngine(
    private val store: PairingStore,
    private val buffer: Buffer,
    private val relayFor: (PairingInfo) -> Relay,
    private val collect: (Long, Long) -> List<String>,
    private val installed: () -> Map<String, Long?>,
    private val state: EngineState,
    private val clock: () -> Long,
    private val filesDir: File,
    private val hasUsageAccess: () -> Boolean = { true },
    private val sleep: (Long) -> Unit = { Thread.sleep(it) },
    private val device: String = "android",
) {
    private val snapshotFile = File(filesDir, "snapshot.json")

    /**
     * Not synchronized: a refresh holds the engine lock while it waits up to 10 s for the laptop,
     * and Status/Setup must not wait for it. Reads only; a field may be one sync behind.
     */
    fun status(): Status {
        val paired = store.load() != null
        return Status(
            paired = paired,
            usageAccess = hasUsageAccess(),
            lastCollectedMs = state.lastCollectedMs,
            lastUploadMs = state.lastUploadMs,
            lastAckSeq = state.lastAckSeq,
            lastAckMs = state.lastAckMs,
            buffered = buffer.pendingCount() + buffer.sentLineCount(),
            snapshotMs = state.snapshotMs,
            lastSyncOkMs = state.lastSyncOkMs,
            pairedSinceMs = state.pairedSinceMs,
            relayOk = paired && state.lastSyncOkMs != null && state.lastError == null,
            lastError = state.lastError,
        )
    }

    /** The last snapshot JSON the laptop published, decrypted, or null. */
    fun snapshotJson(): String? = if (snapshotFile.exists()) snapshotFile.readText() else null

    @Synchronized
    fun runOnce(): Status {
        val info = store.load() ?: return status()
        val now = clock()
        collectInto(now)
        guarded {
            val relay = relayFor(info)
            readAck(relay, info, now)
            if (!state.seqChecked) {
                // After a reinstall the same QR may be scanned again: continue above every seq
                // the laptop has seen or still has waiting, or it would drop ours as duplicates.
                val waiting = relay.listUpSeqs().maxOrNull() ?: 0
                state.nextSeq = maxOf(state.nextSeq, state.lastAckSeq + 1, waiting + 1)
                state.seqChecked = true
            }
            upload(relay, info, now)
            fetchSnapshot(relay, info)
            state.lastSyncOkMs = now
            state.lastError = null
        }
        return status()
    }

    /** runOnce, then ask the laptop to publish and wait up to timeoutMs for a new snapshot. */
    fun refreshAndWait(timeoutMs: Long): Status {
        val first = runOnce()
        if (!first.paired || first.lastError != null) return first
        val info = store.load() ?: return status()
        val relay = relayFor(info)
        synchronized(this) {
            guarded {
                relay.refresh()
                val deadline = clock() + timeoutMs
                while (clock() < deadline) {
                    sleep(1000)
                    if (fetchSnapshot(relay, info)) break
                }
                // the laptop acks what it ingested before it publishes the snapshot
                readAck(relay, info, clock())
            }
        }
        return status()
    }

    private var lastCmdSeq = 0L

    /**
     * Sends a remote-control command to the laptop (protocol/README.md). Returns at once when no
     * laptop is listening; otherwise waits up to waitMs for the snapshot it republishes.
     */
    fun command(name: String, args: Map<String, Any?>, waitMs: Long): CommandResult {
        val info = store.load() ?: return CommandResult(0, "not paired")
        return try {
            val now = clock()
            val seq = synchronized(this) { maxOf(now, lastCmdSeq + 1).also { lastCmdSeq = it } }
            val body = JSONObject()
                .put("v", 1).put("cmd", name).put("args", JSONObject(args)).put("sent_ms", now)
                .toString().toByteArray(Charsets.UTF_8)
            val relay = relayFor(info)
            val listeners = relay.putCmd(seq, Crypto.sealGz(info.key, Crypto.aad(info.mailboxId, "cmd", "$seq"), body))
            if (listeners > 0) {
                val deadline = clock() + waitMs
                while (clock() < deadline) {
                    sleep(500)
                    if (synchronized(this) { fetchSnapshot(relay, info) }) break
                }
            }
            CommandResult(listeners, null)
        } catch (e: IOException) {
            CommandResult(0, e.message ?: "network error")
        } catch (e: CryptoException) {
            CommandResult(0, e.message ?: "bad snapshot")
        }
    }

    /** Switches to a new pairing. A different mailbox gets every unacked line again from seq 1. */
    @Synchronized
    fun repair(newInfo: PairingInfo) {
        val old = store.load()
        if (old == null || old.mailboxId != newInfo.mailboxId || !old.key.contentEquals(newInfo.key)) {
            buffer.requeueAll()
            state.nextSeq = 1
            state.lastAckSeq = 0
            state.lastPutSeq = 0
            state.lastAckMs = null
            state.lastUploadMs = null
            state.lastSyncOkMs = null
            state.snapshotEtag = null
            state.snapshotMs = null
            snapshotFile.delete()
        }
        state.seqChecked = false
        state.lastError = null
        state.pairedSinceMs = clock()
        store.save(newInfo)
    }

    /** Forgets the pairing; the buffer is kept for the next one. */
    @Synchronized
    fun unpair() {
        store.clear()
        state.lastError = null
    }

    private fun collectInto(now: Long) {
        if (!hasUsageAccess()) return // keep lastCollectedMs so the gap is collected once access is back
        val from = state.lastCollectedMs ?: (now - BACKFILL_MS)
        buffer.append(collect(from, now))
        state.lastCollectedMs = now
    }

    private inline fun guarded(block: () -> Unit) {
        try {
            block()
        } catch (e: IOException) {
            state.lastError = e.message ?: e.javaClass.simpleName
        } catch (e: CryptoException) {
            state.lastError = "could not read the laptop's reply: ${e.message}"
        } catch (e: JSONException) {
            state.lastError = "the laptop's reply was not valid JSON"
        }
    }

    private fun readAck(relay: Relay, info: PairingInfo, now: Long) {
        val (blob, _) = relay.getDown("ack", null)
        if (blob == null) return
        val ack = JSONObject(String(Crypto.openGz(info.key, Crypto.aad(info.mailboxId, "down", "ack"), blob), Charsets.UTF_8))
        val through = ack.getInt("through_seq")
        buffer.prune(through)
        if (through != state.lastAckSeq) {
            state.lastAckSeq = through
            state.lastAckMs = now
        }
    }

    private fun upload(relay: Relay, info: PairingInfo, now: Long) {
        val inst = installed()
        val seal = { seq: Int, f: File ->
            val body = (Events.header(device, completeThrough(seq, f, now), inst) + "\n").toByteArray(Charsets.UTF_8) + f.readBytes()
            Crypto.sealGz(info.key, Crypto.aad(info.mailboxId, "up", "$seq"), body)
        }
        // Each line is sent once: only batches the relay never confirmed (e.g. killed before the PUT).
        for ((seq, f) in buffer.unacked(maxOf(state.lastAckSeq, state.lastPutSeq))) {
            relay.putUp(seq, seal(seq, f))
            state.lastPutSeq = seq
            state.lastUploadMs = now
        }
        while (true) {
            // never reuse a seq whose batch is already in sent/ (a crash may have left nextSeq behind)
            val seq = maxOf(state.nextSeq, (buffer.unacked(0).lastOrNull()?.first ?: 0) + 1)
            val batch = buffer.takeBatchUnder(seq, MAX_PLAIN_BYTES, MAX_BLOB_BYTES) { seal(seq, it) } ?: break
            state.nextSeq = seq + 1
            relay.putUp(seq, batch.bytes)
            state.lastPutSeq = seq
            state.lastUploadMs = now
        }
    }

    /**
     * The header's now_ms: how far this batch's events are complete. The laptop closes an app still
     * open at the end of a batch at now_ms, so only the newest batch may claim the collection time;
     * an earlier piece of a split backlog stops at its own last event and the next piece continues it.
     */
    private fun completeThrough(seq: Int, f: File, now: Long): Long {
        if (buffer.isNewest(seq)) return state.lastCollectedMs ?: now
        val last = f.readLines().lastOrNull { it.isNotEmpty() } ?: return state.lastCollectedMs ?: now
        return last.substringAfter("time=").substringBefore(' ').toLongOrNull() ?: (state.lastCollectedMs ?: now)
    }

    /** True when a new snapshot was stored. */
    private fun fetchSnapshot(relay: Relay, info: PairingInfo): Boolean {
        val etag = if (snapshotFile.exists()) state.snapshotEtag else null
        val (blob, newTag) = relay.getDown("snapshot", etag)
        if (blob == null) return false
        val json = String(Crypto.openGz(info.key, Crypto.aad(info.mailboxId, "down", "snapshot"), blob), Charsets.UTF_8)
        val generated = JSONObject(json).optLong("generated_at", clock())
        filesDir.mkdirs()
        val tmp = File(filesDir, "snapshot.json.tmp")
        tmp.writeText(json)
        Files.move(tmp.toPath(), snapshotFile.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
        state.snapshotEtag = newTag
        state.snapshotMs = generated
        return true
    }

    companion object {
        const val BACKFILL_MS = 30L * 24 * 3600 * 1000
    }
}
