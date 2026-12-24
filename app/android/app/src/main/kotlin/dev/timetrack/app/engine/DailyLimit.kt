package dev.timetrack.app.engine

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import dev.timetrack.app.R
import dev.timetrack.app.focus.NoticeText
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import org.json.JSONException
import dev.timetrack.app.focus.PhoneApps
import org.json.JSONObject

/** What the limit check needs from the cached snapshot (protocol/README.md). */
data class SnapshotFacts(
    val todayDate: String?,
    val distractingS: Long?,
    val coveredUntilMs: Long?,
    val dayStartHour: Int,
    /** package → category score; null from a laptop that does not send phone_apps. */
    val scores: Map<String, Double>?,
    /** Seconds; null when the laptop turned the line off. */
    val limitS: Long?,
) {
    companion object {
        fun parse(json: String?): SnapshotFacts? {
            if (json == null) return null
            return try {
                val j = JSONObject(json)
                val today = j.optJSONObject("today")
                val apps = j.optJSONArray("phone_apps")
                val scores = apps?.let { PhoneApps.fromArray(it).associate { a -> a.pkg to a.score } }
                val limits = j.optJSONObject("limits")
                SnapshotFacts(
                    todayDate = today?.optString("date")?.ifEmpty { null },
                    distractingS = today?.takeIf { it.has("distracting_s") && !it.isNull("distracting_s") }?.optLong("distracting_s"),
                    coveredUntilMs = j.takeIf { it.has("phone_covered_until") && !it.isNull("phone_covered_until") }
                        ?.optLong("phone_covered_until"),
                    dayStartHour = j.optInt("day_start_hour", 0),
                    scores = scores,
                    limitS = when {
                        limits == null -> DailyLimit.DEFAULT_LIMIT_S
                        !limits.has("distracting_s") || limits.isNull("distracting_s") -> null
                        else -> limits.optLong("distracting_s")
                    },
                )
            } catch (e: JSONException) {
                null
            }
        }
    }
}

/**
 * The daily distracting line: one quiet notification the first time a logical day's distracting
 * time crosses it. Distracting time is the laptop's (snapshot from today) plus this phone's since
 * the laptop last saw it, or, when the laptop has nothing for today, this phone's alone; phone
 * apps are scored with the snapshot's phone_apps. Today's meter on the phone uses the same rule.
 */
object DailyLimit {
    const val DEFAULT_LIMIT_S = 3600L
    private const val CHANNEL = "limit"
    const val NOTIFICATION_ID = 2

    fun logicalDay(nowMs: Long, zone: ZoneId, startHour: Int): LocalDate =
        Instant.ofEpochMilli(nowMs).atZone(zone).minusHours(startHour.toLong()).toLocalDate()

    fun dayStartMs(nowMs: Long, zone: ZoneId, startHour: Int): Long =
        logicalDay(nowMs, zone, startHour).atTime(startHour, 0).atZone(zone).toInstant().toEpochMilli()

    /** Seconds of distracting time today, or null when it can't be told (no scores, no laptop number). */
    fun distractingToday(facts: SnapshotFacts?, nowMs: Long, zone: ZoneId, phoneSince: (Long) -> List<AppDay>): Long? {
        val startHour = facts?.dayStartHour ?: 0
        val today = logicalDay(nowMs, zone, startHour).toString()
        val dayStart = dayStartMs(nowMs, zone, startHour)
        val scores = facts?.scores
        fun phoneFrom(from: Long): Long? = scores?.let { s ->
            phoneSince(from).filter { (s[it.pkg] ?: 0.0) < 0 }.sumOf { it.seconds }
        }
        if (facts != null && facts.todayDate == today && facts.distractingS != null) {
            return facts.distractingS + (phoneFrom(maxOf(facts.coveredUntilMs ?: dayStart, dayStart)) ?: 0L)
        }
        return phoneFrom(dayStart)
    }

    fun shouldNotify(distractingS: Long?, limitS: Long?, lastNotifyDay: String?, today: String): Boolean =
        distractingS != null && limitS != null && limitS > 0 && distractingS >= limitS && lastNotifyDay != today

    /** "1h 02m", "45m". */
    fun hm(seconds: Long): String {
        val m = (seconds + 30) / 60
        return if (m < 60) "${m}m" else "${m / 60}h ${(m % 60).toString().padStart(2, '0')}m"
    }

    /** The line itself: "1h", "45m", "1h 30m". */
    fun line(limitS: Long): String = if (limitS % 3600 == 0L) "${limitS / 3600}h" else hm(limitS)

    /**
     * Run from the periodic sync and local workers; remembers the day it notified so each day gets
     * one at most. Synchronized because both workers can run at once.
     */
    @Synchronized
    fun check(ctx: Context, state: EngineState, snapshotJson: String?, nowMs: Long) {
        // without a snapshot there are no scores, so distracting time can't be told
        val facts = SnapshotFacts.parse(snapshotJson) ?: return
        val limit = facts.limitS ?: return
        val zone = ZoneId.systemDefault()
        val today = logicalDay(nowMs, zone, facts.dayStartHour).toString()
        if (state.lastLimitNotifyDay == today) return
        try {
            val distracting = distractingToday(facts, nowMs, zone) { from -> PhoneUsage.day(ctx, from, nowMs).apps }
            if (!shouldNotify(distracting, limit, state.lastLimitNotifyDay, today)) return
            if (dev.timetrack.app.focus.Chill.active(ctx, nowMs)) {
                state.lastLimitNotifyDay = today // passed while chilling: quiet for today
                return
            }
            if (post(ctx, NoticeText.limitTitle(limit), NoticeText.limitText(distracting!!))) state.lastLimitNotifyDay = today
        } catch (e: RuntimeException) {
            // a usage-stats or notification hiccup must not fail the sync; the next run tries again
        }
    }

    private fun post(ctx: Context, title: String, text: String): Boolean {
        if (Build.VERSION.SDK_INT >= 33 &&
            ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return false
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return false
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Daily distracting line", NotificationManager.IMPORTANCE_LOW))
        val open = ctx.packageManager.getLaunchIntentForPackage(ctx.packageName)
            ?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        val pi = open?.let { PendingIntent.getActivity(ctx, 0, it, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT) }
        val n = Notification.Builder(ctx, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_still)
            .setContentTitle(title)
            .setContentText(text)
            .setContentIntent(pi)
            .setAutoCancel(true)
            .setOnlyAlertOnce(true)
            .build()
        nm.notify(NOTIFICATION_ID, n)
        return true
    }
}
