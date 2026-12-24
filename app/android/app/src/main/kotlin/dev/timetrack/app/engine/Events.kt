package dev.timetrack.app.engine

import android.app.AppOpsManager
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.Context
import android.os.Process
import org.json.JSONObject

/** One raw usage event, as Android reports it. */
data class RawEvent(val ts: Long, val type: Int, val pkg: String, val cls: String?)

/** Where usage events come from: Android in the app, a fake in JVM tests. */
interface UsageSource {
    fun hasAccess(): Boolean
    fun events(fromMs: Long, toMs: Long): Sequence<RawEvent>
}

/** UsageStatsManager, gated on the usage-access app op. */
class AndroidUsageSource(private val ctx: Context) : UsageSource {
    override fun hasAccess(): Boolean {
        val ops = ctx.getSystemService(AppOpsManager::class.java) ?: return false
        val mode = ops.unsafeCheckOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), ctx.packageName)
        return mode == AppOpsManager.MODE_ALLOWED
    }

    override fun events(fromMs: Long, toMs: Long): Sequence<RawEvent> = sequence {
        val usm = ctx.getSystemService(UsageStatsManager::class.java) ?: return@sequence
        val events = usm.queryEvents(fromMs, toMs) ?: return@sequence
        val e = UsageEvents.Event()
        while (events.hasNextEvent()) {
            events.getNextEvent(e)
            yield(RawEvent(e.timeStamp, e.eventType, e.packageName, e.className))
        }
    }
}

/** Usage events as upload lines (protocol/README.md), and the upload header. */
object Events {
    /** The event types the laptop understands; the same set as the old companion app. */
    val TYPES: Map<Int, String> = mapOf(
        1 to "ACTIVITY_RESUMED",
        2 to "ACTIVITY_PAUSED",
        23 to "ACTIVITY_STOPPED",
        12 to "NOTIFICATION_INTERRUPTION",
        15 to "SCREEN_INTERACTIVE",
        16 to "SCREEN_NON_INTERACTIVE",
        17 to "KEYGUARD_SHOWN",
        18 to "KEYGUARD_HIDDEN",
        26 to "DEVICE_SHUTDOWN",
        27 to "DEVICE_STARTUP",
    )

    fun line(ts: Long, type: String, pkg: String, cls: String?, instanceId: String? = null): String {
        val sb = StringBuilder("time=").append(ts).append(" type=").append(type).append(" package=").append(pkg)
        if (cls != null) sb.append(" class=").append(cls)
        if (instanceId != null) sb.append(" instanceId=").append(instanceId)
        return sb.toString()
    }

    /** Header JSON for line 1 of an upload: v=1 int, now_ms long, installed {pkg: ms|null}. */
    fun header(device: String, nowMs: Long, installed: Map<String, Long?>): String {
        val inst = JSONObject()
        for ((pkg, ms) in installed) inst.put(pkg, ms ?: JSONObject.NULL)
        return JSONObject()
            .put("v", 1)
            .put("device", device)
            .put("now_ms", nowMs)
            .put("installed", inst)
            .toString()
    }

    /** Tracked event lines in [fromMs, toMs); empty without usage access. */
    fun collect(src: UsageSource, fromMs: Long, toMs: Long): List<String> {
        if (!src.hasAccess()) return emptyList()
        return src.events(fromMs, toMs)
            .mapNotNull { e -> TYPES[e.type]?.let { line(e.ts, it, e.pkg, e.cls) } }
            .toList()
    }

    fun collect(ctx: Context, fromMs: Long, toMs: Long): List<String> =
        collect(AndroidUsageSource(ctx), fromMs, toMs)
}
