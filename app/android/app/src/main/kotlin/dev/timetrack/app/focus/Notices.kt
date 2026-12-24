package dev.timetrack.app.focus

import dev.timetrack.app.engine.DailyLimit

/** Which face the one session notification is wearing. */
enum class NoticeKind { FOCUS, PAUSED, BREAK, DONE }

data class Notice(
    val kind: NoticeKind,
    val title: String,
    val text: String,
    /** A phase edge the user should hear; everything else replaces the notice silently. */
    val loud: Boolean = false,
    /** The expanded body, when there is more to say than [text]. */
    val more: String? = null,
)

/** What to do with the session notification after looking at the session. */
sealed interface NoticeStep {
    data object Keep : NoticeStep
    data object Cancel : NoticeStep
    data class Post(val notice: Notice) : NoticeStep
}

/** Titles and short lines for the app's notifications; free of Android. */
object NoticeText {
    const val WATCHING = "Watching apps"

    /** "SHIP · fix bug". */
    fun title(mode: String, goal: String): String {
        val tag = FocusModes.tag(mode, goal)
        return if (tag == FocusModes.DEFAULT_ID) "Focus block" else tag
    }

    fun limitTitle(limitS: Long): String = "Past your ${DailyLimit.line(limitS)} line"

    fun limitText(distractingS: Long): String = "${DailyLimit.hm(distractingS)} distracting today"

    fun staleTitle(usageAccess: Boolean): String = if (usageAccess) "No sync for a day" else "Screen time is off"
}

/**
 * A focus block is one notification that changes with the phase: focus countdown, paused, break
 * countdown, then a done notice that stays until it is swiped away.
 */
object SessionNotices {
    /**
     * After a reconcile: [s] is already advanced to [now], [effects] is what just happened, [shown]
     * is the notice that is up (null if none). [summary] is the laptop's line for this block.
     */
    fun step(s: Session, now: Long, effects: List<SessionEffect>, shown: NoticeKind?, summary: String?, heldS: Long): NoticeStep {
        val pausedOut = SessionEffect.PAUSE_ENDED in effects
        val running = shown == NoticeKind.FOCUS || shown == NoticeKind.PAUSED
        return when (s.phase(now)) {
            Phase.FOCUS -> NoticeStep.Post(Notice(NoticeKind.FOCUS, NoticeText.title(s.mode, s.goal), "focus"))
            Phase.PAUSED -> NoticeStep.Post(Notice(NoticeKind.PAUSED, NoticeText.title(s.mode, s.goal), "paused"))
            Phase.BREAK -> when {
                SessionEffect.BREAK_STARTED in effects -> NoticeStep.Post(onBreak(s, summary, heldS, pausedOut, loud = true))
                // the countdown is still up though the block is over: an edge that failed to post
                running -> NoticeStep.Post(onBreak(s, summary, heldS))
                // already right, or swiped away
                else -> NoticeStep.Keep
            }
            Phase.IDLE -> when {
                SessionEffect.BACK_TO_WORK in effects -> NoticeStep.Post(done(s, "break over", summary, loud = true))
                pausedOut -> NoticeStep.Post(done(s, "ended: paused over 15 min", summary, loud = true))
                // a countdown left over from a block or break that is gone; a done notice stays
                shown != null && shown != NoticeKind.DONE -> NoticeStep.Cancel
                else -> NoticeStep.Keep
            }
        }
    }

    /** The break: what to do with it, and "+5 min" on the notice until it is used. */
    fun onBreak(s: Session, summary: String?, heldS: Long, pausedOut: Boolean = false, loud: Boolean = false): Notice {
        val text = (if (pausedOut) "paused too long · " else "") + "break: ${SessionRules.suggestion(s)}"
        val more = listOfNotNull(text, summary, if (heldS >= 60) "notifications held for ${PauseLine.mins(heldS)}" else null)
        return Notice(NoticeKind.BREAK, NoticeText.title(s.mode, s.goal), text, loud, more.takeIf { it.size > 1 }?.joinToString("\n"))
    }

    /**
     * The laptop's line for the block that started at [startMs] has arrived: the notice to replace
     * quietly, or null to leave things be. It never covers a running block, never speaks for an
     * older one, and never puts up a notice that is not there (that one would ring).
     */
    fun withSummary(s: Session, now: Long, shown: NoticeKind?, startMs: Long, summary: String, heldS: Long): Notice? {
        if (s.startMs != startMs) return null
        return when (s.phase(now)) {
            Phase.BREAK -> if (shown == NoticeKind.BREAK) onBreak(s, summary, heldS) else null
            Phase.IDLE -> if (shown == NoticeKind.DONE) done(s, "break over", summary) else null
            Phase.FOCUS, Phase.PAUSED -> null
        }
    }

    private fun done(s: Session, what: String, summary: String?, loud: Boolean = false) =
        Notice(NoticeKind.DONE, NoticeText.title(s.mode, s.goal), listOfNotNull(what, summary).joinToString(" · "), loud)
}
