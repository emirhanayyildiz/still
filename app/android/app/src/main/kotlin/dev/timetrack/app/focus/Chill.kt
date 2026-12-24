package dev.timetrack.app.focus

import android.content.Context

/**
 * Chill mode: a set time with no pause screen and no limit notification, for when the phone is
 * meant to be fun. It is not a focus block and counts nothing; it just ends by itself, so there is
 * no alarm to heal: everything compares the end time with the clock.
 */
object Chill {
    const val MIN = 5
    const val MAX = 240

    fun active(untilMs: Long, nowMs: Long): Boolean = untilMs > nowMs

    fun left(untilMs: Long, nowMs: Long): Long = (untilMs - nowMs).coerceAtLeast(0)

    fun clampMinutes(minutes: Int): Int = minutes.coerceIn(MIN, MAX)

    fun until(ctx: Context): Long = Focus.prefs(ctx).getLong("chillUntil", 0)

    fun active(ctx: Context, nowMs: Long = System.currentTimeMillis()): Boolean = active(until(ctx), nowMs)

    fun start(ctx: Context, minutes: Int, nowMs: Long = System.currentTimeMillis()) {
        Focus.prefs(ctx).edit().putLong("chillUntil", nowMs + clampMinutes(minutes) * 60_000L).apply()
    }

    fun stop(ctx: Context) {
        Focus.prefs(ctx).edit().remove("chillUntil").apply()
    }

    /** What the app shows: the end time while chilling, else null. */
    fun state(ctx: Context, nowMs: Long = System.currentTimeMillis()): Map<String, Any?> {
        val u = until(ctx)
        return mapOf("untilMs" to if (active(u, nowMs)) u else null)
    }
}
