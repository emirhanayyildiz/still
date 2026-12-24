package dev.timetrack.app.focus

import java.time.ZonedDateTime

/**
 * A daily window in local minutes of the day, e.g. 22:00–08:00 = (1320, 480). The start minute is
 * inside, the end minute is outside. It may cross midnight; start == end is an empty window.
 */
data class GreyWindow(val startMin: Int, val endMin: Int) {
    init {
        require(startMin in 0 until DAY_MIN && endMin in 0 until DAY_MIN) { "minutes must be 0..1439" }
    }

    val empty: Boolean get() = startMin == endMin

    fun inside(minuteOfDay: Int): Boolean = when {
        empty -> false
        startMin < endMin -> minuteOfDay in startMin until endMin
        else -> minuteOfDay >= startMin || minuteOfDay < endMin
    }

    fun inside(t: ZonedDateTime): Boolean = inside(t.hour * 60 + t.minute)

    /** The next start or end strictly after [now], in [now]'s zone; null for an empty window. */
    fun nextTransition(now: ZonedDateTime): ZonedDateTime? {
        if (empty) return null
        val today = now.toLocalDate()
        var best: ZonedDateTime? = null
        for (d in 0L..1L) for (m in intArrayOf(startMin, endMin)) {
            // atZone moves a time inside a DST gap forward, so the alarm still fires
            val t = today.plusDays(d).atTime(m / 60, m % 60).atZone(now.zone)
            if (t.isAfter(now) && (best == null || t.isBefore(best))) best = t
        }
        return best
    }

    companion object {
        const val DAY_MIN = 24 * 60
        val DEFAULT = GreyWindow(22 * 60, 8 * 60)
    }
}

/** Android's secure settings, or a map in tests. */
interface SecureSettings {
    fun get(key: String): String?
    fun put(key: String, value: String)
}

/** What grey hours remember: whether it turned grey on, and what it found before. */
interface GreyMemory {
    var applied: Boolean
    var prevEnabled: String?
    var prevMode: String?
}

/**
 * Turns the colour-correction monochromacy filter on or off, remembering the user's own setting.
 * Safe to call any number of times: the previous values are saved only when grey is switched on
 * from off, so a repeat call can never save our own grey as "previous".
 */
object GreyApplier {
    const val ENABLED = "accessibility_display_daltonizer_enabled"
    const val MODE = "accessibility_display_daltonizer"
    const val MONOCHROMACY = "0"

    fun reconcile(want: Boolean, s: SecureSettings, m: GreyMemory) {
        if (want && !m.applied) {
            m.prevEnabled = s.get(ENABLED)
            m.prevMode = s.get(MODE)
            m.applied = true
            try {
                s.put(ENABLED, "1")
                s.put(MODE, MONOCHROMACY)
            } catch (e: RuntimeException) {
                // e.g. the permission was revoked: put back what we can and forget we applied
                val prev = m.prevEnabled
                m.applied = false
                m.prevEnabled = null
                m.prevMode = null
                runCatching { s.put(ENABLED, prev ?: "0") }
                throw e
            }
        } else if (!want && m.applied) {
            restore(s, m)
        }
    }

    private fun restore(s: SecureSettings, m: GreyMemory) {
        s.put(ENABLED, m.prevEnabled ?: "0")
        m.prevMode?.let { s.put(MODE, it) }
        m.applied = false
        m.prevEnabled = null
        m.prevMode = null
    }
}
