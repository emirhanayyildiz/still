package dev.timetrack.app.focus

import dev.timetrack.app.engine.RawEvent

/**
 * Which app came to the front, read from usage events instead of an accessibility service
 * (UPI and banking apps refuse to run while an unknown accessibility service is on).
 *
 * Fed the events since the last poll; reports each app that resumed, in order, so a quick
 * A → B → A between two polls is still seen as a switch into B and back. The newest event's
 * time is kept so the next poll reads only what is new.
 */
class ForegroundPoll(startMs: Long) {
    /** Query usage events from here (inclusive); events already seen are skipped. */
    var sinceMs: Long = startMs
        private set
    private var seenUpTo = startMs

    // (package, type) of the events already seen at exactly [seenUpTo]: a new event can share that
    // millisecond with an old one, so time alone cannot tell them apart
    private val seenAtEdge = HashSet<Pair<String, Int>>()

    /** Packages that resumed in [events] (oldest first), skipping repeats of the same app. */
    fun next(events: Iterable<RawEvent>): List<String> {
        val out = ArrayList<String>()
        for (e in events.sortedBy { it.ts }) {
            if (e.ts < seenUpTo) continue
            if (e.ts == seenUpTo && (e.pkg to e.type) in seenAtEdge) continue
            if (e.type != RESUMED || e.pkg.isEmpty()) continue
            if (out.lastOrNull() != e.pkg) out.add(e.pkg)
        }
        val newest = events.maxOfOrNull { it.ts }
        if (newest != null && newest >= seenUpTo) {
            if (newest > seenUpTo) {
                seenUpTo = newest
                seenAtEdge.clear()
            }
            for (e in events) if (e.ts == newest) seenAtEdge.add(e.pkg to e.type)
            sinceMs = seenUpTo
        }
        return out
    }

    companion object {
        const val RESUMED = 1 // ACTIVITY_RESUMED == MOVE_TO_FOREGROUND
        const val POLL_MS = 1000L
    }
}
