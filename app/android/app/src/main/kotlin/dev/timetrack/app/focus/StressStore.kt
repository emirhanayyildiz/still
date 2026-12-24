package dev.timetrack.app.focus

import android.content.Context
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicLong

/** The three one-tap levels. */
enum class StressLevel(val wire: String) {
    CALM("calm"),
    OK("ok"),
    STRESSED("stressed");

    companion object {
        fun of(wire: String?): StressLevel? = entries.firstOrNull { it.wire == wire }
    }
}

/** The optional causes offered after a tap. "don't know" is a real answer. */
object StressCauses {
    val ALL = listOf("sleep", "deadline", "stuck", "tired", "hungry", "don't know")
    fun clean(c: String?): String? = c?.trim()?.lowercase()?.takeIf { it in ALL }
}

/** One stress tap with the context it was logged in. */
data class StressEntry(
    val id: Long,
    val timeMs: Long,
    val level: StressLevel,
    val cause: String? = null,
    val context: LogContext = LogContext(),
) {
    fun toMap(): Map<String, Any?> = mapOf(
        "id" to id, "timeMs" to timeMs, "level" to level.wire, "cause" to cause, "context" to context.toMap(),
    )
}

/**
 * Stress taps, one JSON object per line on the phone, the newest [max] kept. Same shape as
 * [UrgeStore]: all file work on one background thread, torn lines skipped. Local only.
 */
class StressStore(
    private val file: File,
    private val max: Int = MAX,
    private val clock: () -> Long = System::currentTimeMillis,
) {
    private val io = Executors.newSingleThreadExecutor { r -> Thread(r, "stress-store").apply { isDaemon = true } }
    private var cache: MutableList<StressEntry>? = null // io thread only
    private val lastId = AtomicLong(0)

    /** All taps, oldest first. */
    fun all(): List<StressEntry> = call { load().toList() }

    fun flush() = call { }

    /**
     * Stores a tap and returns its id at once. [context] runs on the background thread (it may
     * read usage stats); if it fails the tap is still logged, with no context.
     */
    fun record(level: StressLevel, context: () -> LogContext = { LogContext() }): Long {
        val now = clock()
        val id = lastId.updateAndGet { maxOf(now, it + 1) }
        io.execute {
            val c = try { context() } catch (e: RuntimeException) { LogContext() }
            val list = load()
            list.add(StressEntry(id, now, level, null, c))
            if (list.size > max) {
                while (list.size > max) list.removeAt(0)
                write(list)
            } else append(list.last())
        }
        return id
    }

    /** Sets (or with null / an unknown cause, clears) the cause; false when that tap is gone. */
    fun setCause(id: Long, cause: String?): Boolean = call {
        val list = load()
        val i = list.indexOfFirst { it.id == id }
        if (i < 0) return@call false
        list[i] = list[i].copy(cause = StressCauses.clean(cause))
        write(list)
        true
    }

    private fun <T> call(f: () -> T): T = io.submit(java.util.concurrent.Callable { f() }).get()

    private fun load(): MutableList<StressEntry> {
        cache?.let { return it }
        val out = ArrayList<StressEntry>()
        if (file.exists()) {
            try {
                file.forEachLine { line -> decode(line)?.let(out::add) }
            } catch (e: java.io.IOException) {
                warn("read", e)
            }
        }
        lastId.updateAndGet { maxOf(it, out.maxOfOrNull { e -> e.id } ?: 0L) }
        out.sortBy { it.timeMs }
        if (out.size > max) {
            while (out.size > max) out.removeAt(0)
            write(out)
        }
        cache = out
        return out
    }

    private fun append(e: StressEntry) {
        try {
            file.parentFile?.mkdirs()
            file.appendText(encode(e) + "\n")
        } catch (x: java.io.IOException) {
            warn("append", x)
        }
    }

    private fun write(list: List<StressEntry>) {
        try {
            file.parentFile?.mkdirs()
            val tmp = File(file.path + ".tmp")
            tmp.writeText(list.joinToString("") { encode(it) + "\n" })
            if (!tmp.renameTo(file)) {
                file.writeText(tmp.readText())
                tmp.delete()
            }
        } catch (x: java.io.IOException) {
            warn("write", x)
        }
    }

    private fun warn(what: String, e: java.io.IOException) {
        try {
            android.util.Log.w("StressStore", "stress $what failed: ${e.message}")
        } catch (x: RuntimeException) {
            // plain JVM tests have no Log
        }
    }

    companion object {
        const val MAX = 1000

        fun encode(e: StressEntry): String = JSONObject()
            .put("id", e.id).put("t", e.timeMs).put("level", e.level.wire)
            .apply {
                if (e.cause != null) put("cause", e.cause)
                put("ctx", e.context.toJson())
            }.toString()

        fun decode(line: String): StressEntry? = try {
            val j = JSONObject(line)
            val level = StressLevel.of(j.getString("level"))
            if (level == null) null else StressEntry(
                id = j.getLong("id"), timeMs = j.getLong("t"), level = level,
                cause = StressCauses.clean(j.optString("cause", "").ifEmpty { null }),
                context = LogContext.fromJson(j.optJSONObject("ctx")),
            )
        } catch (e: org.json.JSONException) {
            null
        }
    }
}

/** The phone's one stress store. */
object Stress {
    @Volatile
    private var store: StressStore? = null

    fun store(ctx: Context): StressStore {
        store?.let { return it }
        synchronized(this) {
            return store ?: StressStore(File(ctx.applicationContext.filesDir, "stress.jsonl")).also { store = it }
        }
    }
}
