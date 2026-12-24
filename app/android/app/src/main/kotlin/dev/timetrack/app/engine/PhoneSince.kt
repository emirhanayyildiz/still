package dev.timetrack.app.engine

/** One app's day on this phone: foreground seconds and opens (runs, see [PhoneSince.day]). */
data class AppDay(val pkg: String, val seconds: Long, val opens: Int)

/** The phone's own day, for Today while the laptop has nothing: apps, opens and unlocks. */
data class PhoneDay(val apps: List<AppDay>, val opens: Int, val unlocks: Int) {
    fun toMap(): Map<String, Any> = mapOf(
        "apps" to apps.map { mapOf("package" to it.pkg, "seconds" to it.seconds.toInt(), "opens" to it.opens) },
        "opens" to opens,
        "unlocks" to unlocks,
    )
}

/**
 * Foreground time per app between `from` and `now`, from raw usage events.
 *
 * Android's queryAndAggregateUsageStats returns whole daily buckets, so "since 23:39" came
 * back as the whole day. Same rules as the laptop's session builder: a resume starts an app,
 * its pause, another app's resume, screen off, lock or shutdown ends it; an app still
 * open counts until `now`. Our own app, `ignored` packages (launcher, system UI, keyboards: the
 * laptop's phone.ignore) and blips under 30 s are left out.
 */
object PhoneSince {
    private const val RESUMED = 1
    // Pause (2) only: "stopped" (23) for the page just left arrives after the next page of the same
    // app has resumed, and would end the app's time while it is still in front.
    private val BACKGROUND = setOf(2)
    private val ENDS_ALL = setOf(16, 17, 26, 27) // screen off, keyguard shown, shutdown, startup
    private const val KEYGUARD_HIDDEN = 18
    const val MIN_SECONDS = 30L

    /** Back-to-back use of one app with gaps up to this long is one open (the laptop's RUN_GAP_S). */
    const val RUN_GAP_MS = 30_000L

    /** How far back to read, so an app opened before `from` is still seen. */
    const val LOOKBACK_MS = 6L * 3600 * 1000

    private data class Segment(val pkg: String, val start: Long, val end: Long)

    /** Foreground stretches clipped to [from, now], in time order, without own/ignored apps. */
    private fun segments(events: Iterable<RawEvent>, from: Long, now: Long, skip: Set<String>): List<Segment> {
        val out = ArrayList<Segment>()
        var cur: RawEvent? = null
        fun close(t: Long) {
            val c = cur ?: return
            val start = maxOf(c.ts, from)
            val end = minOf(t, now)
            if (c.pkg !in skip && end > start) out.add(Segment(c.pkg, start, end))
            cur = null
        }
        for (e in events.sortedBy { it.ts }) {
            when {
                e.type == RESUMED -> {
                    if (cur?.pkg == e.pkg) continue
                    close(e.ts)
                    cur = e
                }
                e.type in BACKGROUND -> if (cur?.pkg == e.pkg) close(e.ts)
                e.type in ENDS_ALL -> close(e.ts)
            }
        }
        close(now)
        return out
    }

    /**
     * Opens of [pkg] between `from` and `now` by the same run rule as [day], counting the open
     * happening now even when Android hasn't logged its resume yet (the pause screen asks the moment
     * the app comes up). Unlike [day]'s app list, apps under 30 s are counted too.
     */
    fun opensOf(events: Iterable<RawEvent>, from: Long, now: Long, own: String, ignored: Set<String>, pkg: String): Int {
        val segs = segments(events, from, now, ignored + own)
        var n = 0
        var prev: Segment? = null
        for (s in segs) {
            if (s.pkg == pkg && (prev == null || prev.pkg != pkg || s.start - prev.end > RUN_GAP_MS)) n++
            prev = s
        }
        val last = segs.lastOrNull()
        val logged = last != null && last.pkg == pkg && now - last.end <= RUN_GAP_MS
        return if (logged) n else n + 1
    }

    fun compute(events: Iterable<RawEvent>, from: Long, now: Long, own: String,
                ignored: Set<String> = emptySet()): List<Pair<String, Long>> =
        day(events, from, now, own, ignored).apps.map { it.pkg to it.seconds }

    /**
     * Apps (≥ 30 s, longest first), opens and unlocks between `from` and `now`.
     *
     * An open is a run of one app: stretches with gaps ≤ 30 s and no other counted app in between
     * are one open, as on the laptop. Opens of apps under 30 s still count in the total. An unlock
     * is a KEYGUARD_HIDDEN event, as the laptop reads it.
     */
    fun day(events: Iterable<RawEvent>, from: Long, now: Long, own: String,
            ignored: Set<String> = emptySet()): PhoneDay {
        val list = events.toList()
        val ms = HashMap<String, Long>()
        val opens = HashMap<String, Int>()
        var prev: Segment? = null
        for (s in segments(list, from, now, ignored + own)) {
            ms[s.pkg] = (ms[s.pkg] ?: 0L) + (s.end - s.start)
            val p = prev
            if (p == null || p.pkg != s.pkg || s.start - p.end > RUN_GAP_MS) opens[s.pkg] = (opens[s.pkg] ?: 0) + 1
            prev = s
        }
        val apps = ms.map { (pkg, v) -> AppDay(pkg, v / 1000, opens[pkg] ?: 0) }
            .filter { it.seconds >= MIN_SECONDS }
            .sortedWith(compareByDescending<AppDay> { it.seconds }.thenBy { it.pkg })
        val unlocks = list.count { it.type == KEYGUARD_HIDDEN && it.ts >= from && it.ts < now }
        return PhoneDay(apps, opens.values.sum(), unlocks)
    }
}
