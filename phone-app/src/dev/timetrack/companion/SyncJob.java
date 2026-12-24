package dev.timetrack.companion;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;

/** Every ~15 min: copy new usage events into the buffer, then try the laptop. */
public final class SyncJob extends JobService {
    private static final int JOB_ID = 4242;

    static void schedule(Context ctx) {
        JobScheduler js = ctx.getSystemService(JobScheduler.class);
        if (js.getPendingJob(JOB_ID) != null) return;
        JobInfo job = new JobInfo.Builder(JOB_ID, new ComponentName(ctx, SyncJob.class))
            .setPeriodic(15 * 60 * 1000L)
            .setPersisted(true)
            .build();
        js.schedule(job);
    }

    /** Collect + sync on the calling thread (call from a background thread). */
    static String runOnce(Context ctx) {
        Store store = new Store(ctx);
        try {
            Collector.collect(ctx, store);
        } catch (Exception e) {
            store.setStatus("Could not read usage: " + e);
        }
        return BtSync.sync(ctx, store);
    }

    @Override
    public boolean onStartJob(JobParameters params) {
        new Thread(() -> {
            runOnce(this);
            jobFinished(params, false);
        }, "timetrack-sync").start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        return true;   // reschedule; the buffer is kept, so nothing is lost
    }
}
