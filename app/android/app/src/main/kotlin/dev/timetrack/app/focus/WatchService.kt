package dev.timetrack.app.focus

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import android.os.PowerManager
import android.provider.Settings
import dev.timetrack.app.MainActivity
import dev.timetrack.app.R
import dev.timetrack.app.engine.AndroidUsageSource
import dev.timetrack.app.engine.PhoneUsage

/**
 * The pause screen's watcher: a quiet foreground service that reads usage events about once a
 * second while the screen is on and tells [PauseTracker] which app came to the front. It replaces
 * the accessibility service, which made UPI and banking apps refuse to run.
 *
 * Needs usage access (already granted for screen time) and "display over other apps" (Android
 * only lets a background app open the pause screen with it). [sync] starts or stops it to match
 * the switch and permissions; app open, the Focus page, boot and the local worker all call it.
 */
class WatchService : Service() {
    private lateinit var thread: HandlerThread
    private lateinit var handler: Handler
    private var poll: ForegroundPoll? = null
    private var launchers: Set<String> = emptySet()
    private var passthrough: Set<String> = PauseRules.PASSTHROUGH
    private lateinit var counter: ScrollCounter
    private lateinit var overlay: ScrollOverlay
    private var currentFg: String? = null // the app in front, as far as the usage events say

    private val screen = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (intent.action) {
                Intent.ACTION_SCREEN_OFF -> handler.post {
                    UsageWidget.refreshAll(this@WatchService)
                    handler.removeCallbacks(tick)
                    Focus.tracker(this@WatchService).reset()
                    poll = null
                    currentFg = null
                    counter.onForeground(null, System.currentTimeMillis())
                    overlay.hide()
                }
                Intent.ACTION_SCREEN_ON -> handler.post {
                    UsageWidget.refreshAll(this@WatchService)
                    startPolling()
                }
            }
        }
    }

    private val tick = object : Runnable {
        override fun run() {
            try {
                check()
            } catch (e: RuntimeException) {
                // a usage-stats hiccup costs one poll, never the service
            }
            handler.postDelayed(this, ForegroundPoll.POLL_MS)
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        thread = HandlerThread("pause-watch").also { it.start() }
        handler = Handler(thread.looper)
        launchers = PhoneUsage.homes(this)
        passthrough = PauseRules.PASSTHROUGH + PhoneUsage.keyboards(this)
        val p = Focus.prefs(this)
        counter = ScrollCounter(day = p.getLong("scrollDay", -1), today = p.getInt("scrollToday", 0))
        overlay = ScrollOverlay(this, counter) { saveScroll() }
        val filter = IntentFilter().apply {
            addAction(Intent.ACTION_SCREEN_OFF)
            addAction(Intent.ACTION_SCREEN_ON)
        }
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(screen, filter, RECEIVER_NOT_EXPORTED)
        else registerReceiver(screen, filter)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val n = notification(this)
        try {
            if (Build.VERSION.SDK_INT >= 34) startForeground(NOTIFICATION_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
            else startForeground(NOTIFICATION_ID, n)
        } catch (e: RuntimeException) {
            // a refused restart (ForegroundServiceStartNotAllowedException): give up quietly, the
            // next app open starts us again, instead of crashing and being restarted in a loop
            stopSelf()
            return START_NOT_STICKY
        }
        if (!ready(this)) {
            // restarted after a permission or the switch was taken away: nothing to watch for
            stopSelf()
            return START_NOT_STICKY
        }
        handler.post {
            val interactive = getSystemService(PowerManager::class.java)?.isInteractive ?: true
            if (interactive) startPolling()
        }
        return START_STICKY
    }

    private fun startPolling() {
        handler.removeCallbacks(tick)
        poll = ForegroundPoll(System.currentTimeMillis())
        handler.post(tick)
    }

    private fun check() {
        val p = poll ?: return
        val now = System.currentTimeMillis()
        val src = AndroidUsageSource(this)
        if (!src.hasAccess()) return
        val tracker = Focus.tracker(this)
        val pkgs = p.next(src.events(p.sinceMs, now + 1).toList())
        var show: String? = null
        for (pkg in pkgs) {
            if (tracker.onForeground(pkg, now, Focus.pauseActive(this, now), DistractingApps.packages(this), launchers, passthrough)) {
                show = pkg
            }
        }
        // only the newest switch matters: a pause for an app already left would be wrong
        if (show != null && show == pkgs.last()) PauseActivity.show(this, show)
        for (pkg in pkgs) {
            if (pkg in passthrough) continue // the shade or a keyboard over the app: it is still in front
            if (pkg == packageName && PauseActivity.visible) continue // the pause over an app is not leaving it
            currentFg = pkg
        }
        scrollTick(now)
    }

    /**
     * The scroll counter: the pill and the touch sensor exist only while a distracting app is in
     * front, the counter is on, "display over other apps" is allowed and no pause screen is showing.
     * Never in any other app, so UPI and banking apps never see a window from us.
     */
    private fun scrollTick(now: Long) {
        val fg = currentFg
        val want = Focus.scrollOn(this) && canOverlay(this) && fg != null && !PauseActivity.visible &&
            fg in DistractingApps.packages(this)
        counter.onForeground(if (want) fg else null, now)
        if (want) overlay.show(ScrollPill.text(counter.visitSwipes(), counter.visitElapsedMs(now)), ScrollPill.stage(counter.visitSwipes())) else overlay.hide()
    }

    private fun saveScroll() {
        val now = System.currentTimeMillis()
        Focus.prefs(this).edit().putLong("scrollDay", counter.storedDay()).putInt("scrollToday", counter.todayTotal(now)).apply()
        overlay.show(ScrollPill.text(counter.visitSwipes(), counter.visitElapsedMs(now)), ScrollPill.stage(counter.visitSwipes()))
    }

    override fun onDestroy() {
        try {
            unregisterReceiver(screen)
        } catch (e: IllegalArgumentException) {
            // never registered
        }
        handler.removeCallbacksAndMessages(null)
        overlay.hide()
        thread.quitSafely()
        super.onDestroy()
    }

    companion object {
        private const val CHANNEL = "pause-watch"
        const val NOTIFICATION_ID = 3

        fun canOverlay(ctx: Context): Boolean = Settings.canDrawOverlays(ctx)

        /** Everything the watcher needs: a switch (pause screen or scroll counter), usage access and display over other apps. */
        fun ready(ctx: Context): Boolean =
            (Focus.pauseOn(ctx) || Focus.scrollOn(ctx)) && AndroidUsageSource(ctx).hasAccess() && canOverlay(ctx)

        /** Start or stop the watcher to match [ready]. Never throws. */
        fun sync(ctx: Context) {
            val app = ctx.applicationContext
            val i = Intent(app, WatchService::class.java)
            try {
                if (ready(app)) app.startForegroundService(i) else app.stopService(i)
            } catch (e: RuntimeException) {
                // background start refused (battery not unrestricted): the next app open retries
            }
        }

        private fun notification(ctx: Context): Notification {
            val nm = ctx.getSystemService(NotificationManager::class.java)
            nm?.createNotificationChannel(
                NotificationChannel(CHANNEL, "Pause screen", NotificationManager.IMPORTANCE_MIN).apply {
                    description = "Shown while the app watches for distracting apps"
                    setShowBadge(false)
                },
            )
            val open = PendingIntent.getActivity(
                ctx, 0, Intent(ctx, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE,
            )
            return Notification.Builder(ctx, CHANNEL)
                .setSmallIcon(R.drawable.ic_stat_still)
                .setContentTitle(NoticeText.WATCHING)
                .setShowWhen(false)
                .setContentIntent(open)
                .setOngoing(true)
                .build()
        }
    }
}
