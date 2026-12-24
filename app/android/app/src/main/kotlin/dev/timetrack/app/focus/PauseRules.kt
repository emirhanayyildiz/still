package dev.timetrack.app.focus

/** The pause screen's rules, free of Android so they run as plain JVM tests. */
object PauseRules {
    /** After "open anyway" the app is left alone this long. */
    const val COOLDOWN_MS = 5L * 60 * 1000
    const val COUNTDOWN_S = 10

    /** During a focus session "open anyway" costs more (design: 30 s instead of 10). */
    const val FOCUS_COUNTDOWN_S = 30

    /**
     * Windows that sit on top of an app without the user leaving it (notification shade, the
     * system itself). They never pause and never count as switching away.
     */
    val PASSTHROUGH = setOf(
        "com.android.systemui", "android",
        // share sheets and permission prompts pop up over the app
        "com.android.intentresolver", "com.google.android.permissioncontroller", "com.android.permissioncontroller",
    )

    /** Back in the same app within this long, through anything but a home screen, is one visit (as PhoneSince). */
    const val SAME_VISIT_MS = 30_000L

    /** The weekend bypass: with it on, Saturday and Sunday never pause. */
    fun bypassed(weekendBypass: Boolean, day: java.time.DayOfWeek): Boolean =
        weekendBypass && (day == java.time.DayOfWeek.SATURDAY || day == java.time.DayOfWeek.SUNDAY)

    /** Whether the pause screen may show at [nowMs] (local zone): the switch is on and today is not bypassed. */
    fun active(pauseOn: Boolean, weekendBypass: Boolean, nowMs: Long, zone: java.time.ZoneId = java.time.ZoneId.systemDefault(),
               chilling: Boolean = false): Boolean =
        pauseOn && !chilling && !bypassed(weekendBypass, java.time.Instant.ofEpochMilli(nowMs).atZone(zone).dayOfWeek)
}

/**
 * Decides, for each foreground window change, whether to show the pause screen.
 *
 * Only a switch into a distracting app pauses: windows and dialogs inside the app it is already
 * in do not. Our own windows and [PauseRules.PASSTHROUGH] ones are ignored entirely, so the pause
 * screen itself or the notification shade does not count as leaving the app.
 */
class PauseTracker(private val own: String) {
    private var last: String? = null
    private var leftAt: Pair<String, Long>? = null // the app we last switched away from, not via a home screen
    private val allowedUntil = HashMap<String, Long>()

    @Synchronized
    fun onForeground(
        pkg: String,
        nowMs: Long,
        enabled: Boolean,
        distracting: Set<String>,
        launchers: Set<String> = emptySet(),
        passthrough: Set<String> = PauseRules.PASSTHROUGH,
    ): Boolean {
        if (pkg == own || pkg in passthrough) return false
        val prev = last
        if (pkg == prev) return false
        last = pkg
        val back = leftAt?.let { (p, t) -> p == pkg && nowMs - t <= PauseRules.SAME_VISIT_MS } == true
        leftAt = if (pkg in launchers || prev == null) null else prev to nowMs
        if (back || !enabled) return false
        if (pkg in launchers || pkg !in distracting) return false
        return (allowedUntil[pkg] ?: Long.MIN_VALUE) <= nowMs
    }

    /** "open anyway": leave [pkg] alone for [PauseRules.COOLDOWN_MS]. */
    @Synchronized
    fun allow(pkg: String, nowMs: Long) {
        allowedUntil[pkg] = nowMs + PauseRules.COOLDOWN_MS
        allowedUntil.entries.removeAll { it.value <= nowMs }
    }

    /** A focus session starts: an earlier "open anyway" does not carry into it. */
    @Synchronized
    fun clearAllowed() {
        allowedUntil.clear()
    }

    /** Screen off: the next app shown counts as a fresh open. */
    @Synchronized
    fun reset() {
        last = null
        leftAt = null
    }
}
