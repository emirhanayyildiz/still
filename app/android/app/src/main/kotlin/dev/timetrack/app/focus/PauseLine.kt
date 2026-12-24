package dev.timetrack.app.focus

import org.json.JSONException
import org.json.JSONObject

/** Snapshot `work` (design "Contract"); absent on older laptops. */
data class WorkFacts(val lastLabel: String?, val lastAtMs: Long?, val streakS: Long, val productiveTodayS: Long)

/** Snapshot `focus`: the laptop's running session, or its last one if it ended < 12 h ago. */
data class LaptopFocus(
    val startedMs: Long,
    val untilMs: Long,
    val active: Boolean,
    val productiveS: Long,
    val distractedS: Long,
    val slips: Int,
)

/** Reads the optional focus fields from the snapshot JSON; anything missing or malformed is null. */
object FocusFacts {
    private fun obj(json: String?, key: String): JSONObject? {
        if (json.isNullOrBlank()) return null
        return try {
            JSONObject(json).optJSONObject(key)
        } catch (e: JSONException) {
            null
        }
    }

    private fun JSONObject.long(key: String): Long? = opt(key).let { if (it is Number) it.toLong() else null }

    fun work(json: String?): WorkFacts? {
        val w = obj(json, "work") ?: return null
        val last = w.optJSONObject("last_productive")
        val label = last?.optString("label", "")?.trim()?.ifEmpty { null }
        return WorkFacts(
            lastLabel = label,
            lastAtMs = if (label == null) null else last.long("at"),
            streakS = w.long("streak_s") ?: 0,
            productiveTodayS = w.long("productive_today_s") ?: 0,
        )
    }

    fun focus(json: String?): LaptopFocus? {
        val f = obj(json, "focus") ?: return null
        val started = f.long("started") ?: return null
        val until = f.long("until") ?: return null
        return LaptopFocus(
            startedMs = started,
            untilMs = until,
            active = f.optBoolean("active", false),
            productiveS = f.long("productive_s") ?: 0,
            distractedS = f.long("distracted_s") ?: 0,
            slips = (f.long("slips") ?: 0).toInt(),
        )
    }
}

/**
 * The pause screen's second line: what the user was doing, and the session they are in. A few
 * phrasings take turns ([variant]) so the friction does not go stale (design: friction fades).
 */
object PauseLine {
    /** Older than this, "you were in …" is no longer the thing you just left. */
    const val RECENT_MS = 30L * 60_000

    /** "38 min", "1h 05m". */
    fun mins(seconds: Long): String {
        val m = seconds / 60
        return if (m < 60) "$m min" else "${m / 60}h ${(m % 60).toString().padStart(2, '0')}m"
    }

    private fun left(untilMs: Long, now: Long): Long = maxOf(1, (untilMs - now + 59_999) / 60_000)

    fun sessionLine(s: Session, now: Long, variant: Int): String? = when (s.phase(now)) {
        Phase.FOCUS -> {
            val n = left(s.endMs, now)
            pick(variant, "focus: $n min left", "$n min of focus left", "focus ends in $n min")
        }
        Phase.BREAK -> {
            val n = left(s.breakUntil, now)
            pick(variant, "break: $n min left", "$n min of break: the phone is not a break", "break: $n min left · try the window instead")
        }
        Phase.PAUSED -> "focus paused"
        Phase.IDLE -> null
    }

    /** "you're in SHIP: goal": the calm reminder of what and why; only while a block runs or is paused. */
    fun modeLine(s: Session, now: Long): String? {
        val p = s.phase(now)
        if (p != Phase.FOCUS && p != Phase.PAUSED) return null
        val g = FocusModes.cleanGoal(s.goal)
        if (s.mode == FocusModes.DEFAULT_ID && g.isEmpty()) return null
        return if (g.isEmpty()) "you're in ${s.mode}" else "you're in ${s.mode}: $g"
    }

    fun workLine(w: WorkFacts?, now: Long, variant: Int): String? {
        val label = w?.lastLabel ?: return null
        val at = w.lastAtMs ?: return null
        val age = now - at
        if (age < 0 || age >= RECENT_MS) return null
        val ago = if (age < 60_000) "just now" else "${age / 60_000} min ago"
        val focused = when {
            w.streakS >= 60 -> "${mins(w.streakS)} focused"
            w.productiveTodayS >= 60 -> "${mins(w.productiveTodayS)} focused today"
            else -> null
        }
        val tail = focused?.let { " · $it" } ?: ""
        return pick(
            variant,
            "you were in $label $ago$tail",
            "$label was $ago$tail",
            if (focused == null) "$label is waiting ($ago)" else "$focused · $label is waiting ($ago)",
        )
    }

    /** Both lines, session first; null when there is nothing to say. */
    fun text(s: Session, w: WorkFacts?, now: Long, variant: Int): String? =
        listOfNotNull(modeLine(s, now), sessionLine(s, now, variant), workLine(w, now, variant)).joinToString("\n").ifEmpty { null }

    private fun pick(variant: Int, vararg options: String): String = options[Math.floorMod(variant, options.size)]
}

/** The end-of-session summary from the laptop's numbers. */
object SessionSummary {
    /** The laptop's `focus.started` is when it heard focus_start: close to, not equal to, ours. */
    const val MATCH_MS = 5L * 60_000

    /** "laptop: 42 min productive · 3 min distracted · 1 slip"; null when the laptop's session is not this one. */
    fun text(f: LaptopFocus?, startMs: Long): String? {
        if (f == null || kotlin.math.abs(f.startedMs - startMs) > MATCH_MS) return null
        val parts = mutableListOf("${PauseLine.mins(f.productiveS)} productive")
        if (f.distractedS >= 60) parts.add("${PauseLine.mins(f.distractedS)} distracted")
        parts.add(
            when (f.slips) {
                0 -> "no slips"
                1 -> "1 slip"
                else -> "${f.slips} slips"
            },
        )
        return "laptop: " + parts.joinToString(" · ")
    }

    /**
     * The laptop's line plus this session's urges ("urges 3 · held 2"). With no laptop line it is the
     * urges alone, and only when there were some: a quiet session posts nothing it did not before.
     */
    fun withUrges(laptop: String?, urges: List<Urge>, startMs: Long): String? {
        val line = UrgeStats.sessionLine(urges, startMs)
        return when {
            laptop != null -> "$laptop · $line"
            line != "no urges" -> line
            else -> null
        }
    }
}
