package dev.timetrack.app.focus

import android.content.Context
import dev.timetrack.app.engine.Engines
import dev.timetrack.app.engine.SnapshotFacts
import org.json.JSONObject
import java.io.File
import java.time.ZoneId
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicLong

/**
 * The urges, one JSON object per line in a file on the phone, kept for [UrgeStats.KEEP_DAYS] days.
 * Thread-safe: the pause screen and the channel both use it, and all file work runs on one background thread. Unreadable lines are skipped, so a
 * torn write loses one urge, never the history.
 */
class UrgeStore(private val file: File, private val clock: () -> Long = System::currentTimeMillis) {
    // every disk touch (first load, appends, rewrites) runs on this one thread, in order, so the
    // pause screen's UI thread never waits on a file
    private val io = Executors.newSingleThreadExecutor { r -> Thread(r, "urge-store").apply { isDaemon = true } }
    private var cache: MutableList<Urge>? = null // io thread only
    private val lastId = AtomicLong(0)

    /** All urges, oldest first. Waits for earlier writes; call it off the UI thread. */
    fun all(): List<Urge> = call { load().toList() }

    /** (urges, closed-or-left) in one session, without copying the list out. */
    fun countSession(session: Long): Pair<Int, Int> = call {
        val mine = load().filter { it.session == session }
        mine.size to mine.count { it.held }
    }

    /** Waits until everything queued so far is on disk. */
    fun flush() = call { }

    /**
     * Stores a new urge and returns its id at once; the file is appended to in the background.
     * [context] is read on that background thread; a failure just leaves it empty.
     * Ids are the time in ms, bumped to stay unique.
     */
    fun record(pkg: String, label: String, session: Long, context: () -> LogContext = { LogContext() }): Long {
        val now = clock()
        val id = lastId.updateAndGet { maxOf(now, it + 1) }
        io.execute {
            // runs here, not on the caller's (UI) thread: it may read usage stats
            val u = Urge(id, now, pkg, label, session, context = try { context() } catch (e: RuntimeException) { LogContext() })
            val list = load()
            list.add(u)
            if (pruned(list, now)) write(list) else append(u)
        }
        return id
    }

    /** How the pause screen ended and how long it was up; in the background. */
    fun finish(id: Long, outcome: UrgeOutcome, seconds: Int) {
        io.execute { change(id) { it.copy(outcome = outcome, seconds = seconds.coerceAtLeast(0)) } }
    }

    /** Sets (or with null / an unknown tag, clears) the "why now?" answer; false when that urge is gone. */
    fun tag(id: Long, tag: String?): Boolean = call { change(id) { it.copy(tag = UrgeTags.clean(tag)) } }

    private fun <T> call(f: () -> T): T = io.submit(java.util.concurrent.Callable { f() }).get()

    private fun change(id: Long, f: (Urge) -> Urge): Boolean {
        val list = load()
        val i = list.indexOfFirst { it.id == id }
        if (i < 0) return false
        list[i] = f(list[i])
        write(list)
        return true
    }

    private fun pruned(list: MutableList<Urge>, now: Long): Boolean =
        list.removeAll { it.timeMs < now - UrgeStats.KEEP_DAYS * DAY_MS }

    private fun load(): MutableList<Urge> {
        cache?.let { return it }
        val out = ArrayList<Urge>()
        if (file.exists()) {
            try {
                file.forEachLine { line -> decode(line)?.let(out::add) }
            } catch (e: java.io.IOException) {
                warn("read", e)
            }
        }
        lastId.updateAndGet { maxOf(it, out.maxOfOrNull { u -> u.id } ?: 0L) }
        if (pruned(out, clock())) cache = out.also { write(it) } else cache = out
        return out
    }

    private fun append(u: Urge) {
        try {
            file.parentFile?.mkdirs()
            file.appendText(encode(u) + "\n")
        } catch (e: java.io.IOException) {
            warn("append", e)
        }
    }

    private fun write(list: List<Urge>) {
        try {
            file.parentFile?.mkdirs()
            val tmp = File(file.path + ".tmp")
            tmp.writeText(list.joinToString("") { encode(it) + "\n" })
            if (!tmp.renameTo(file)) {
                file.writeText(tmp.readText())
                tmp.delete()
            }
        } catch (e: java.io.IOException) {
            warn("write", e) // the in-memory list stays right for this run; the next write tries again
        }
    }

    private fun warn(what: String, e: java.io.IOException) {
        try {
            android.util.Log.w("UrgeStore", "urges $what failed: ${e.message}")
        } catch (x: RuntimeException) {
            // plain JVM tests have no Log
        }
    }

    companion object {
        private const val DAY_MS = 86_400_000L

        fun encode(u: Urge): String = JSONObject()
            .put("id", u.id).put("t", u.timeMs).put("pkg", u.pkg).put("label", u.label)
            .put("session", u.session).put("outcome", u.outcome.wire).put("secs", u.seconds)
            .apply {
                if (u.tag != null) put("tag", u.tag)
                if (u.context != LogContext()) put("ctx", u.context.toJson())
            }
            .toString()

        fun decode(line: String): Urge? = try {
            val j = JSONObject(line)
            Urge(
                id = j.getLong("id"), timeMs = j.getLong("t"), pkg = j.getString("pkg"), label = j.optString("label", ""),
                session = j.optLong("session", 0), outcome = UrgeOutcome.of(j.optString("outcome")),
                seconds = j.optInt("secs", 0), tag = UrgeTags.clean(j.optString("tag", "").ifEmpty { null }),
                context = LogContext.fromJson(j.optJSONObject("ctx")),
            )
        } catch (e: org.json.JSONException) {
            null
        }
    }
}

/** The phone's one urge store. */
object Urges {
    @Volatile
    private var store: UrgeStore? = null

    /** What the Focus page shows now; the day starts when the laptop's does. */
    fun summary(ctx: Context): UrgeSummary {
        val now = System.currentTimeMillis()
        val startHour = SnapshotFacts.parse(Engines.get(ctx).snapshotJson())?.dayStartHour ?: 0
        val s = Sessions.load(ctx)
        val running = if (s.phase(now) == Phase.FOCUS) s.startMs else 0L
        return UrgeStats.summary(store(ctx).all(), now, ZoneId.systemDefault(), startHour, running)
    }

    fun store(ctx: Context): UrgeStore {
        store?.let { return it }
        synchronized(this) {
            return store ?: UrgeStore(File(ctx.applicationContext.filesDir, "urges.jsonl")).also { store = it }
        }
    }
}
