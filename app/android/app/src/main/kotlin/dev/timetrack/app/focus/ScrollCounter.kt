package dev.timetrack.app.focus

import java.time.Instant
import java.time.ZoneId

/** The pill's animal by swipes in this visit, and its text. Free of Android, so JVM-tested. */
object ScrollPill {
    /** One rung of the ladder: its raw GIF resource name and a text emoji of the same animal. */
    data class Stage(val from: Int, val resource: String, val emoji: String)

    /** The last stage whose [Stage.from] is reached wins; the one place the thresholds live. */
    val LADDER = listOf(
        Stage(0, "scroll_owl", "🦉"), // owl
        Stage(50, "scroll_cat_face", "😺"), // cat face
        Stage(100, "scroll_panda", "🐼"), // panda
    )

    fun stage(swipes: Int): Stage = LADDER.last { swipes >= it.from }

    /** "27 · 3:05": swipes this visit and how long the visit has lasted (the animal is drawn beside it). */
    fun text(swipes: Int, elapsedMs: Long): String {
        val s = (maxOf(0L, elapsedMs) / 1000).toInt()
        return "$swipes · ${s / 60}:${(s % 60).toString().padStart(2, '0')}"
    }
}

/**
 * Counts swipes in a distracting app from touch-down events (an estimate of reels scrolled, not an
 * exact number: every touch counts, taps included, 400 ms apart at most once). A visit is one stay
 * in an app; coming back to the same app within [AWAY_MS] continues it, anything later starts a
 * new one. Today's total is kept across visits and apps, and starts over on a new day.
 * Thread-safe: touches come from the main thread, foreground changes from the watcher's.
 */
class ScrollCounter(
    private val zone: ZoneId = ZoneId.systemDefault(),
    private var day: Long = -1,
    private var today: Int = 0,
) {
    private var pkg: String? = null
    private var visibleNow = false
    private var leftAt = 0L
    private var lastCount = Long.MIN_VALUE / 2 // far in the past, without overflowing the subtraction
    private var swipes = 0
    private var visitStart = 0L

    @Synchronized
    fun todayTotal(nowMs: Long): Int = if (dayOf(nowMs) == day) today else 0

    /** The day of the stored total, for saving it. */
    @Synchronized
    fun storedDay(): Long = day

    /**
     * The distracting app in front now, or null when none is (home, another app, screen off).
     * Call it on every poll; it starts, continues or ends visits.
     */
    @Synchronized
    fun onForeground(pkgNow: String?, nowMs: Long) {
        if (pkgNow != null) {
            val continues = pkg == pkgNow && (visibleNow || nowMs - leftAt <= AWAY_MS)
            if (!continues) {
                pkg = pkgNow
                swipes = 0
                visitStart = nowMs
            }
            visibleNow = true
        } else if (visibleNow) {
            visibleNow = false
            leftAt = nowMs
        }
    }

    /** One touch-down; true when it counted as a swipe. */
    @Synchronized
    fun onTouch(nowMs: Long): Boolean {
        if (!visibleNow || nowMs - lastCount < DEBOUNCE_MS) return false
        lastCount = nowMs
        swipes++
        val d = dayOf(nowMs)
        if (d != day) {
            day = d
            today = 0
        }
        today++
        return true
    }

    @Synchronized
    fun visitSwipes(): Int = swipes

    @Synchronized
    fun visitElapsedMs(nowMs: Long): Long = if (pkg == null) 0 else nowMs - visitStart

    @Synchronized
    fun visible(): Boolean = visibleNow

    private fun dayOf(nowMs: Long): Long = Instant.ofEpochMilli(nowMs).atZone(zone).toLocalDate().toEpochDay()

    companion object {
        const val DEBOUNCE_MS = 400L
        const val AWAY_MS = 30_000L
    }
}
