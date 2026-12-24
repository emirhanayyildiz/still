package dev.timetrack.app.focus

import java.time.Instant
import java.time.ZoneId

/** How a pause screen ended: you closed it, opened the app anyway, or it went away another way. */
enum class UrgeOutcome(val wire: String) {
    CLOSED("closed"),
    OPENED("opened"),
    LEFT("left");

    companion object {
        fun of(wire: String?): UrgeOutcome = entries.firstOrNull { it.wire == wire } ?: LEFT
    }
}

/** The optional "why now?" answers on the pause screen. */
object UrgeTags {
    val ALL = listOf("stress", "bored", "habit", "no idea")
    fun clean(tag: String?): String? = tag?.trim()?.lowercase()?.takeIf { it in ALL }
}

/**
 * One urge: the pause screen was shown for a distracting app. [session] is the start time of the
 * focus session that was running (0 = none), used as the session id.
 */
data class Urge(
    val id: Long,
    val timeMs: Long,
    val pkg: String,
    val label: String,
    val session: Long = 0,
    val outcome: UrgeOutcome = UrgeOutcome.LEFT,
    val seconds: Int = 0,
    val tag: String? = null,
    /** What was going on; empty for urges logged before this existed. */
    val context: LogContext = LogContext(),
) {
    /** Held = you did not open the app: closed, or the pause just went away. Only "open anyway" is not. */
    val held: Boolean get() = outcome != UrgeOutcome.OPENED

    /** The full record, with its context, for the channel. */
    fun toMap(): Map<String, Any?> = mapOf(
        "id" to id, "timeMs" to timeMs, "pkg" to pkg, "label" to label, "session" to session,
        "outcome" to outcome.wire, "seconds" to seconds, "tag" to tag, "context" to context.toMap(),
    )
}

/** Everything the Focus page shows; plain numbers so it crosses the channel as a map. */
data class UrgeSummary(
    val today: Int,
    val todayHeld: Int,
    /** Urges in the running focus session (0 when [inSession] is false). */
    val session: Int,
    val sessionHeld: Int,
    val inSession: Boolean,
    val week: Int,
    val weekHeld: Int,
    val prevWeek: Int,
    /** 24 counts for the last 7 days, by hour of day. */
    val byHour: List<Int>,
    val tags: Map<String, Int>,
    val streak: Int,
    val insight: String,
    val last: Urge?,
) {
    fun toMap(): Map<String, Any?> = mapOf(
        "today" to today,
        "todayHeld" to todayHeld,
        "session" to session,
        "sessionHeld" to sessionHeld,
        "inSession" to inSession,
        "week" to week,
        "weekHeld" to weekHeld,
        "prevWeek" to prevWeek,
        "byHour" to byHour,
        "tags" to tags,
        "streak" to streak,
        "insight" to insight,
        "last" to last?.let {
            mapOf(
                "id" to it.id, "timeMs" to it.timeMs, "label" to it.label,
                "outcome" to it.outcome.wire, "tag" to it.tag,
            )
        },
    )
}

/** The urge numbers, free of Android so they run as plain JVM tests. */
object UrgeStats {
    const val KEEP_DAYS = 90
    private const val STREAK_LOOKBACK = 30
    private const val MIN_FOR_HOUR_INSIGHT = 3

    /** Start of the day [daysAgo] days before the day that [now] falls in (days start at [startHour]). */
    fun dayStart(now: Long, zone: ZoneId, startHour: Int, daysAgo: Int): Long {
        val z = Instant.ofEpochMilli(now).atZone(zone).minusHours(startHour.toLong())
        return z.toLocalDate().minusDays(daysAgo.toLong()).atTime(startHour, 0).atZone(zone).toInstant().toEpochMilli()
    }

    fun summary(
        urges: List<Urge>,
        now: Long,
        zone: ZoneId,
        startHour: Int = 0,
        sessionStart: Long = 0,
    ): UrgeSummary {
        val today = dayStart(now, zone, startHour, 0)
        val weekFrom = dayStart(now, zone, startHour, 6)
        val prevFrom = dayStart(now, zone, startHour, 13)
        val todays = urges.filter { it.timeMs in today..now }
        val week = urges.filter { it.timeMs in weekFrom..now }
        val inSession = sessionStart > 0
        val sess = if (inSession) urges.filter { it.session == sessionStart } else emptyList()
        val byHour = IntArray(24)
        for (u in week) byHour[Instant.ofEpochMilli(u.timeMs).atZone(zone).hour]++
        val tags = LinkedHashMap<String, Int>()
        for (t in UrgeTags.ALL) tags[t] = week.count { it.tag == t }
        tags["untagged"] = week.count { UrgeTags.clean(it.tag) == null }
        return UrgeSummary(
            today = todays.size,
            todayHeld = todays.count { it.held },
            session = sess.size,
            sessionHeld = sess.count { it.held },
            inSession = inSession,
            week = week.size,
            weekHeld = week.count { it.held },
            prevWeek = urges.count { it.timeMs in prevFrom until weekFrom },
            byHour = byHour.toList(),
            tags = tags,
            streak = streak(urges, now, zone, startHour),
            insight = insight(byHour.toList(), tags),
            last = urges.maxByOrNull { it.timeMs },
        )
    }

    /**
     * Complete days, ending yesterday, in a row that had fewer urges than the day before them.
     * Needs data on the older day: a first day of tracking does not start a streak.
     */
    fun streak(urges: List<Urge>, now: Long, zone: ZoneId, startHour: Int): Int {
        val starts = (0..STREAK_LOOKBACK + 1).map { dayStart(now, zone, startHour, it) }
        fun count(daysAgo: Int) = urges.count { it.timeMs >= starts[daysAgo] && it.timeMs < starts[daysAgo - 1] }
        val oldest = urges.minOfOrNull { it.timeMs } ?: return 0
        var n = 0
        for (d in 1..STREAK_LOOKBACK) {
            if (starts[d] <= oldest) break // the older day is before the first urge: no data to compare with
            if (count(d) < count(d + 1)) n++ else break
        }
        return n
    }

    /** "most urges 3–5 pm, mostly stress": a plain sentence from the week's numbers. */
    fun insight(byHour: List<Int>, tags: Map<String, Int>): String {
        val total = byHour.sum()
        if (total == 0) return "no urges in the last 7 days"
        if (total < MIN_FOR_HOUR_INSIGHT) return "too few urges to see a pattern yet"
        var best = 0
        var bestN = -1
        for (h in 0 until 24) {
            val n = byHour[h] + byHour[(h + 1) % 24]
            if (n > bestN) {
                bestN = n
                best = h
            }
        }
        val parts = mutableListOf("most urges ${hours(best, (best + 2) % 24)}")
        val tagged = UrgeTags.ALL.sumOf { tags[it] ?: 0 }
        val top = UrgeTags.ALL.maxByOrNull { tags[it] ?: 0 }
        if (top != null && tagged >= 2 && (tags[top] ?: 0) * 2 > tagged) parts.add("mostly $top")
        return parts.joinToString(", ")
    }

    /** "3–5 pm" or "11 am–1 pm". */
    fun hours(from: Int, to: Int): String {
        fun h12(h: Int) = if (h % 12 == 0) 12 else h % 12
        fun ap(h: Int) = if (h % 24 < 12) "am" else "pm"
        return if (ap(from) == ap(to)) "${h12(from)}–${h12(to)} ${ap(to)}"
        else "${h12(from)} ${ap(from)}–${h12(to)} ${ap(to)}"
    }

    /** "urges 3 · held 2" for a finished session; "no urges" when there were none. */
    fun sessionLine(urges: List<Urge>, session: Long): String {
        val mine = urges.filter { session > 0 && it.session == session }
        if (mine.isEmpty()) return "no urges"
        return "urges ${mine.size} · held ${mine.count { it.held }}"
    }
}
