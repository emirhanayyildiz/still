package dev.timetrack.app.focus

import android.Manifest
import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import dev.timetrack.app.R
import dev.timetrack.app.engine.Engines
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * The phone's focus session, kept in prefs so it runs with the laptop offline. [reconcile] is the
 * one entry point, as with grey hours: the alarm at each edge, boot, the 15-minute workers, the app
 * opening and every change call it, so a missed alarm heals itself (DND back off, notices posted).
 */
object Sessions {
    const val ACTION_TICK = "dev.timetrack.app.SESSION_TICK"
    const val ACTION_EXTEND = "dev.timetrack.app.SESSION_EXTEND"
    private const val CHANNEL = "focus"
    // Every notification id in the app, so none can collide: sync 1, daily limit 2, pause watcher 3.
    /** The one notice for a focus block: countdown, paused, break, done. See [SessionNotices]. */
    const val NOTE_SESSION = 8
    /** Which [NoticeKind] is up, carried on the notification itself. */
    private const val EXTRA_KIND = "noticeKind"
    private const val CHANNEL_RUNNING = "focus_running"
    private const val SUMMARY_WORK = "session-summary"

    /** Request codes; grey hours uses 0. */
    private const val RC_TICK = 10
    private const val RC_EXTEND = 11
    private const val RC_OPEN = 12

    private fun prefs(ctx: Context): SharedPreferences = Focus.prefs(ctx)

    fun load(ctx: Context): Session {
        val p = prefs(ctx)
        return Session(
            startMs = p.getLong("sStart", 0),
            endMs = p.getLong("sEnd", 0),
            minutes = p.getInt("sMinutes", 0),
            strict = p.getBoolean("sStrict", false),
            breakUntil = p.getLong("sBreak", 0),
            extended = p.getBoolean("sExtended", false),
            breakNotified = p.getBoolean("sBreakNotified", false),
            backNotified = p.getBoolean("sBackNotified", false),
            needsNote = p.getBoolean("sNeedsNote", false),
            pausedAt = p.getLong("sPausedAt", 0),
            pausedMs = p.getLong("sPausedMs", 0),
            stoppedAt = p.getLong("sStoppedAt", 0),
            mode = FocusModes.byId(p.getString("sMode", null)).id, // old saved sessions: CUSTOM
            goal = p.getString("sGoal", "") ?: "",
        )
    }

    private fun save(ctx: Context, s: Session) {
        prefs(ctx).edit()
            .putLong("sStart", s.startMs)
            .putLong("sEnd", s.endMs)
            .putInt("sMinutes", s.minutes)
            .putBoolean("sStrict", s.strict)
            .putLong("sBreak", s.breakUntil)
            .putBoolean("sExtended", s.extended)
            .putBoolean("sBreakNotified", s.breakNotified)
            .putBoolean("sBackNotified", s.backNotified)
            .putBoolean("sNeedsNote", s.needsNote)
            .putLong("sPausedAt", s.pausedAt)
            .putLong("sPausedMs", s.pausedMs)
            .putLong("sStoppedAt", s.stoppedAt)
            .putString("sMode", s.mode)
            .putString("sGoal", s.goal)
            .commit()
    }

    fun nextStep(ctx: Context): String? = prefs(ctx).getString("nextStep", null)

    /** The answer to "next step?" (null or blank = skipped); either way the question is done. */
    @Synchronized
    fun setNextStep(ctx: Context, text: String?) {
        val t = text?.trim()?.take(500)
        prefs(ctx).edit().apply { if (t.isNullOrEmpty()) remove("nextStep") else putString("nextStep", t) }.commit()
        save(ctx, load(ctx).copy(needsNote = false))
    }

    @Synchronized
    fun start(ctx: Context, minutes: Int, strict: Boolean, mode: String = FocusModes.DEFAULT_ID, goal: String = "") {
        val m = FocusModes.byId(mode).id
        val g = FocusModes.cleanGoal(goal)
        // remembered on the phone: the last mode, and the goal per mode (a blank goal clears it)
        prefs(ctx).edit().putString("lastMode", m).apply { if (g.isEmpty()) remove("goal_$m") else putString("goal_$m", g) }.commit()
        save(ctx, SessionRules.start(System.currentTimeMillis(), minutes, strict, m, g))
        Chill.stop(ctx) // a block ends a chill
        Focus.tracker(ctx).clearAllowed()
        ctx.getSystemService(NotificationManager::class.java)?.cancel(NOTE_SESSION)
        reconcile(ctx)
    }

    @Synchronized
    fun stop(ctx: Context) {
        val now = System.currentTimeMillis()
        val s = load(ctx)
        if (s.phase(now) == Phase.BREAK) ctx.getSystemService(NotificationManager::class.java)?.cancel(NOTE_SESSION)
        save(ctx, SessionRules.stop(s, now))
        reconcile(ctx)
    }

    /** Freezes the block's time (the laptop is not told: its session keeps running). */
    @Synchronized
    fun pause(ctx: Context) {
        save(ctx, SessionRules.pause(load(ctx), System.currentTimeMillis()))
        reconcile(ctx)
    }

    @Synchronized
    fun resume(ctx: Context) {
        val before = load(ctx)
        save(ctx, SessionRules.resume(before, System.currentTimeMillis()))
        // an expired pause ends through reconcile's own notice; a resume restores alarm and DND
        reconcile(ctx)
    }

    /** Takes back a stop from the last few seconds; [leftMs] is the time the block had left. */
    @Synchronized
    fun undoStop(ctx: Context, leftMs: Long) {
        val now = System.currentTimeMillis()
        val before = load(ctx)
        val after = SessionRules.undoStop(before, leftMs, now)
        if (after == before) return
        save(ctx, after)
        ctx.getSystemService(NotificationManager::class.java)?.cancel(NOTE_SESSION)
        WorkManager.getInstance(ctx.applicationContext).cancelUniqueWork(SUMMARY_WORK)
        reconcile(ctx)
    }

    @Synchronized
    fun extend(ctx: Context) {
        val now = System.currentTimeMillis()
        val before = load(ctx)
        val after = SessionRules.extend(before, now)
        if (after == before) return
        save(ctx, after)
        post(ctx, after, SessionNotices.onBreak(after, summaryFor(ctx, after), heldS(ctx)))
        reconcile(ctx)
    }

    @Synchronized
    fun setStrict(ctx: Context, strict: Boolean) {
        val now = System.currentTimeMillis()
        val s = load(ctx)
        if (s.phase(now) == Phase.FOCUS) save(ctx, SessionRules.setStrict(s, now, strict))
        else prefs(ctx).edit().putBoolean("strictDefault", strict).apply() // the toggle on the start buttons, remembered
    }

    fun strictDefault(ctx: Context): Boolean = prefs(ctx).getBoolean("strictDefault", false)

    /** Whether the user let timetrack change Do Not Disturb (Settings → Do Not Disturb access). */
    fun dndAccess(ctx: Context): Boolean =
        ctx.getSystemService(NotificationManager::class.java)?.isNotificationPolicyAccessGranted == true

    /**
     * DND, notices and the next alarm as the clock says now. Never throws. Synchronized: alarms,
     * workers and the channel can call it at once, and the notices must go out once.
     */
    @Synchronized
    fun reconcile(ctx: Context) {
        val app = ctx.applicationContext
        try {
            val now = System.currentTimeMillis()
            val before = load(app)
            val (s, effects) = SessionRules.advance(before, now)
            save(app, s)
            if (s.breakNotified && !before.breakNotified) recordFinished(app, s)
            // first, so a failure below cannot leave the next edge without an alarm
            schedule(app, SessionRules.nextAlarm(s, now))
            applyDnd(app, SessionRules.wantsDnd(s, now), s, now)
            notice(app, s, now, effects)
            if (SessionEffect.SUMMARY in effects) enqueueSummary(app, s.startMs)
        } catch (e: RuntimeException) {
            // a notification or alarm hiccup must not break the caller; the next call tries again
        }
    }

    private fun history(ctx: Context): List<FinishedSession> = SessionHistory.parse(prefs(ctx).getString("history", null))

    /** A block that just ended joins the capped local history (a false start does not). */
    private fun recordFinished(ctx: Context, s: Session) {
        val f = SessionHistory.finished(s) ?: return
        prefs(ctx).edit().putString("history", SessionHistory.toJson(SessionHistory.record(history(ctx), f))).commit()
    }

    /** What the Focus page and DESK show. */
    fun state(ctx: Context): Map<String, Any?> {
        val now = System.currentTimeMillis()
        val s = load(ctx)
        val phase = s.phase(now)
        val (urges, held) = if (s.startMs > 0) Urges.store(ctx).countSession(s.startMs) else (0 to 0)
        return mapOf(
            "phase" to phase.name.lowercase(),
            "startMs" to s.startMs,
            "endMs" to s.endMs,
            "minutes" to s.minutes,
            "strict" to s.strict,
            "breakUntil" to s.breakUntil,
            "extended" to s.extended,
            "needsNote" to s.needsNote,
            "pausedAt" to s.pausedAt,
            "strictDefault" to strictDefault(ctx),
            "mode" to s.mode,
            "goal" to s.goal,
            "lastMode" to prefs(ctx).getString("lastMode", null),
            "modeGoals" to FocusModes.all.associate { it.id to (prefs(ctx).getString("goal_${it.id}", "") ?: "") },
            "weekByMode" to SessionHistory.weekByMode(history(ctx), now),
            "nextStep" to nextStep(ctx),
            "suggestion" to if (phase == Phase.BREAK) SessionRules.suggestion(s) else null,
            "dndAccess" to dndAccess(ctx),
            "dndOn" to PrefsDndMemory(prefs(ctx)).applied,
            // pause screens shown in this session's focus block (the last one's, once it has ended)
            "urges" to urges,
            "urgesHeld" to held,
        )
    }

    // ---- DND

    private fun applyDnd(ctx: Context, want: Boolean, s: Session, now: Long) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        val mem = PrefsDndMemory(prefs(ctx))
        if (!nm.isNotificationPolicyAccessGranted) {
            // access taken away mid-session: Android drops our DND with it; forget we had it on
            if (mem.applied) {
                mem.applied = false
                mem.prev = null
            }
            return
        }
        val was = mem.applied
        try {
            DndApplier.reconcile(want, NmFilter(nm), mem)
        } catch (e: RuntimeException) {
            return
        }
        val p = prefs(ctx)
        if (!was && mem.applied) p.edit().putLong("dndFrom", now).remove("dndHeldMs").commit()
        if (was && !mem.applied) {
            val from = p.getLong("dndFrom", now)
            p.edit().putLong("dndHeldMs", maxOf(0, minOf(now, s.endMs) - from)).commit()
        }
    }

    private class NmFilter(private val nm: NotificationManager) : InterruptionFilter {
        override fun get(): Int = nm.currentInterruptionFilter
        override fun set(filter: Int) {
            nm.setInterruptionFilter(filter)
        }
    }

    // ---- the session notice

    private fun notice(ctx: Context, s: Session, now: Long, effects: List<SessionEffect>) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        when (val step = SessionNotices.step(s, now, effects, shown(nm), summaryFor(ctx, s), heldS(ctx))) {
            is NoticeStep.Post -> post(ctx, s, step.notice)
            NoticeStep.Cancel -> nm.cancel(NOTE_SESSION)
            NoticeStep.Keep -> {}
        }
    }

    /** The laptop's line for the block that started at [startMs], folded into the block's notice. */
    @Synchronized
    fun postSummary(ctx: Context, text: String, startMs: Long) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        val s = load(ctx)
        if (s.startMs != startMs) return
        prefs(ctx).edit().putString("summary", text).putLong("summaryStart", startMs).commit()
        SessionNotices.withSummary(s, System.currentTimeMillis(), shown(nm), startMs, text, heldS(ctx))
            ?.let { post(ctx, s, it) }
    }

    private fun summaryFor(ctx: Context, s: Session): String? =
        prefs(ctx).let { if (it.getLong("summaryStart", -1) == s.startMs) it.getString("summary", null) else null }

    private fun heldS(ctx: Context): Long = prefs(ctx).getLong("dndHeldMs", 0) / 1000

    private fun shown(nm: NotificationManager): NoticeKind? {
        val name = nm.activeNotifications.firstOrNull { it.id == NOTE_SESSION }?.notification?.extras?.getString(EXTRA_KIND)
        return NoticeKind.values().firstOrNull { it.name == name }
    }

    private fun openApp(ctx: Context): PendingIntent? {
        val open = ctx.packageManager.getLaunchIntentForPackage(ctx.packageName)
            ?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP) ?: return null
        return PendingIntent.getActivity(ctx, RC_OPEN, open, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    }

    /**
     * The system's own chronometer counts down, so nothing needs ticking from us. Running and paused
     * sit on the quiet channel. Edges go out on the default channel, cancelled first: replacing a
     * notice that is up would not make a sound.
     */
    private fun post(ctx: Context, s: Session, n: Notice) {
        if (Build.VERSION.SDK_INT >= 33 &&
            ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        val running = n.kind == NoticeKind.FOCUS || n.kind == NoticeKind.PAUSED
        nm.createNotificationChannel(
            if (running) {
                NotificationChannel(CHANNEL_RUNNING, "Focus time left", NotificationManager.IMPORTANCE_LOW).apply { setShowBadge(false) }
            } else {
                NotificationChannel(CHANNEL, "Focus sessions", NotificationManager.IMPORTANCE_DEFAULT)
            },
        )
        val b = Notification.Builder(ctx, if (running) CHANNEL_RUNNING else CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_still)
            .setContentTitle(n.title)
            .setContentText(n.text)
            .setContentIntent(openApp(ctx))
            .setOngoing(running)
            .setAutoCancel(!running)
            .setOnlyAlertOnce(!n.loud)
            .setShowWhen(false)
            .addExtras(Bundle().apply { putString(EXTRA_KIND, n.kind.name) })
        if (!running) b.setStyle(Notification.BigTextStyle().bigText(n.more ?: n.text))
        val until = when (n.kind) {
            NoticeKind.FOCUS -> s.endMs
            NoticeKind.BREAK -> s.breakUntil
            NoticeKind.PAUSED, NoticeKind.DONE -> null
        }
        // no setTimeoutAfter: the break's end replaces the notice, and a timeout could outlive it
        if (until != null) b.setWhen(until).setShowWhen(true).setUsesChronometer(true).setChronometerCountDown(true)
        // Android 16 can show the countdown as a chip in the status bar; older versions ignore this
        if (n.kind == NoticeKind.FOCUS) b.addExtras(Bundle().apply { putBoolean("android.requestPromotedOngoing", true) })
        if (n.kind == NoticeKind.BREAK && !s.extended) {
            val extend = PendingIntent.getBroadcast(
                ctx, RC_EXTEND, Intent(ctx, SessionActionReceiver::class.java).setAction(ACTION_EXTEND),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
            )
            b.addAction(Notification.Action.Builder(null, "+5 min", extend).build())
        }
        if (n.loud) nm.cancel(NOTE_SESSION)
        nm.notify(NOTE_SESSION, b.build())
    }

    /** The laptop's numbers need a network round; WorkManager keeps it alive past this receiver. */
    private fun enqueueSummary(ctx: Context, startMs: Long) {
        val req = OneTimeWorkRequestBuilder<SessionSummaryWorker>()
            .setInputData(workDataOf(SessionSummaryWorker.START to startMs))
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            // give the laptop a moment to handle focus_stop and close its session
            .setInitialDelay(45, TimeUnit.SECONDS)
            .build()
        WorkManager.getInstance(ctx).enqueueUniqueWork(SUMMARY_WORK, ExistingWorkPolicy.REPLACE, req)
    }

    // ---- alarm

    private fun schedule(ctx: Context, atMs: Long?) {
        val am = ctx.getSystemService(AlarmManager::class.java) ?: return
        val pi = PendingIntent.getBroadcast(
            ctx, RC_TICK, Intent(ctx, SessionActionReceiver::class.java).setAction(ACTION_TICK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        if (atMs == null) {
            am.cancel(pi)
            return
        }
        try {
            // An alarm clock is exempt from the exact-alarm permission (denied by default on
            // Android 14+), so DND ends when the block does; the cost is an alarm icon in the bar.
            val show = openApp(ctx)
            if (show != null) {
                am.setAlarmClock(AlarmManager.AlarmClockInfo(atMs, show), pi)
            } else {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMs, pi)
            }
        } catch (e: SecurityException) {
            am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMs, pi)
        }
    }
}

class PrefsDndMemory(private val p: SharedPreferences) : DndMemory {
    override var applied: Boolean
        get() = p.getBoolean("dndApplied", false)
        set(v) {
            p.edit().putBoolean("dndApplied", v).commit()
        }
    override var prev: Int?
        get() = if (p.contains("dndPrev")) p.getInt("dndPrev", DndApplier.ALL) else null
        set(v) {
            p.edit().apply { if (v == null) remove("dndPrev") else putInt("dndPrev", v) }.commit()
        }
}

/** A re-check after boot, an update and clock changes (system broadcasts, so exported). */
class SessionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        Sessions.reconcile(context)
    }
}

/**
 * Session edges and "+5 min" from the break notice. Not exported: only our own PendingIntents
 * (explicit component) reach it, so no other app can extend a break.
 */
class SessionActionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Sessions.ACTION_EXTEND) Sessions.extend(context) else Sessions.reconcile(context)
    }
}

/** Refreshes the snapshot once and posts the laptop's numbers for the session that just ended. */
class SessionSummaryWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        val ctx = applicationContext
        val start = inputData.getLong(START, 0)
        try {
            val engine = Engines.get(ctx)
            engine.refreshAndWait(10_000)
            val laptop = SessionSummary.text(FocusFacts.focus(engine.snapshotJson()), start)
            SessionSummary.withUrges(laptop, Urges.store(ctx).all(), start)?.let { Sessions.postSummary(ctx, it, start) }
        } catch (e: RuntimeException) {
            // best effort: no summary this time
        }
        Result.success()
    }

    companion object {
        const val START = "start"
    }
}
