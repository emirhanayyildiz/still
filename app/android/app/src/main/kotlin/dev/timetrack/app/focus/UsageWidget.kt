package dev.timetrack.app.focus

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.widget.RemoteViews
import dev.timetrack.app.R
import dev.timetrack.app.engine.AppDay
import dev.timetrack.app.engine.DailyLimit
import dev.timetrack.app.engine.Engines
import dev.timetrack.app.engine.PhoneUsage
import dev.timetrack.app.engine.SnapshotFacts
import java.time.ZoneId

/** What the home-screen widget shows: this phone's own day. A null number is drawn as a dash. */
data class WidgetNumbers(val screenS: Long?, val distractingS: Long?, val unlocks: Int?, val swipes: Int) {
    companion object {
        /**
         * Screen time is every app's time since the logical day began; distracting time is the apps the
         * laptop scores below zero (null while no scores have synced). Phone only, no laptop time.
         */
        fun of(apps: List<AppDay>, unlocks: Int, scores: Map<String, Double>?, swipes: Int): WidgetNumbers =
            WidgetNumbers(
                screenS = apps.sumOf { it.seconds },
                distractingS = scores?.let { s -> apps.filter { (s[it.pkg] ?: 0.0) < 0 }.sumOf { it.seconds } },
                unlocks = unlocks,
                swipes = swipes,
            )

        val EMPTY = WidgetNumbers(null, null, null, 0)

        fun dash(s: Long?): String = if (s == null) "–" else DailyLimit.hm(s)
    }
}

/** The Digital Wellbeing-style widget: screen time, distracting time, unlocks and swipes today. */
class UsageWidget : AppWidgetProvider() {
    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        // forced: a widget just placed must not sit empty because another one was drawn a moment ago;
        // off the main thread, since reading the day's usage events can take a while
        val pending = goAsync()
        Thread({
            try {
                refreshAll(context, force = true)
            } finally {
                pending.finish()
            }
        }, "usage-widget").start()
    }

    companion object {
        private var lastMs = 0L

        fun numbers(ctx: Context, now: Long): WidgetNumbers {
            val facts = SnapshotFacts.parse(Engines.get(ctx).snapshotJson())
            val start = DailyLimit.dayStartMs(now, ZoneId.systemDefault(), facts?.dayStartHour ?: 0)
            val day = PhoneUsage.day(ctx, start, now)
            return WidgetNumbers.of(day.apps, day.unlocks, facts?.scores, Focus.scrollToday(ctx))
        }

        /** Redraws every placed widget. Never throws; cheap to call often (at most once a minute). */
        @Synchronized
        fun refreshAll(ctx: Context, force: Boolean = false) {
            try {
                val app = ctx.applicationContext
                val mgr = AppWidgetManager.getInstance(app)
                val ids = mgr.getAppWidgetIds(ComponentName(app, UsageWidget::class.java))
                if (ids.isEmpty()) return
                val now = System.currentTimeMillis()
                if (!force && now - lastMs < 60_000 && lastMs <= now) return
                lastMs = now
                val n = try { numbers(app, now) } catch (e: RuntimeException) { WidgetNumbers.EMPTY }
                val open = app.packageManager.getLaunchIntentForPackage(app.packageName)
                    ?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                val pi = open?.let { PendingIntent.getActivity(app, 20, it, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT) }
                for (id in ids) {
                    val v = RemoteViews(app.packageName, R.layout.widget_usage)
                    v.setTextViewText(R.id.w_screen, WidgetNumbers.dash(n.screenS))
                    v.setTextViewText(R.id.w_distracting, WidgetNumbers.dash(n.distractingS))
                    if (pi != null) v.setOnClickPendingIntent(R.id.widget_root, pi)
                    mgr.updateAppWidget(id, v)
                }
            } catch (e: RuntimeException) {
                // a widget hiccup must never break a worker or the watcher
            }
        }
    }
}
