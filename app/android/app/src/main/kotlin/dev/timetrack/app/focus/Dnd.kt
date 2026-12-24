package dev.timetrack.app.focus

/** Android's interruption filter (NotificationManager), or a field in tests. */
interface InterruptionFilter {
    fun get(): Int
    fun set(filter: Int)
}

/** What the session's Do Not Disturb remembers: whether it switched DND on, and what it found. */
interface DndMemory {
    var applied: Boolean
    var prev: Int?
}

/**
 * Priority-only Do Not Disturb for a focus block, putting the user's own filter back after.
 * Like [GreyApplier] it is safe to call any number of times: the previous filter is saved only
 * when it switches DND on from "all", so a repeat call can never save our own DND as "previous".
 * If the user already had DND on, it is left alone; if they change it during the session, their
 * change is kept at the end.
 */
object DndApplier {
    // NotificationManager.INTERRUPTION_FILTER_*
    const val ALL = 1
    const val PRIORITY = 2

    fun reconcile(want: Boolean, f: InterruptionFilter, m: DndMemory) {
        if (want && !m.applied) {
            val current = f.get()
            if (current != ALL) return // DND already on (or unknown): theirs, not ours
            m.prev = current
            m.applied = true
            try {
                f.set(PRIORITY)
            } catch (e: RuntimeException) {
                m.applied = false
                m.prev = null
                throw e
            }
        } else if (!want && m.applied) {
            val prev = m.prev ?: ALL
            m.applied = false
            m.prev = null
            if (f.get() == PRIORITY) f.set(prev)
        }
    }
}
