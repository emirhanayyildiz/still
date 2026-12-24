package dev.timetrack.app.engine

import java.io.File
import java.io.FileOutputStream
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/** Plain bytes per batch before sealing; halved (via splitLast) while the blob is too big. */
const val MAX_PLAIN_BYTES = 4 * 1024 * 1024

/** The relay refuses blobs over 1 MiB. */
const val MAX_BLOB_BYTES = 1_048_576

/** A sealed batch and how many times it had to be split to fit. */
class SealedBatch(val bytes: ByteArray, val splits: Int)

/**
 * The on-phone buffer: event lines wait in pending.txt; a batch taken for upload seq N moves
 * to sent/N.txt and stays there until the laptop acks N. Every write is temp file + rename.
 * Where a crash could leave a line in two places, the order of writes keeps it twice (the
 * laptop drops duplicate events) rather than losing it.
 */
class Buffer(private val dir: File) {
    private val pending = File(dir, "pending.txt")
    private val sentDir = File(dir, "sent")

    init {
        sentDir.mkdirs()
    }

    private fun sentFile(seq: Int) = File(sentDir, "$seq.txt")

    private fun readLines(f: File): List<String> =
        if (f.exists()) f.readText().split('\n').filter { it.isNotEmpty() } else emptyList()

    private fun writeAtomic(f: File, lines: List<String>) {
        val tmp = File(f.parentFile, f.name + ".tmp")
        FileOutputStream(tmp).use { out ->
            val w = out.bufferedWriter()
            for (l in lines) {
                w.write(l)
                w.write("\n")
            }
            w.flush()
            out.fd.sync()
        }
        Files.move(tmp.toPath(), f.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
    }

    @Synchronized
    fun append(lines: List<String>) {
        if (lines.isEmpty()) return
        writeAtomic(pending, readLines(pending) + lines)
    }

    @Synchronized
    fun pendingCount(): Int = readLines(pending).size

    /** Moves up to maxPlainBytes of pending lines (at least one) into sent/{seq}.txt. */
    @Synchronized
    fun takeBatch(seq: Int, maxPlainBytes: Int): File? {
        val all = readLines(pending)
        if (all.isEmpty()) return null
        val out = sentFile(seq)
        check(!out.exists()) { "sent/$seq.txt already exists" }
        var bytes = 0L
        var n = 0
        while (n < all.size) {
            val size = all[n].toByteArray(Charsets.UTF_8).size + 1
            if (n > 0 && bytes + size > maxPlainBytes) break
            bytes += size
            n++
        }
        writeAtomic(out, all.subList(0, n))
        writeAtomic(pending, all.subList(n, all.size))
        return out
    }

    /** Lines sent but not yet acked. */
    @Synchronized
    fun sentLineCount(): Int = sentSeqs().sumOf { readLines(sentFile(it)).size }

    /** Sent batches above afterSeq, oldest first. */
    @Synchronized
    fun unacked(afterSeq: Int): List<Pair<Int, File>> = sentSeqs().filter { it > afterSeq }.map { it to sentFile(it) }

    /** True when sent/{seq}.txt holds the newest lines: nothing pending and no later batch. */
    @Synchronized
    fun isNewest(seq: Int): Boolean = readLines(pending).isEmpty() && sentSeqs().lastOrNull() == seq

    /** Deletes every sent batch the laptop has acked. */
    @Synchronized
    fun prune(throughSeq: Int) {
        for (seq in sentSeqs()) if (seq <= throughSeq) sentFile(seq).delete()
    }

    /** Moves every sent batch back to the front of pending, oldest first (re-pairing). */
    @Synchronized
    fun requeueAll() {
        val seqs = sentSeqs()
        if (seqs.isEmpty()) return
        writeAtomic(pending, seqs.flatMap { readLines(sentFile(it)) } + readLines(pending))
        for (seq in seqs) sentFile(seq).delete()
    }

    /** Returns the second half of sent/{seq}.txt to the front of pending; false if it cannot split. */
    @Synchronized
    fun splitLast(seq: Int): Boolean {
        val f = sentFile(seq)
        val lines = readLines(f)
        if (lines.size < 2) return false
        val keep = lines.size / 2
        writeAtomic(pending, lines.subList(keep, lines.size) + readLines(pending))
        writeAtomic(f, lines.subList(0, keep))
        return true
    }

    /**
     * Takes batch seq and seals it, splitting until the blob fits in maxBlobBytes.
     * Null when nothing is pending.
     */
    fun takeBatchUnder(seq: Int, maxPlainBytes: Int, maxBlobBytes: Int, seal: (File) -> ByteArray): SealedBatch? {
        val f = takeBatch(seq, maxPlainBytes) ?: return null
        var splits = 0
        while (true) {
            val blob = seal(f)
            if (blob.size <= maxBlobBytes) return SealedBatch(blob, splits)
            check(splitLast(seq)) { "a single event line does not fit in $maxBlobBytes bytes" }
            splits++
        }
    }

    private fun sentSeqs(): List<Int> =
        (sentDir.list() ?: emptyArray()).mapNotNull { name ->
            if (name.endsWith(".txt")) name.removeSuffix(".txt").toIntOrNull() else null
        }.sorted()
}
