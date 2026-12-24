package dev.timetrack.app.focus

import android.Manifest
import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings
import java.time.ZonedDateTime

/**
 * Grey hours: the screen is black and white inside a daily window. Needs WRITE_SECURE_SETTINGS,
 * granted once over USB; without it nothing is written and the app shows the adb command.
 *
 * [reconcile] is the one entry point. The alarm at each window edge, boot, time changes, every
 * sync and the settings screen all call it, so a missed alarm heals itself.
 */
object GreyHours {
    const val GRANT_COMMAND = "adb shell pm grant dev.timetrack.app android.permission.WRITE_SECURE_SETTINGS"
    const val ACTION_TICK = "dev.timetrack.app.GREY_TICK"

    private fun prefs(ctx: Context) = Focus.prefs(ctx)

    fun on(ctx: Context): Boolean = prefs(ctx).getBoolean("greyOn", false)

    fun window(ctx: Context): GreyWindow = try {
        val p = prefs(ctx)
        GreyWindow(p.getInt("greyStart", GreyWindow.DEFAULT.startMin), p.getInt("greyEnd", GreyWindow.DEFAULT.endMin))
    } catch (e: IllegalArgumentException) {
        GreyWindow.DEFAULT
    }

    fun set(ctx: Context, on: Boolean, window: GreyWindow) {
        prefs(ctx).edit()
            .putBoolean("greyOn", on)
            .putInt("greyStart", window.startMin)
            .putInt("greyEnd", window.endMin)
            .commit()
        reconcile(ctx)
    }

    fun hasPermission(ctx: Context): Boolean =
        ctx.checkSelfPermission(Manifest.permission.WRITE_SECURE_SETTINGS) == PackageManager.PERMISSION_GRANTED

    /** True while grey hours have the screen in black and white. */
    fun active(ctx: Context): Boolean = PrefsGreyMemory(prefs(ctx)).applied

    /**
     * Grey or colour as the window says now, and the alarm for the next edge. Never throws.
     * Synchronized: alarms (main thread), the channel and the sync worker can call it at once, and
     * an interleaved save of the "previous" values would remember our own grey as the user's setting.
     */
    @Synchronized
    fun reconcile(ctx: Context) {
        val app = ctx.applicationContext
        val now = ZonedDateTime.now()
        val on = on(app)
        val w = window(app)
        if (hasPermission(app)) {
            try {
                GreyApplier.reconcile(on && w.inside(now), AndroidSecureSettings(app.contentResolver), PrefsGreyMemory(prefs(app)))
            } catch (e: RuntimeException) {
                // permission revoked between the check and the write: try again next time
            }
        }
        schedule(app, if (on) w.nextTransition(now) else null)
    }

    private fun schedule(ctx: Context, at: ZonedDateTime?) {
        val am = ctx.getSystemService(AlarmManager::class.java) ?: return
        val pi = PendingIntent.getBroadcast(
            ctx, 0, Intent(ctx, GreyReceiver::class.java).setAction(ACTION_TICK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        if (at == null) {
            am.cancel(pi)
            return
        }
        val ms = at.toInstant().toEpochMilli()
        try {
            if (Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms()) {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, ms, pi)
            } else {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, ms, pi)
            }
        } catch (e: SecurityException) {
            am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, ms, pi)
        }
    }
}

class AndroidSecureSettings(private val cr: ContentResolver) : SecureSettings {
    override fun get(key: String): String? = Settings.Secure.getString(cr, key)
    override fun put(key: String, value: String) {
        Settings.Secure.putString(cr, key, value)
    }
}

class PrefsGreyMemory(private val p: SharedPreferences) : GreyMemory {
    override var applied: Boolean
        get() = p.getBoolean("greyApplied", false)
        set(v) {
            p.edit().putBoolean("greyApplied", v).commit()
        }
    override var prevEnabled: String?
        get() = p.getString("greyPrevEnabled", null)
        set(v) {
            p.edit().apply { if (v == null) remove("greyPrevEnabled") else putString("greyPrevEnabled", v) }.commit()
        }
    override var prevMode: String?
        get() = p.getString("greyPrevMode", null)
        set(v) {
            p.edit().apply { if (v == null) remove("greyPrevMode") else putString("greyPrevMode", v) }.commit()
        }
}

/** Window edges, boot, app update and clock changes: put the screen in the right state again. */
class GreyReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        GreyHours.reconcile(context)
        // boot and app updates also start the pause watcher again (BOOT_COMPLETED may start it)
        if (intent.action != GreyHours.ACTION_TICK) WatchService.sync(context)
    }
}
