package dev.timetrack.app.focus

import android.content.Context
import android.content.SharedPreferences

/** The pause screen's on/off switch and its shared tracker. */
object Focus {
    const val PREFS = "focus"

    @Volatile
    private var tracker: PauseTracker? = null

    fun prefs(ctx: Context): SharedPreferences = ctx.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun tracker(ctx: Context): PauseTracker {
        tracker?.let { return it }
        synchronized(this) {
            return tracker ?: PauseTracker(ctx.packageName).also { tracker = it }
        }
    }

    /** The in-app switch. On by default: allowing "display over other apps" is the opt-in. */
    fun pauseOn(ctx: Context): Boolean = prefs(ctx).getBoolean("pauseOn", true)

    fun setPauseOn(ctx: Context, on: Boolean) {
        prefs(ctx).edit().putBoolean("pauseOn", on).apply()
        WatchService.sync(ctx)
    }

    /** Weekend bypass: no pause screen on Saturday and Sunday. Off by default. */
    fun weekendBypass(ctx: Context): Boolean = prefs(ctx).getBoolean("weekendBypass", false)

    fun setWeekendBypass(ctx: Context, on: Boolean) {
        prefs(ctx).edit().putBoolean("weekendBypass", on).apply()
    }

    /** The pause screen may show right now: switch on, not a bypassed weekend day, not chilling. */
    fun pauseActive(ctx: Context, nowMs: Long): Boolean = PauseRules.active(pauseOn(ctx), weekendBypass(ctx), nowMs, chilling = Chill.active(ctx, nowMs))

    /** The scroll counter pill over distracting apps. On by default; it needs "display over other apps". */
    fun scrollOn(ctx: Context): Boolean = false // parked: it counted every touch; the code stays until it is done properly

    fun setScrollOn(ctx: Context, on: Boolean) {
        prefs(ctx).edit().putBoolean("scrollOn", on).apply()
        WatchService.sync(ctx)
    }

    /** Swipes counted today, over all distracting apps (an estimate: touches, not reels). */
    fun scrollToday(ctx: Context): Int {
        val p = prefs(ctx)
        return if (p.getLong("scrollDay", -1) == java.time.LocalDate.now().toEpochDay()) p.getInt("scrollToday", 0) else 0
    }

    /** Whether Android lets the pause screen open over other apps ("display over other apps"). */
    fun serviceOn(ctx: Context): Boolean = WatchService.canOverlay(ctx)

    /** Everything the settings section shows. */
    fun state(ctx: Context): Map<String, Any?> {
        val w = GreyHours.window(ctx)
        return mapOf(
            "pauseOn" to pauseOn(ctx),
            "weekendBypass" to weekendBypass(ctx),
            "scrollOn" to scrollOn(ctx),
            "scrollToday" to scrollToday(ctx),
            "serviceOn" to serviceOn(ctx),
            "apps" to DistractingApps.list(ctx).map { mapOf("package" to it.pkg, "label" to it.label) },
            "greyOn" to GreyHours.on(ctx),
            "greyStart" to w.startMin,
            "greyEnd" to w.endMin,
            "greyPermission" to GreyHours.hasPermission(ctx),
            "greyActive" to GreyHours.active(ctx),
        )
    }
}
