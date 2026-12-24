package dev.timetrack.app.engine

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import dev.timetrack.app.R
import dev.timetrack.app.focus.DistractingApps
import dev.timetrack.app.focus.GreyHours
import dev.timetrack.app.focus.NoticeText
import dev.timetrack.app.focus.Sessions
import dev.timetrack.app.focus.UsageWidget
import dev.timetrack.app.focus.WatchService
import java.time.Instant
import java.time.ZoneId
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** The 15-minute background sync. Errors are recorded in the engine state, so it always succeeds. */
class SyncWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        // grey hours first, so a failed sync round cannot skip it (LocalWorker covers offline)
        GreyHours.reconcile(applicationContext)
        Sessions.reconcile(applicationContext)
        val engine = Engines.get(applicationContext)
        val status = engine.runOnce()
        DistractingApps.refresh(applicationContext)
        val now = System.currentTimeMillis()
        StaleCheck.check(applicationContext, Engines.state(applicationContext), status, now)
        DailyLimit.check(applicationContext, Engines.state(applicationContext), engine.snapshotJson(), now)
        UsageWidget.refreshAll(applicationContext, force = true)
        Result.success()
    }
}

/**
 * The 15-minute local checks, with no network constraint: grey hours and the daily limit only
 * need the cached snapshot and Android's own usage (and the focus session only the clock), so they must also run offline (airplane mode
 * at night would otherwise leave a missed 08:00 alarm grey until the next sync).
 */
class LocalWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        val ctx = applicationContext
        GreyHours.reconcile(ctx)
        Sessions.reconcile(ctx)
        DistractingApps.refresh(ctx)
        WatchService.sync(ctx) // restarts the pause watcher if Android stopped it
        DailyLimit.check(ctx, Engines.state(ctx), Engines.get(ctx).snapshotJson(), System.currentTimeMillis())
        UsageWidget.refreshAll(ctx, force = true)
        Result.success()
    }
}

object Schedule {
    const val WORK = "timetrack-sync"
    const val LOCAL_WORK = "timetrack-local"

    /** Idempotent: keeps the existing schedule. WorkManager re-arms it after a reboot. */
    fun ensure(ctx: Context) {
        val req = PeriodicWorkRequestBuilder<SyncWorker>(15, TimeUnit.MINUTES)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .build()
        val wm = WorkManager.getInstance(ctx)
        wm.enqueueUniquePeriodicWork(WORK, ExistingPeriodicWorkPolicy.KEEP, req)
        wm.enqueueUniquePeriodicWork(LOCAL_WORK, ExistingPeriodicWorkPolicy.KEEP,
            PeriodicWorkRequestBuilder<LocalWorker>(15, TimeUnit.MINUTES).build())
    }
}

/** One Android notification per day when sync has stalled for 24 h or usage access is off. */
object StaleCheck {
    private const val DAY_MS = 24L * 3600 * 1000
    private const val CHANNEL = "stale"
    const val NOTIFICATION_ID = 1

    fun shouldNotify(lastSyncOkMs: Long?, pairedSinceMs: Long, usageAccess: Boolean, nowMs: Long,
                     lastNotifyDay: String?, today: String): Boolean {
        if (lastNotifyDay == today) return false
        if (!usageAccess) return true
        val since = maxOf(lastSyncOkMs ?: Long.MIN_VALUE, pairedSinceMs)
        return nowMs - since >= DAY_MS
    }

    fun reason(usageAccess: Boolean, lastError: String?): String = when {
        !usageAccess -> "Phone usage access is off, so screen time is not collected. Tap to turn it on."
        lastError != null -> "Last error: $lastError"
        else -> "Tap to check the connection."
    }

    fun check(ctx: Context, state: EngineState, status: Status, nowMs: Long) {
        val pairedSince = state.pairedSinceMs ?: return // not paired: nothing to warn about
        if (!status.paired) return
        val today = Instant.ofEpochMilli(nowMs).atZone(ZoneId.systemDefault()).toLocalDate().toString()
        if (!shouldNotify(status.lastSyncOkMs, pairedSince, status.usageAccess, nowMs, state.lastStaleNotifyDay, today)) return
        val title = NoticeText.staleTitle(status.usageAccess)
        if (post(ctx, title, reason(status.usageAccess, status.lastError))) state.lastStaleNotifyDay = today
    }

    private fun post(ctx: Context, title: String, text: String): Boolean {
        if (Build.VERSION.SDK_INT >= 33 &&
            ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return false
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return false
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Sync problems", NotificationManager.IMPORTANCE_DEFAULT))
        val open = ctx.packageManager.getLaunchIntentForPackage(ctx.packageName)
            ?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        val pi = open?.let { PendingIntent.getActivity(ctx, 0, it, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT) }
        val n = android.app.Notification.Builder(ctx, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_still)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(android.app.Notification.BigTextStyle().bigText(text))
            .setContentIntent(pi)
            .setAutoCancel(true)
            .build()
        nm.notify(NOTIFICATION_ID, n)
        return true
    }
}
