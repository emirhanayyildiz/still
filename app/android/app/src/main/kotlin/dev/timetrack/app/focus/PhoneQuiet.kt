package dev.timetrack.app.focus

import dev.timetrack.app.engine.RawEvent
import java.time.Instant
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZonedDateTime

/**
 * The night's longest stretch with no app in front, from usage events. It says the phone was left
 * alone, not that anyone slept. Free of Android, so it runs as a JVM test.
 */
object PhoneQuiet {
    private const val RESUMED = 1
    private const val PAUSED = 2
    private val ENDS_ALL = setOf(16, 17, 26, 27) // screen off, keyguard shown, shutdown, startup
    private val FROM = LocalTime.of(20, 0)
    private val TO = LocalTime.NOON

    /** Before this the night is not over yet, so there is nothing to say about it. */
    private val NIGHT_OVER = LocalTime.of(4, 0)

    /** 20:00 yesterday to noon today (or [now] if earlier); null before 04:00. */
    fun window(now: Long, zone: ZoneId): Pair<Long, Long>? {
        val here = Instant.ofEpochMilli(now).atZone(zone)
        if (here.toLocalTime() < NIGHT_OVER) return null
        val today = here.toLocalDate()
        fun ms(t: ZonedDateTime) = t.toInstant().toEpochMilli()
        return ms(ZonedDateTime.of(today.minusDays(1), FROM, zone)) to minOf(now, ms(ZonedDateTime.of(today, TO, zone)))
    }

    /**
     * Whole minutes of the longest gap inside [from]..[to]; null when there are no events to judge by.
     * [events] should start some hours before [from], so an app already in front is seen. Only a
     * pause ends an app's screen: the "stopped" that follows can arrive after the same screen has
     * come back, and would end it too early.
     */
    fun longestMin(events: Iterable<RawEvent>, from: Long, to: Long): Int? {
        val list = events.filter { it.ts <= to }.sortedBy { it.ts }
        if (list.isEmpty() || to <= from) return null
        val front = HashSet<Pair<String, String?>>()
        var quietSince = from
        var longest = 0L
        for (e in list) {
            val used = front.isNotEmpty()
            when (e.type) {
                RESUMED -> {
                    if (!used) longest = maxOf(longest, e.ts - quietSince)
                    front.add(e.pkg to e.cls)
                }
                PAUSED -> front.remove(e.pkg to e.cls)
                in ENDS_ALL -> front.clear()
            }
            if (used && front.isEmpty()) quietSince = maxOf(e.ts, from)
        }
        if (front.isEmpty()) longest = maxOf(longest, to - quietSince)
        return (longest / 60_000).toInt()
    }
}
