package dev.timetrack.app.focus

import android.content.Context
import dev.timetrack.app.engine.AndroidUsageSource
import dev.timetrack.app.engine.DailyLimit
import dev.timetrack.app.engine.Engines
import dev.timetrack.app.engine.PhoneSince
import dev.timetrack.app.engine.PhoneUsage
import dev.timetrack.app.engine.RawEvent
import dev.timetrack.app.engine.SnapshotFacts
import org.json.JSONObject
import java.time.ZoneId

/**
 * What was going on when an urge or a stress tap was logged, attached for free. The time itself is
 * the record's own timestamp. A null field means "unknown", never zero. Old records have none.
 */
data class LogContext(
    /** The focus mode of the running block; null when no block was running. */
    val mode: String? = null,
    /** Focused minutes into that block (pauses excluded). */
    val minutesIn: Int? = null,
    /** The app in front (the paused app for an urge, the last real app for a tap). */
    val app: String? = null,
    /** Swipes counted so far today. */
    val scrolls: Int? = null,
    /** Minutes of screen use so far today. */
    val screenMin: Int? = null,
    /** The block that had just finished, for "how did that block feel?": its mode, length and start. */
    val blockMode: String? = null,
    val blockMin: Int? = null,
    val blockStartMs: Long? = null,
    /** Minutes of the night's longest stretch with no app in front; see [PhoneQuiet]. */
    val quietMin: Int? = null,
) {
    val inSession: Boolean get() = mode != null

    fun toJson(): JSONObject = JSONObject().apply {
        mode?.let { put("mode", it) }
        minutesIn?.let { put("minIn", it) }
        app?.let { put("app", it) }
        scrolls?.let { put("scrolls", it) }
        screenMin?.let { put("screenMin", it) }
        blockMode?.let { put("bMode", it) }
        blockMin?.let { put("bMin", it) }
        blockStartMs?.let { put("bStart", it) }
        quietMin?.let { put("quiet", it) }
    }

    fun toMap(): Map<String, Any?> = mapOf(
        "inSession" to inSession, "mode" to mode, "minutesIn" to minutesIn,
        "app" to app, "scrolls" to scrolls, "screenMin" to screenMin,
        "blockMode" to blockMode, "blockMin" to blockMin, "blockStartMs" to blockStartMs, "quietMin" to quietMin,
    )

    companion object {
        /** Missing, empty or partly bad input gives what is readable; never throws. */
        fun fromJson(j: JSONObject?): LogContext {
            if (j == null) return LogContext()
            fun int(k: String): Int? = if (j.has(k)) j.optInt(k, -1).takeIf { it >= 0 } else null
            return LogContext(
                mode = j.optString("mode", "").ifEmpty { null },
                minutesIn = int("minIn"),
                app = j.optString("app", "").ifEmpty { null },
                scrolls = int("scrolls"),
                screenMin = int("screenMin"),
                blockMode = j.optString("bMode", "").ifEmpty { null },
                blockMin = int("bMin"),
                blockStartMs = if (j.has("bStart")) j.optLong("bStart", -1).takeIf { it > 0 } else null,
                quietMin = int("quiet"),
            )
        }
    }
}

/** Adds the finished block and the night to a captured [LogContext]; unreadable values are left out. */
object BlockFacts {
    fun attach(c: LogContext, mode: String?, minutes: Int?, startMs: Long?, quietMin: Int?): LogContext = c.copy(
        blockMode = mode?.takeIf { it.isNotBlank() }?.let { FocusModes.byId(it).id },
        blockMin = minutes?.takeIf { it >= 0 },
        blockStartMs = startMs?.takeIf { it > 0 },
        quietMin = quietMin,
    )
}

/** Builds a [LogContext] from facts already read; free of Android so it runs as a JVM test. */
object ContextFacts {
    fun of(session: Session, now: Long, app: String?, scrolls: Int?, screenS: Long?): LogContext {
        val active = session.phase(now) == Phase.FOCUS
        return LogContext(
            mode = if (active) session.mode else null,
            minutesIn = if (active) ((now - session.startMs - session.pausedMs) / 60_000).toInt().coerceAtLeast(0) else null,
            app = app?.ifEmpty { null },
            scrolls = scrolls,
            screenMin = screenS?.let { (it / 60).toInt() },
        )
    }

    /** The newest app that came to the front within [withinMs], leaving out this app and [ignored] ones (home, keyboards). */
    fun lastApp(events: Iterable<RawEvent>, ignored: Set<String>, own: String, now: Long, withinMs: Long): String? =
        events.filter { it.type == ForegroundPoll.RESUMED && it.ts in (now - withinMs)..now }
            .filter { it.pkg.isNotEmpty() && it.pkg != own && it.pkg !in ignored }
            .maxByOrNull { it.ts }?.pkg
}

/** Reads the phone for [ContextFacts]. Blocking (usage queries): call it off the UI thread. */
object ContextCapture {
    private const val APP_WITHIN_MS = 30L * 60_000

    /** [PhoneQuiet] for the night just gone; null without usage access or anything to judge by. */
    fun quietMin(ctx: Context): Int? = try {
        val src = AndroidUsageSource(ctx.applicationContext)
        PhoneQuiet.window(System.currentTimeMillis(), ZoneId.systemDefault())
            ?.takeIf { src.hasAccess() }
            ?.let { (from, to) -> PhoneQuiet.longestMin(src.events(from - PhoneSince.LOOKBACK_MS, to).asIterable(), from, to) }
    } catch (e: RuntimeException) {
        null
    }

    /** [app] is known for an urge (the paused app); null looks up the last real app. */
    fun now(ctx: Context, app: String? = null): LogContext {
        val now = System.currentTimeMillis()
        val a = ctx.applicationContext
        val session = try { Sessions.load(a) } catch (e: RuntimeException) { Session() }
        val facts = try { SnapshotFacts.parse(Engines.get(a).snapshotJson()) } catch (e: RuntimeException) { null }
        var screenS: Long? = null
        var front = app
        try {
            val start = DailyLimit.dayStartMs(now, ZoneId.systemDefault(), facts?.dayStartHour ?: 0)
            val day = PhoneUsage.day(a, start, now)
            if (day.apps.isNotEmpty() || day.unlocks > 0) screenS = day.apps.sumOf { it.seconds }
            if (front == null) {
                val src = AndroidUsageSource(a)
                if (src.hasAccess()) {
                    front = ContextFacts.lastApp(src.events(now - APP_WITHIN_MS, now).asIterable(), PhoneUsage.ignored(a), a.packageName, now, APP_WITHIN_MS)
                }
            }
        } catch (e: RuntimeException) {
            // unknown stays unknown
        }
        return ContextFacts.of(session, now, front, Focus.scrollToday(a), screenS)
    }
}
