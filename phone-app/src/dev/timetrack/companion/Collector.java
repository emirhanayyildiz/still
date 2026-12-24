package dev.timetrack.companion;

import android.app.AppOpsManager;
import android.app.usage.UsageEvents;
import android.app.usage.UsageStatsManager;
import android.content.Context;
import android.os.Process;
import android.util.SparseArray;

import java.io.IOException;

/** Copies Android usage events into the buffer, in `dumpsys usagestats` line format. */
final class Collector {
    private static final long FIRST_RUN_BACKFILL_MS = 3L * 24 * 3600 * 1000;
    private static final SparseArray<String> NAMES = new SparseArray<>();

    static {
        NAMES.put(1, "ACTIVITY_RESUMED");
        NAMES.put(2, "ACTIVITY_PAUSED");
        NAMES.put(23, "ACTIVITY_STOPPED");
        NAMES.put(12, "NOTIFICATION_INTERRUPTION");
        NAMES.put(15, "SCREEN_INTERACTIVE");
        NAMES.put(16, "SCREEN_NON_INTERACTIVE");
        NAMES.put(17, "KEYGUARD_SHOWN");
        NAMES.put(18, "KEYGUARD_HIDDEN");
        NAMES.put(26, "DEVICE_SHUTDOWN");
        NAMES.put(27, "DEVICE_STARTUP");
    }

    private Collector() {}

    static boolean hasUsageAccess(Context ctx) {
        AppOpsManager ops = ctx.getSystemService(AppOpsManager.class);
        int mode = ops.unsafeCheckOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(),
                ctx.getPackageName());
        return mode == AppOpsManager.MODE_ALLOWED;
    }

    /** Returns the number of events added. */
    static int collect(Context ctx, Store store) throws IOException {
        if (!hasUsageAccess(ctx)) return 0;
        long now = System.currentTimeMillis();
        long from = store.lastCollected();
        if (from <= 0) from = now - FIRST_RUN_BACKFILL_MS;
        UsageStatsManager usm = ctx.getSystemService(UsageStatsManager.class);
        UsageEvents events = usm.queryEvents(from, now);
        UsageEvents.Event e = new UsageEvents.Event();
        StringBuilder sb = new StringBuilder();
        int n = 0;
        while (events.hasNextEvent()) {
            events.getNextEvent(e);
            String type = NAMES.get(e.getEventType());
            if (type == null) continue;
            sb.append("time=").append(e.getTimeStamp())
              .append(" type=").append(type)
              .append(" package=").append(e.getPackageName());
            String cls = e.getClassName();
            if (cls != null) sb.append(" class=").append(cls);
            sb.append('\n');
            n++;
        }
        store.append(sb.toString());
        store.setLastCollected(now);
        return n;
    }
}
