package dev.timetrack.app.engine

import android.Manifest
import android.app.Activity
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.view.WindowManager
import dev.timetrack.app.focus.Chill
import dev.timetrack.app.focus.DistractingApps
import dev.timetrack.app.focus.Focus
import dev.timetrack.app.focus.GreyHours
import dev.timetrack.app.focus.GreyWindow
import dev.timetrack.app.focus.BlockFacts
import dev.timetrack.app.focus.ContextCapture
import dev.timetrack.app.focus.LogContext
import dev.timetrack.app.focus.Sessions
import dev.timetrack.app.focus.Stress
import dev.timetrack.app.focus.StressLevel
import dev.timetrack.app.focus.Urges
import dev.timetrack.app.focus.WatchService
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.util.concurrent.Executors

/** MethodChannel "timetrack/engine": the only way Flutter reaches the engine. The key never crosses it. */
class EngineChannel(private val activity: Activity, messenger: BinaryMessenger) : MethodChannel.MethodCallHandler {
    private val ctx: Context = activity.applicationContext
    private val channel = MethodChannel(messenger, NAME)
    private val worker = Executors.newSingleThreadExecutor()

    /**
     * Calls that wait on the network (a refresh waits up to 10 s for the laptop) get their own
     * thread, so quick reads like the cached snapshot never queue behind them: the LAPTOP tab used
     * to spin until Today's refresh finished.
     */
    private val net = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())

    init {
        channel.setMethodCallHandler(this)
    }

    fun dispose() {
        channel.setMethodCallHandler(null)
        worker.shutdown()
        net.shutdown()
    }

    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            // these touch the activity, so they stay on the main thread
            "openSetting" -> {
                openSetting(call.argument<String>("which"))
                result.success(null)
            }
            "keepScreenOn" -> {
                // DESK: window flags belong to the UI thread
                if (call.argument<Boolean>("on") == true) activity.window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                else activity.window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                result.success(null)
            }
            else -> (if (call.method in NETWORK) net else worker).execute {
                try {
                    val value = handle(call)
                    main.post { result.success(value) }
                } catch (e: IllegalArgumentException) {
                    main.post { result.error("bad_uri", e.message, null) }
                } catch (e: Exception) {
                    main.post { result.error("engine", e.message ?: e.javaClass.simpleName, null) }
                }
            }
        }
    }

    private fun handle(call: MethodCall): Any? {
        val engine = Engines.get(ctx)
        return when (call.method) {
            "checks" -> mapOf(
                "usageAccess" to AndroidUsageSource(ctx).hasAccess(),
                "notifications" to notificationsOn(),
                "batteryUnrestricted" to batteryUnrestricted(),
                "paired" to engine.status().paired,
            )
            "pair" -> {
                val info = Pairing.parse(call.argument<String>("uri") ?: "")
                engine.repair(info)
                Schedule.ensure(ctx)
                null
            }
            "unpair" -> {
                engine.unpair()
                null
            }
            "status" -> engine.status().toMap()
            "syncNow" -> engine.runOnce().toMap().also { DistractingApps.refresh(ctx) }
            "refresh" -> engine.refreshAndWait(10_000).toMap().also { DistractingApps.refresh(ctx) }
            "snapshot" -> engine.snapshotJson()
            "phoneSince" -> phoneSince((call.argument<Number>("fromMs") ?: 0).toLong())
            "phoneDay" -> PhoneUsage.day(ctx, (call.argument<Number>("fromMs") ?: 0).toLong()).toMap()
            "command" -> engine.command(
                call.argument<String>("name") ?: "",
                call.argument<Map<String, Any?>>("args") ?: emptyMap(),
                10_000,
            ).toMap().also { DistractingApps.refresh(ctx) }
            "sharedText" -> SharedText.take()
            "focus" -> {
                GreyHours.reconcile(ctx) // opening the settings also heals a missed alarm
                WatchService.sync(ctx) // and starts the pause watcher once its permission is given
                Focus.state(ctx)
            }
            "setPause" -> {
                Focus.setPauseOn(ctx, call.argument<Boolean>("on") == true)
                Focus.state(ctx)
            }
            "setWeekendBypass" -> {
                Focus.setWeekendBypass(ctx, call.argument<Boolean>("on") == true)
                Focus.state(ctx)
            }
            "setScroll" -> {
                Focus.setScrollOn(ctx, call.argument<Boolean>("on") == true)
                Focus.state(ctx)
            }
            "setGrey" -> {
                val start = (call.argument<Number>("start") ?: GreyWindow.DEFAULT.startMin).toInt()
                val end = (call.argument<Number>("end") ?: GreyWindow.DEFAULT.endMin).toInt()
                GreyHours.set(ctx, call.argument<Boolean>("on") == true, GreyWindow(start, end))
                Focus.state(ctx)
            }
            "session" -> {
                Sessions.reconcile(ctx) // opening Focus or DESK also heals a missed alarm
                Sessions.state(ctx)
            }
            "sessionStart" -> {
                Sessions.start(ctx, (call.argument<Number>("minutes") ?: 50).toInt(), call.argument<Boolean>("strict") == true,
                    call.argument<String>("mode") ?: "CUSTOM", call.argument<String>("goal") ?: "")
                Sessions.state(ctx)
            }
            "sessionStop" -> {
                Sessions.stop(ctx)
                Sessions.state(ctx)
            }
            "sessionPause" -> {
                Sessions.pause(ctx)
                Sessions.state(ctx)
            }
            "sessionResume" -> {
                Sessions.resume(ctx)
                Sessions.state(ctx)
            }
            "sessionUndo" -> {
                Sessions.undoStop(ctx, (call.argument<Number>("leftMs") ?: 0).toLong())
                Sessions.state(ctx)
            }
            "sessionExtend" -> {
                Sessions.extend(ctx)
                Sessions.state(ctx)
            }
            "sessionStrict" -> {
                Sessions.setStrict(ctx, call.argument<Boolean>("on") == true)
                Sessions.state(ctx)
            }
            "chill" -> Chill.state(ctx)
            "chillStart" -> {
                Chill.start(ctx, (call.argument<Number>("minutes") ?: 30).toInt())
                Chill.state(ctx)
            }
            "chillStop" -> {
                Chill.stop(ctx)
                Chill.state(ctx)
            }
            "urges" -> Urges.summary(ctx).toMap()
            "tagUrge" -> Urges.store(ctx).tag((call.argument<Number>("id") ?: 0).toLong(), call.argument<String>("tag"))
            "logStress" -> {
                val level = StressLevel.of(call.argument<String>("level")) ?: throw IllegalArgumentException("bad level")
                // the finished block, when the tap is about one: its break is already running by now
                val mode = call.argument<String>("mode")
                val minutes = call.argument<Number>("minutes")?.toInt()
                val startMs = call.argument<Number>("startMs")?.toLong()
                Stress.store(ctx).record(level) {
                    // a failed capture must not lose which block this was about
                    val seen = try { ContextCapture.now(ctx) } catch (e: RuntimeException) { LogContext() }
                    BlockFacts.attach(seen, mode, minutes, startMs, ContextCapture.quietMin(ctx))
                }
            }
            "stressCause" -> Stress.store(ctx).setCause((call.argument<Number>("id") ?: 0).toLong(), call.argument<String>("cause"))
            "stressLog" -> Stress.store(ctx).all().map { it.toMap() }
            "urgeLog" -> Urges.store(ctx).all().map { it.toMap() }
            "sessionNote" -> {
                Sessions.setNextStep(ctx, call.argument<String>("text"))
                Sessions.state(ctx)
            }
            else -> throw UnsupportedOperationException("unknown method ${call.method}")
        }
    }

    private fun notificationsOn(): Boolean {
        if (Build.VERSION.SDK_INT >= 33 &&
            ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return false
        return ctx.getSystemService(NotificationManager::class.java)?.areNotificationsEnabled() == true
    }

    /** Samsung's "Unrestricted" battery setting is what exempts the app from battery optimisation. */
    private fun batteryUnrestricted(): Boolean =
        ctx.getSystemService(PowerManager::class.java)?.isIgnoringBatteryOptimizations(ctx.packageName) == true

    private fun openSetting(which: String?) {
        val pkg = Uri.fromParts("package", ctx.packageName, null)
        val intent = when (which) {
            "usage" -> Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS)
            "overlay" -> Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, pkg)
            "battery" -> Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, pkg)
            "dnd" -> Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS)
            "notifications" -> {
                val prefs = ctx.getSharedPreferences("ui", Context.MODE_PRIVATE)
                if (Build.VERSION.SDK_INT >= 33 && !prefs.getBoolean("askedNotifications", false) &&
                    ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
                ) {
                    // ask once in-app; after that only the settings page can change it
                    prefs.edit().putBoolean("askedNotifications", true).apply()
                    activity.requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
                    return
                }
                Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, ctx.packageName)
            }
            else -> return
        }
        try {
            activity.startActivity(intent)
        } catch (e: android.content.ActivityNotFoundException) {
            activity.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, pkg))
        }
    }

    /** Foreground seconds per app since fromMs, straight from Android; never merged with snapshot numbers. */
    private fun phoneSince(fromMs: Long): List<Map<String, Any>> =
        PhoneUsage.day(ctx, fromMs).apps.map { mapOf("package" to it.pkg, "seconds" to it.seconds.toInt()) }

    companion object {
        const val NAME = "timetrack/engine"

        /** Methods that talk to the relay; everything else is local and must stay quick. */
        val NETWORK = setOf("syncNow", "refresh", "command", "pair", "unpair")
    }
}
