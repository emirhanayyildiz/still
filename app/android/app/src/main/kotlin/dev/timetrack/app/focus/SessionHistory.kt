package dev.timetrack.app.focus

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/** One finished focus block, kept on the phone. */
data class FinishedSession(val startMs: Long, val mode: String, val goal: String, val minutes: Int)

/** A small capped local history of finished sessions, and the per-mode week stats over it. Pure. */
object SessionHistory {
    const val MAX = 300
    private const val WEEK_MS = 7L * 86_400_000

    /** The block as it was focused (pauses excluded); null for a false start, which keeps nothing. */
    fun finished(s: Session): FinishedSession? {
        if (s.startMs <= 0 || s.endMs <= s.startMs) return null
        val ms = s.endMs - s.startMs - s.pausedMs
        if (ms < SessionRules.MIN_FOCUS_FOR_BREAK_MS) return null
        return FinishedSession(s.startMs, s.mode, s.goal, (ms / 60_000).toInt())
    }

    /** Adds [f] (replacing one with the same start), newest first, capped at [MAX]. */
    fun record(history: List<FinishedSession>, f: FinishedSession): List<FinishedSession> =
        (listOf(f) + history.filter { it.startMs != f.startMs }).sortedByDescending { it.startMs }.take(MAX)

    /** Focused minutes per mode over the last 7 days. */
    fun weekByMode(history: List<FinishedSession>, now: Long): Map<String, Int> {
        val out = LinkedHashMap<String, Int>()
        for (f in history) if (f.startMs > now - WEEK_MS && f.startMs <= now) out[f.mode] = (out[f.mode] ?: 0) + f.minutes
        return out
    }

    fun toJson(history: List<FinishedSession>): String {
        val a = JSONArray()
        for (f in history) a.put(JSONObject().put("t", f.startMs).put("m", f.mode).put("g", f.goal).put("n", f.minutes))
        return a.toString()
    }

    fun parse(json: String?): List<FinishedSession> {
        if (json.isNullOrBlank()) return emptyList()
        return try {
            val a = JSONArray(json)
            (0 until a.length()).mapNotNull { i ->
                a.optJSONObject(i)?.let { FinishedSession(it.optLong("t"), it.optString("m", FocusModes.DEFAULT_ID), it.optString("g", ""), it.optInt("n")) }
            }
        } catch (e: JSONException) {
            emptyList()
        }
    }
}
