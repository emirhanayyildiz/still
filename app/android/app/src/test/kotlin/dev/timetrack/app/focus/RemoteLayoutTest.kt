package dev.timetrack.app.focus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

/**
 * Widgets and custom notifications are inflated by another process (RemoteViews), which refuses any
 * element outside a short list: one stray <View> and the launcher shows "can't load widget".
 */
class RemoteLayoutTest {
    private val allowed = setOf(
        "FrameLayout", "LinearLayout", "RelativeLayout", "GridLayout",
        "AnalogClock", "Button", "Chronometer", "ImageButton", "ImageView", "ProgressBar", "TextClock", "TextView", "ViewFlipper",
    )

    @Test
    fun widget_and_notification_layouts_only_use_elements_android_allows() {
        val layouts = File("src/main/res/layout").listFiles { f -> f.name.startsWith("widget_") || f.name.startsWith("notif_") }.orEmpty()
        assertTrue("no layouts found", layouts.isNotEmpty())
        val bad = layouts.sortedBy { it.name }.flatMap { file ->
            val all = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(file).getElementsByTagName("*")
            (0 until all.length).map { all.item(it).nodeName }.filter { it !in allowed }.map { "${file.name}: <$it>" }
        }
        assertEquals(emptyList<String>(), bad)
    }
}
