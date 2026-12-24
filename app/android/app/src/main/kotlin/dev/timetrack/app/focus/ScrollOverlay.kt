package dev.timetrack.app.focus

import android.content.Context
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.ImageDecoder
import android.graphics.drawable.AnimatedImageDrawable
import android.graphics.drawable.GradientDrawable
import android.os.Handler
import android.os.Looper
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView

/**
 * The scroll counter's two windows, both over other apps and neither able to take a touch:
 * a small pill at the top ("😬 27 · 3:05") and a 1x1 px window that is told about every touch
 * outside it (ACTION_OUTSIDE), which is how swipes are counted without an accessibility service.
 * All window work happens on the main thread; the public calls can come from any thread.
 */
class ScrollOverlay(private val ctx: Context, private val counter: ScrollCounter, private val onCount: () -> Unit) {
    private val main = Handler(Looper.getMainLooper())
    private val wm = ctx.getSystemService(WindowManager::class.java)
    private var pill: LinearLayout? = null
    private var label: TextView? = null
    private var animal: ImageView? = null
    private var shown: String? = null // the raw resource now drawn
    private var anim: AnimatedImageDrawable? = null
    private var sensor: View? = null

    /** [text] is "27 · 3:05"; [stage] says which animal sits beside it. */
    fun show(text: String, stage: ScrollPill.Stage) {
        main.post {
            if (pill == null) add()
            setAnimal(stage)
            label?.text = if (anim == null) "${stage.emoji} $text" else text // a text emoji only if the GIF failed
        }
    }

    private fun setAnimal(stage: ScrollPill.Stage) {
        if (shown == stage.resource) return
        shown = stage.resource
        stopAnim()
        val id = ctx.resources.getIdentifier(stage.resource, "raw", ctx.packageName)
        val d = try {
            if (id == 0) null
            else (ImageDecoder.decodeDrawable(ImageDecoder.createSource(ctx.resources, id)) as? AnimatedImageDrawable)
        } catch (e: Exception) {
            null // a GIF that will not decode: the text emoji stands in
        }
        d?.repeatCount = AnimatedImageDrawable.REPEAT_INFINITE
        d?.start()
        anim = d
        animal?.setImageDrawable(d)
        animal?.visibility = if (d == null) View.GONE else View.VISIBLE
    }

    private fun stopAnim() {
        anim?.stop()
        anim = null
        animal?.setImageDrawable(null)
    }

    fun hide() {
        main.post { remove() }
    }

    private fun dp(v: Float) = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, ctx.resources.displayMetrics).toInt()

    private fun statusBarHeight(): Int {
        val id = ctx.resources.getIdentifier("status_bar_height", "dimen", "android")
        return if (id > 0) ctx.resources.getDimensionPixelSize(id) else dp(24f)
    }

    private fun add() {
        val w = wm ?: return
        try {
            // the pill: below the status bar, wraps its text, never takes a touch
            val img = ImageView(ctx).apply { scaleType = ImageView.ScaleType.FIT_CENTER }
            val txt = TextView(ctx).apply {
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
                setTextColor(Color.rgb(0xE6, 0xE6, 0xE8))
                typeface = Typeface.MONOSPACE
            }
            val p = LinearLayout(ctx).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(8f), dp(4f), dp(16f), dp(4f))
                background = GradientDrawable().apply {
                    setColor(Color.argb(0xB3, 0, 0, 0))
                    setStroke(dp(1f), Color.argb(0x33, 0xFF, 0xFF, 0xFF))
                    cornerRadius = dp(30f).toFloat()
                }
                addView(img, LinearLayout.LayoutParams(dp(52f), dp(52f)).apply { rightMargin = dp(8f) })
                addView(txt)
            }
            animal = img
            label = txt
            val pillParams = WindowManager.LayoutParams(
                WindowManager.LayoutParams.WRAP_CONTENT, WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE,
                PixelFormat.TRANSLUCENT,
            ).apply {
                gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL
                y = statusBarHeight() + dp(4f)
            }
            w.addView(p, pillParams)
            pill = p
            // the sensor: 1x1 px, hears ACTION_OUTSIDE for every touch-down anywhere else
            val s = View(ctx).apply {
                setOnTouchListener { _, e ->
                    if (e.actionMasked == MotionEvent.ACTION_OUTSIDE && counter.onTouch(System.currentTimeMillis())) onCount()
                    false
                }
            }
            val sensorParams = WindowManager.LayoutParams(
                1, 1, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL or
                    WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH,
                PixelFormat.TRANSLUCENT,
            ).apply { gravity = Gravity.TOP or Gravity.START }
            w.addView(s, sensorParams)
            sensor = s
        } catch (e: RuntimeException) {
            // permission gone or the window refused: no counter this time, never a crash
            remove()
        }
    }

    private fun remove() {
        val w = wm ?: return
        stopAnim()
        shown = null
        animal = null
        label = null
        for (v in listOfNotNull(pill, sensor)) {
            try {
                w.removeView(v)
            } catch (e: RuntimeException) {
                // already gone
            }
        }
        pill = null
        sensor = null
    }
}
