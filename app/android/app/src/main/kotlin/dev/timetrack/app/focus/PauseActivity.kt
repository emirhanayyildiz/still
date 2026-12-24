package dev.timetrack.app.focus

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.WindowInsets
import android.widget.LinearLayout
import android.widget.TextView
import android.window.OnBackInvokedDispatcher
import dev.timetrack.app.engine.AndroidUsageSource
import dev.timetrack.app.engine.DailyLimit
import dev.timetrack.app.engine.Engines
import dev.timetrack.app.engine.PhoneSince
import dev.timetrack.app.engine.PhoneUsage
import dev.timetrack.app.engine.SnapshotFacts
import java.time.ZoneId
import kotlin.concurrent.thread
import kotlin.random.Random

/**
 * The black "decrypt" pause shown over a distracting app: how often it was opened today, what you
 * were doing on the laptop and the session you are in, a countdown (10 s, 30 s in a focus
 * session), a dominant full-width "close it" (home screen) at the bottom and a small, secondary "open anyway" that wakes up after the
 * countdown (gone in a strict session). Plain Views, not Flutter, so it is on screen at once.
 */
class PauseActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())
    private lateinit var title: TextView
    private lateinit var context: TextView
    private lateinit var countdown: TextView
    private lateinit var openAnyway: TextView
    private val chips = HashMap<String, TextView>()
    private var urgeId = 0L
    private var shownAt = 0L
    private var urgeTag: String? = null
    private var pkg: String = ""
    private var label: String = ""
    private var remaining = 0
    private var canOpen = true
    private var variant = 0
    private var motion = true
    private var mono: Typeface = Typeface.MONOSPACE
    private var monoMedium: Typeface = Typeface.MONOSPACE

    private val tick = object : Runnable {
        override fun run() {
            remaining--
            showCountdown()
            if (remaining > 0) main.postDelayed(this, 1000)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        motion = Settings.Global.getFloat(contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) != 0f
        mono = font("JetBrainsMono-Regular.ttf")
        monoMedium = font("JetBrainsMono-Medium.ttf")
        setContentView(build())
        if (Build.VERSION.SDK_INT >= 33) {
            onBackInvokedDispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT) { close() }
        }
        bind(intent)
    }

    override fun onStart() {
        super.onStart()
        visible = true
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        if (intent.getStringExtra(EXTRA_PKG) != pkg) bind(intent)
    }

    @Deprecated("Back is handled by OnBackInvokedDispatcher on Android 13+")
    @Suppress("DEPRECATION")
    override fun onBackPressed() {
        close()
    }

    /** Leaving any other way (home, recents, screen off) also ends the pause; it never lingers. */
    override fun onStop() {
        super.onStop()
        visible = false
        if (!isChangingConfigurations) {
            endUrge(UrgeOutcome.LEFT)
            finish()
        }
    }

    override fun onDestroy() {
        endUrge(UrgeOutcome.LEFT)
        main.removeCallbacksAndMessages(null)
        super.onDestroy()
    }

    private fun bind(i: Intent) {
        endUrge(UrgeOutcome.LEFT) // a pause for another app replaces the one still showing
        pkg = i.getStringExtra(EXTRA_PKG) ?: run { finish(); return }
        label = DistractingApps.label(this, pkg)
        val now = System.currentTimeMillis()
        Sessions.reconcile(this) // a missed session alarm must not leave the wrong countdown
        val session = Sessions.load(this)
        beginUrge(if (session.phase(now) == Phase.FOCUS) session.startMs else 0L, now)
        remaining = SessionRules.countdownS(session, now)
        canOpen = SessionRules.openAnyway(session, now)
        // a different phrasing each time, so the friction does not go stale
        val p = Focus.prefs(this)
        variant = p.getInt("pauseVariant", 0)
        p.edit().putInt("pauseVariant", variant + 1).apply()
        main.removeCallbacksAndMessages(null)
        decrypt(title, "you opened $label")
        context.text = ""
        context.tag = null
        showCountdown()
        main.postDelayed(tick, 1000)
        val forPkg = pkg
        thread(name = "pause-opens") {
            val n = opensToday(forPkg)
            main.post { if (n != null && pkg == forPkg && !isFinishing) decrypt(title, "you opened $label ${n}× today") }
        }
        thread(name = "pause-context") {
            val engine = Engines.get(this)
            showContext(forPkg, engine.snapshotJson())
            // the laptop may know something newer: ask, and update the line if it answers in time
            val lastOk = engine.status().lastSyncOkMs ?: 0
            if (System.currentTimeMillis() - lastOk < REFRESH_AFTER_MS) return@thread
            try {
                engine.refreshAndWait(10_000)
                DistractingApps.refresh(this)
            } catch (e: RuntimeException) {
                return@thread
            }
            showContext(forPkg, engine.snapshotJson())
        }
    }

    /** Called off the main thread; puts the work/session line up if this pause is still showing. */
    private fun showContext(forPkg: String, snapshotJson: String?) {
        val text = try {
            PauseLine.text(Sessions.load(this), FocusFacts.work(snapshotJson), System.currentTimeMillis(), variant)
        } catch (e: RuntimeException) {
            null
        } ?: return
        main.post {
            if (pkg == forPkg && !isFinishing && remaining > 0 && context.tag != text) decrypt(context, text)
        }
    }

    private fun opensToday(p: String): Int? = try {
        val src = AndroidUsageSource(this)
        if (!src.hasAccess()) null
        else {
            // the same count and day start as Today: runs of the app, from the laptop's day start
            val now = System.currentTimeMillis()
            val startHour = SnapshotFacts.parse(Engines.get(this).snapshotJson())?.dayStartHour ?: 0
            val from = DailyLimit.dayStartMs(now, ZoneId.systemDefault(), startHour)
            val events = src.events(from - PhoneSince.LOOKBACK_MS, now).toList()
            PhoneSince.opensOf(events, from, now, packageName, PhoneUsage.ignored(this), p)
        }
    } catch (e: RuntimeException) {
        null
    }

    private fun showCountdown() {
        val done = remaining <= 0
        countdown.text = if (done) "your call." else "$remaining s to think it over"
        if (!canOpen) {
            // strict session: stopping the session (in the app) is the way out
            openAnyway.isEnabled = false
            openAnyway.text = "strict session: no open anyway"
            openAnyway.setTextColor(DIM)
            if (done) countdown.text = "not now."
            return
        }
        openAnyway.isEnabled = done
        openAnyway.text = if (done) "open anyway ›" else "open anyway in $remaining"
        openAnyway.setTextColor(if (done) MID else DIM)
    }

    /** One urge per pause screen shown: written now as "left", updated when it ends. */
    private fun beginUrge(sessionStart: Long, now: Long) {
        shownAt = now
        urgeTag = null
        urgeId = Urges.store(this).record(pkg, label, sessionStart) { ContextCapture.now(applicationContext, pkg) } // returns at once; the file is written in the background
        showChips()
    }

    private fun endUrge(outcome: UrgeOutcome) {
        val id = urgeId
        if (id == 0L) return
        urgeId = 0L
        Urges.store(this).finish(id, outcome, ((System.currentTimeMillis() - shownAt) / 1000).toInt()) // queued, no I/O here
    }

    /** "why now?": one tap tags the urge, a second tap on the same chip clears it. Never required. */
    private fun tagUrge(tag: String) {
        val id = urgeId
        if (id == 0L) return
        urgeTag = if (urgeTag == tag) null else tag
        showChips()
        val chosen = urgeTag
        thread(name = "urge-tag") {
            try {
                Urges.store(this).tag(id, chosen)
            } catch (e: RuntimeException) {
                // best effort
            }
        }
    }

    private fun showChips() {
        for ((tag, v) in chips) {
            val on = tag == urgeTag
            v.setTextColor(if (on) Color.BLACK else MID)
            (v.background as? GradientDrawable)?.setColor(if (on) Color.WHITE else Color.BLACK)
        }
    }

    private fun close() {
        endUrge(UrgeOutcome.CLOSED)
        startActivity(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        finish()
    }

    private fun allowAndOpen() {
        if (!canOpen) return
        endUrge(UrgeOutcome.OPENED)
        Focus.tracker(this).allow(pkg, System.currentTimeMillis())
        finish()
        // the app is still underneath in most cases; launching it covers the rest
        packageManager.getLaunchIntentForPackage(pkg)?.let {
            try {
                startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            } catch (e: RuntimeException) {
                // not visible to us or gone: finishing already returned to it
            }
        }
    }

    // ---- views

    private fun dp(v: Float) = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, resources.displayMetrics).toInt()

    private fun font(file: String): Typeface = try {
        Typeface.createFromAsset(assets, "flutter_assets/assets/fonts/$file")
    } catch (e: RuntimeException) {
        Typeface.MONOSPACE
    }

    private fun text(sp: Float, color: Int, face: Typeface = mono) = TextView(this).apply {
        setTextSize(TypedValue.COMPLEX_UNIT_SP, sp)
        setTextColor(color)
        typeface = face
    }

    private fun build(): View {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.BLACK)
            setPadding(dp(24f), dp(20f), dp(24f), dp(28f))
        }
        // edge to edge (targetSdk 35): keep the content clear of the status and navigation bars
        root.setOnApplyWindowInsetsListener { v, insets ->
            val bars = if (Build.VERSION.SDK_INT >= 30) insets.getInsets(WindowInsets.Type.systemBars()) else null
            @Suppress("DEPRECATION")
            v.setPadding(
                dp(24f), dp(20f) + (bars?.top ?: insets.systemWindowInsetTop),
                dp(24f), dp(28f) + (bars?.bottom ?: insets.systemWindowInsetBottom),
            )
            insets
        }
        root.addView(text(11f, DIM).apply { text = "❯ pause" })
        root.addView(View(this), LinearLayout.LayoutParams(0, 0, 1f))
        title = text(30f, Color.WHITE, monoMedium).apply {
            letterSpacing = -0.03f
            setLineSpacing(0f, 1.15f)
        }
        root.addView(title)
        context = text(13f, Color.WHITE).apply { setLineSpacing(0f, 1.3f) }
        root.addView(context, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(14f) })
        countdown = text(13f, MID)
        root.addView(countdown, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(14f) })
        // optional "why now?" chips: small and quiet, they only tag this urge
        val why = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        why.addView(text(11f, DIM).apply { text = "why now?" }, LinearLayout.LayoutParams(-2, -2).apply { rightMargin = dp(10f) })
        for (tag in UrgeTags.ALL) {
            val chip = text(12f, MID).apply {
                text = tag
                setPadding(dp(10f), dp(6f), dp(10f), dp(6f))
                background = GradientDrawable().apply { setColor(Color.BLACK); setStroke(dp(1f), DIM) }
                setOnClickListener { tagUrge(tag) }
            }
            chips[tag] = chip
            why.addView(chip, LinearLayout.LayoutParams(-2, -2).apply { rightMargin = dp(8f) })
        }
        root.addView(why, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(18f) })
        root.addView(View(this), LinearLayout.LayoutParams(0, 0, 1.4f))
        val closeIt = text(24f, Color.BLACK, monoMedium).apply {
            text = "close it"
            gravity = Gravity.CENTER
            letterSpacing = 0.08f
            setBackgroundColor(Color.WHITE)
            isClickable = true
            setOnClickListener { close() }
        }
        root.addView(closeIt, LinearLayout.LayoutParams(-1, dp(112f)))
        openAnyway = text(10f, DIM).apply {
            gravity = Gravity.CENTER
            setPadding(0, dp(10f), 0, dp(4f))
            setOnClickListener { if (isEnabled) allowAndOpen() }
        }
        root.addView(openAnyway, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(16f) })
        return root
    }

    /** Text that arrives scrambled and locks into place left to right, like the app's DecryptText. */
    private fun decrypt(view: TextView, target: String) {
        view.tag = target
        if (!motion) {
            view.text = target
            return
        }
        val frames = 18
        for (f in 0..frames) {
            main.postDelayed({
                if (view.tag != target) return@postDelayed
                val locked = target.length * f / frames
                view.text = buildString {
                    target.forEachIndexed { i, c ->
                        append(if (i < locked || c == ' ') c else GLYPHS[Random.nextInt(GLYPHS.length)])
                    }
                }
            }, f * 30L)
        }
    }

    companion object {
        const val EXTRA_PKG = "pkg"

        /** The pause screen is on screen now (the scroll counter stays out of its way). */
        @Volatile
        var visible = false

        /** Synced this recently: the cached snapshot is fresh enough, so the relay is left alone. */
        private const val REFRESH_AFTER_MS = 60_000L
        private const val GLYPHS = "!<>-_\\/[]{}=+*^?#01x"
        private val MID = Color.rgb(0x8B, 0x8B, 0x90)
        private val DIM = Color.rgb(0x47, 0x47, 0x4B)

        fun show(ctx: Context, pkg: String) {
            val i = Intent(ctx, PauseActivity::class.java)
                .putExtra(EXTRA_PKG, pkg)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_ANIMATION)
            ctx.startActivity(i)
        }
    }
}
