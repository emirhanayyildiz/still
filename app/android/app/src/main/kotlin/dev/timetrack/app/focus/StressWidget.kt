package dev.timetrack.app.focus

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.widget.RemoteViews
import dev.timetrack.app.R

/** What the stress widget's buttons and the follow-up chips send; shared names for both sides. */
object StressActions {
    const val LOG = "dev.timetrack.app.STRESS_LOG"
    const val CAUSE = "dev.timetrack.app.STRESS_CAUSE"
    const val EXTRA_LEVEL = "level"
    const val EXTRA_ID = "id"
    const val EXTRA_CAUSE = "cause"
    const val NOTE_ID = 9
    const val CHANNEL = "stress"
    const val NOTE_TIMEOUT_MS = 45_000L

    /** A broadcast to our own non-exported receiver; the data URI keeps each button's intent distinct. */
    fun pending(ctx: Context, action: String, key: String, extras: Intent.() -> Unit): PendingIntent {
        val i = Intent(action).setClass(ctx, StressActionReceiver::class.java)
            .setData(Uri.parse("timetrack-stress://$action/$key")).apply(extras)
        return PendingIntent.getBroadcast(ctx, 0, i, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    }
}

/** A separate home-screen widget: calm / ok / stressed, one tap each, nothing opens. */
class StressWidget : AppWidgetProvider() {
    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        try {
            for (id in ids) {
                val v = RemoteViews(context.packageName, R.layout.widget_stress)
                for ((view, level) in listOf(R.id.s_calm to StressLevel.CALM, R.id.s_ok to StressLevel.OK, R.id.s_stressed to StressLevel.STRESSED)) {
                    v.setOnClickPendingIntent(view, StressActions.pending(context, StressActions.LOG, level.wire) { putExtra(StressActions.EXTRA_LEVEL, level.wire) })
                }
                manager.updateAppWidget(id, v)
            }
        } catch (e: RuntimeException) {
            // a widget hiccup must not crash the launcher's update
        }
    }
}

/** Logs the tap and posts the optional cause question. Not exported: only our own PendingIntents reach it. */
class StressActionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext
        val pending = goAsync()
        Thread({
            try {
                when (intent.action) {
                    StressActions.LOG -> {
                        val level = StressLevel.of(intent.getStringExtra(StressActions.EXTRA_LEVEL)) ?: return@Thread
                        val id = Stress.store(app).record(level) { ContextCapture.now(app) }
                        StressNotice.post(app, id, level)
                    }
                    StressActions.CAUSE -> {
                        Stress.store(app).setCause(intent.getLongExtra(StressActions.EXTRA_ID, 0), intent.getStringExtra(StressActions.EXTRA_CAUSE))
                        app.getSystemService(NotificationManager::class.java)?.cancel(StressActions.NOTE_ID)
                    }
                }
            } catch (e: RuntimeException) {
                // best effort: a failed log must never crash the receiver
            } finally {
                pending.finish()
            }
        }, "stress-log").start()
    }
}

/** The quiet follow-up: six optional cause chips, silent, gone after 45 s, never repeated. */
object StressNotice {
    private val IDS = listOf(R.id.n_c0, R.id.n_c1, R.id.n_c2, R.id.n_c3, R.id.n_c4, R.id.n_c5)

    fun post(ctx: Context, id: Long, level: StressLevel) {
        if (Build.VERSION.SDK_INT >= 33 &&
            ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        nm.createNotificationChannel(NotificationChannel(StressActions.CHANNEL, "Stress log", NotificationManager.IMPORTANCE_LOW).apply {
            setSound(null, null)
            enableVibration(false)
        })
        val big = RemoteViews(ctx.packageName, R.layout.notif_stress)
        big.setTextViewText(R.id.n_title, "logged: ${level.wire}. anything behind it?")
        for ((view, cause) in IDS.zip(StressCauses.ALL)) {
            big.setOnClickPendingIntent(view, StressActions.pending(ctx, StressActions.CAUSE, cause) {
                putExtra(StressActions.EXTRA_ID, id)
                putExtra(StressActions.EXTRA_CAUSE, cause)
            })
        }
        val n = Notification.Builder(ctx, StressActions.CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_still)
            .setContentTitle("logged: ${level.wire}")
            .setContentText("pick a cause if you like, or ignore")
            .setStyle(Notification.DecoratedCustomViewStyle())
            .setCustomBigContentView(big)
            .setOnlyAlertOnce(true)
            .setAutoCancel(true)
            .setTimeoutAfter(StressActions.NOTE_TIMEOUT_MS)
            .build()
        nm.notify(StressActions.NOTE_ID, n)
    }
}
