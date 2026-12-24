package dev.timetrack.app.focus

/** Where a focus session stands at a moment. */
enum class Phase { IDLE, FOCUS, BREAK, PAUSED }

/** What [SessionRules.advance] asks the Android side to do once. */
enum class SessionEffect {
    /** The focus block just ended and its break is running: post the break notice. */
    BREAK_STARTED,

    /** Ask the laptop for its numbers and post the session summary. */
    SUMMARY,

    /** A paused block ran out its 15 minutes and was ended: post the notice once. */
    PAUSE_ENDED,

    /** The break just ended: post "back to work". */
    BACK_TO_WORK,
}

/**
 * One phone focus session and the break after it, as kept in prefs. All times are epoch ms;
 * 0 means "none". The break end is fixed when the session starts, so the phase is known from the
 * clock alone, even if no alarm ever fired (phone off, app killed).
 */
data class Session(
    val startMs: Long = 0,
    val endMs: Long = 0,
    val minutes: Int = 0,
    /** This session only: no "open anyway" on the pause screen. */
    val strict: Boolean = false,
    val breakUntil: Long = 0,
    /** "+5 min" was used for this break. */
    val extended: Boolean = false,
    /** The break notice (and summary) for this session were handled. */
    val breakNotified: Boolean = false,
    /** The "back to work" notice for this session was handled. */
    val backNotified: Boolean = false,
    /** The end-of-session "next step" question has not been answered or skipped yet. */
    val needsNote: Boolean = false,
    /** The block is paused since this time (0 = running). [endMs] is stale until it resumes. */
    val pausedAt: Long = 0,
    /** Total time this block spent paused, so "focused so far" stays honest. */
    val pausedMs: Long = 0,
    /** When "stop" ended the block (0 = it did not), so a quick undo can bring it back. */
    val stoppedAt: Long = 0,
    /** A [FocusModes] id; old saved sessions have none and count as CUSTOM. */
    val mode: String = FocusModes.DEFAULT_ID,
    /** The one-line "why" typed at the start; empty when none. */
    val goal: String = "",
) {
    fun phase(now: Long): Phase = when {
        pausedAt > 0 && endMs > 0 -> Phase.PAUSED
        endMs > 0 && now in startMs until endMs -> Phase.FOCUS
        breakUntil > 0 && now >= endMs && now < breakUntil -> Phase.BREAK
        else -> Phase.IDLE
    }
}

/**
 * The session rules, free of Android (design: "Evidence-based defaults"). 25 / 50 / 90 minute
 * blocks; the break scales with the block; "+5 min" once; strict only while focusing.
 */
object SessionRules {
    const val MIN_MINUTES = 5
    const val MAX_MINUTES = 180
    const val EXTEND_MS = 5L * 60_000

    /** A stop this early is a false start: no break, no question. */
    const val MIN_FOCUS_FOR_BREAK_MS = 5L * 60_000

    /** A notice found this late (phone was off) is not worth posting any more. */
    const val STALE_MS = 15L * 60_000

    /** The summary needs a fresh laptop snapshot; past this the moment has gone. */
    const val SUMMARY_WITHIN_MS = 30L * 60_000

    /** 5 min after ≤ 25, 8 after ≤ 50, 10 after longer blocks. */
    fun breakMinutes(focusMinutes: Int, mode: String = FocusModes.DEFAULT_ID): Int =
        FocusModes.byId(mode).breakMinutes(focusMinutes)

    fun standardBreak(focusMinutes: Int): Int = when {
        focusMinutes <= 25 -> 5
        focusMinutes <= 50 -> 8
        else -> 10
    }

    fun start(now: Long, minutes: Int, strict: Boolean, mode: String = FocusModes.DEFAULT_ID, goal: String = ""): Session {
        require(minutes in MIN_MINUTES..MAX_MINUTES) { "minutes must be $MIN_MINUTES..$MAX_MINUTES" }
        val end = now + minutes * 60_000L
        val m = FocusModes.byId(mode)
        return Session(
            startMs = now, endMs = end, minutes = minutes, strict = strict,
            breakUntil = end + breakMinutes(minutes, m.id) * 60_000L,
            mode = m.id, goal = FocusModes.cleanGoal(goal),
        )
    }

    /**
     * "stop": during focus, ends the block now and starts a break scaled to the minutes actually
     * focused (none for a false start); during a break, ends the break without "back to work".
     */
    fun stop(s: Session, now: Long): Session = when (s.phase(now)) {
        Phase.PAUSED -> {
            // the block ended when it was paused; the break starts now
            val focused = s.pausedAt - s.startMs - s.pausedMs
            val base = s.copy(pausedAt = 0, endMs = s.pausedAt)
            if (focused >= MIN_FOCUS_FOR_BREAK_MS) {
                base.copy(breakUntil = now + breakMinutes((focused / 60_000).toInt(), s.mode) * 60_000L, stoppedAt = now)
            } else {
                base.copy(breakUntil = now, breakNotified = true, backNotified = true, stoppedAt = now)
            }
        }
        Phase.FOCUS -> {
            val focused = now - s.startMs - s.pausedMs
            if (focused >= MIN_FOCUS_FOR_BREAK_MS) {
                val mins = (focused / 60_000).toInt()
                s.copy(endMs = now, breakUntil = now + breakMinutes(mins, s.mode) * 60_000L, stoppedAt = now)
            } else {
                s.copy(endMs = now, breakUntil = now, breakNotified = true, backNotified = true, stoppedAt = now)
            }
        }
        Phase.BREAK -> s.copy(breakUntil = now, backNotified = true)
        Phase.IDLE -> s
    }

    /** "undo" after stop works this long. */
    const val UNDO_MS = 15_000L

    /**
     * Takes back a "stop" made moments ago: the block runs on with [leftMs] to go, as if the gap had
     * been a pause. Anything else (too late, still running, never stopped) changes nothing.
     */
    fun undoStop(s: Session, leftMs: Long, now: Long): Session {
        val p = s.phase(now)
        if (p == Phase.FOCUS || p == Phase.PAUSED || s.stoppedAt <= 0 || now - s.stoppedAt > UNDO_MS || now < s.stoppedAt) return s
        if (leftMs <= 0) return s
        val gap = maxOf(0L, now - s.endMs)
        return s.copy(
            endMs = now + leftMs, breakUntil = now + leftMs + breakMinutes(s.minutes, s.mode) * 60_000L,
            pausedAt = 0, pausedMs = s.pausedMs + gap, stoppedAt = 0,
            breakNotified = false, backNotified = false, needsNote = false,
        )
    }

    /** A paused block this long is ended, not left hanging. */
    const val PAUSE_LIMIT_MS = 15L * 60_000

    /** Freezes the remaining time of a running block. Only focus can pause; pausing twice changes nothing. */
    fun pause(s: Session, now: Long): Session = if (s.phase(now) == Phase.FOCUS) s.copy(pausedAt = now) else s

    /**
     * Resumes a paused block with the time that was left. Past [PAUSE_LIMIT_MS] it is ended instead
     * (as [advance] would have). A clock that went backwards counts as no time paused.
     */
    fun resume(s: Session, now: Long): Session {
        if (s.phase(now) != Phase.PAUSED) return s
        if (now - s.pausedAt >= PAUSE_LIMIT_MS) return endPaused(s)
        val shift = maxOf(0L, now - s.pausedAt)
        return s.copy(endMs = s.endMs + shift, breakUntil = s.breakUntil + shift, pausedAt = 0, pausedMs = s.pausedMs + shift)
    }

    /** The block, paused, is over now: it ended when it was paused, and its break starts at the limit. */
    private fun endPaused(s: Session): Session = stop(s, s.pausedAt + PAUSE_LIMIT_MS)

    /** "+5 min" on the break, once. */
    fun extend(s: Session, now: Long): Session =
        if (s.phase(now) == Phase.BREAK && !s.extended) s.copy(breakUntil = s.breakUntil + EXTEND_MS, extended = true) else s

    fun setStrict(s: Session, now: Long, strict: Boolean): Session =
        if (s.phase(now) == Phase.FOCUS) s.copy(strict = strict) else s

    /**
     * Moves the session past whatever edges [now] has crossed, once each. Safe to call any number
     * of times: each notice is marked handled the first time, so alarms, workers and app opens
     * calling it together post nothing twice.
     */
    fun advance(s: Session, now: Long): Pair<Session, List<SessionEffect>> {
        var out = s
        val effects = ArrayList<SessionEffect>()
        if (s.phase(now) == Phase.PAUSED && now - s.pausedAt >= PAUSE_LIMIT_MS) {
            out = endPaused(s)
            effects.add(SessionEffect.PAUSE_ENDED)
        }
        if (out.endMs > 0 && now >= out.endMs && !out.breakNotified) {
            out = out.copy(breakNotified = true, needsNote = true)
            if (now < out.breakUntil) effects.add(SessionEffect.BREAK_STARTED)
            if (now - out.endMs <= SUMMARY_WITHIN_MS) effects.add(SessionEffect.SUMMARY)
        }
        if (out.breakUntil > 0 && now >= out.breakUntil && out.breakNotified && !out.backNotified) {
            out = out.copy(backNotified = true)
            if (now - out.breakUntil <= STALE_MS) effects.add(SessionEffect.BACK_TO_WORK)
        }
        return out to effects
    }

    /** The next edge to wake up for: the end of focus or of the break; null when idle. */
    fun nextAlarm(s: Session, now: Long): Long? =
        if (s.pausedAt > 0 && s.endMs > 0) s.pausedAt + PAUSE_LIMIT_MS // paused: only the limit
        else listOf(s.endMs, s.breakUntil).filter { it > now }.minOrNull()

    /** Do Not Disturb belongs to the focus block only; breaks and idle get the user's own setting. */
    fun wantsDnd(s: Session, now: Long): Boolean = s.phase(now) == Phase.FOCUS

    /** The pause screen's wait: longer while focusing, so "open anyway" costs more. */
    fun countdownS(s: Session, now: Long): Int =
        if (s.phase(now) == Phase.FOCUS) PauseRules.FOCUS_COUNTDOWN_S else PauseRules.COUNTDOWN_S

    /** Strict removes "open anyway", only during the block it was set for. */
    fun openAnyway(s: Session, now: Long): Boolean = !(s.strict && s.phase(now) == Phase.FOCUS)

    /** A phone-free break idea (walk / window / stretch), the same one for the whole break. */
    fun suggestion(s: Session): String {
        val list = FocusModes.byId(s.mode).suggestions
        return list[((s.startMs / 1000) % list.size).toInt()]
    }
}
