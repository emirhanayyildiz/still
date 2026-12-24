package dev.timetrack.app.engine

import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import java.io.File

/** The one SyncEngine per process, wired to Android. Background work and the UI share it. */
object Engines {
    /** The short-form apps whose install dates the laptop records. */
    val TRACKED = listOf(
        "com.instagram.android", "com.reddit.frontpage", "com.twitter.android",
        "com.snapchat.android", "com.zhiliaoapp.musically", "com.facebook.katana",
    )

    @Volatile
    private var engine: SyncEngine? = null
    @Volatile
    private var state: EngineState? = null

    fun state(ctx: Context): EngineState {
        get(ctx)
        return state!!
    }

    fun get(ctx: Context): SyncEngine {
        engine?.let { return it }
        synchronized(this) {
            engine?.let { return it }
            val app = ctx.applicationContext
            val usage = AndroidUsageSource(app)
            val st = PrefsEngineState(app)
            val e = SyncEngine(
                store = KeystorePairingStore(app),
                buffer = Buffer(File(app.filesDir, "buffer")),
                relayFor = { RelayApi(it) },
                collect = { from, to -> Events.collect(usage, from, to) },
                installed = { installed(app) },
                state = st,
                clock = { System.currentTimeMillis() },
                filesDir = app.filesDir,
                hasUsageAccess = { usage.hasAccess() },
                device = Build.MODEL ?: "android",
            )
            state = st
            engine = e
            return e
        }
    }

    /** First install time of each tracked app, or null when it is not installed. */
    fun installed(ctx: Context): Map<String, Long?> = TRACKED.associateWith { pkg ->
        try {
            ctx.packageManager.getPackageInfo(pkg, 0).firstInstallTime
        } catch (e: PackageManager.NameNotFoundException) {
            null
        }
    }
}
