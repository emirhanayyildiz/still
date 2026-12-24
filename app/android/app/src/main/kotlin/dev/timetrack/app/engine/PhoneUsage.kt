package dev.timetrack.app.engine

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.view.inputmethod.InputMethodManager

/** The phone's own usage since a time, read from Android; shared by the channel and the limit check. */
object PhoneUsage {
    /** Apps, opens and unlocks since fromMs; empty without usage access. */
    fun day(ctx: Context, fromMs: Long, now: Long = System.currentTimeMillis()): PhoneDay {
        val src = AndroidUsageSource(ctx)
        if (!src.hasAccess() || fromMs >= now) return PhoneDay(emptyList(), 0, 0)
        // counted from events: queryAndAggregateUsageStats returns whole days, not "since"
        val events = src.events(fromMs - PhoneSince.LOOKBACK_MS, now).toList()
        return PhoneSince.day(events, fromMs, now, ctx.packageName, ignored(ctx))
    }

    /** Home screens on this phone (Settings' FallbackHome is HOME too, but Settings time counts). */
    fun homes(ctx: Context): Set<String> = try {
        val home = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)
        ctx.packageManager.queryIntentActivities(home, PackageManager.MATCH_ALL)
            .map { it.activityInfo.packageName }
            .filterTo(HashSet()) { it != "com.android.settings" }
    } catch (e: RuntimeException) {
        emptySet() // a package manager hiccup only costs the launcher filter
    }

    /** Every installed keyboard. */
    fun keyboards(ctx: Context): Set<String> =
        ctx.getSystemService(InputMethodManager::class.java)?.inputMethodList?.mapTo(HashSet()) { it.packageName } ?: emptySet()

    /**
     * What the laptop's phone.ignore leaves out of screen time, found on this phone: home screens,
     * system UI and keyboards. Without it the launcher would count as an app and split every open.
     * The pause screen uses the same [homes] and [keyboards].
     */
    fun ignored(ctx: Context): Set<String> =
        setOf("com.android.systemui", "com.android.settings.intelligence") + homes(ctx) + keyboards(ctx)
}
