package dev.timetrack.app.focus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId

class ScrollCounterTest {
    private val utc = ZoneId.of("UTC")
    private val t0 = 1_800_000_000_000L // mid-day UTC
    private fun counter() = ScrollCounter(utc)

    @Test
    fun countsATouchOnlyWhileADistractingAppIsInFront() {
        val c = counter()
        assertFalse(c.onTouch(t0))
        c.onForeground("ig", t0)
        assertTrue(c.onTouch(t0 + 1000))
        assertEquals(1, c.visitSwipes())
        c.onForeground(null, t0 + 2000)
        assertFalse(c.onTouch(t0 + 3000))
        assertEquals(1, c.todayTotal(t0 + 3000))
    }

    @Test
    fun touchesCloserThanTheDebounceCountOnce() {
        val c = counter()
        c.onForeground("ig", t0)
        assertTrue(c.onTouch(t0 + 1000))
        assertFalse(c.onTouch(t0 + 1399))
        assertTrue(c.onTouch(t0 + 1400))
        assertEquals(2, c.visitSwipes())
    }

    @Test
    fun comingBackWithin30SecondsContinuesTheVisit() {
        val c = counter()
        c.onForeground("ig", t0)
        c.onTouch(t0 + 1000)
        c.onForeground(null, t0 + 5000)
        c.onForeground("ig", t0 + 5000 + ScrollCounter.AWAY_MS)
        assertEquals(1, c.visitSwipes())
    }

    @Test
    fun comingBackAfterMoreThan30SecondsStartsANewVisit() {
        val c = counter()
        c.onForeground("ig", t0)
        c.onTouch(t0 + 1000)
        c.onForeground(null, t0 + 5000)
        c.onForeground("ig", t0 + 5001 + ScrollCounter.AWAY_MS)
        assertEquals(0, c.visitSwipes())
        assertEquals(1, c.todayTotal(t0 + 40_000)) // the day's total survives
        assertEquals(0L, c.visitElapsedMs(t0 + 5001 + ScrollCounter.AWAY_MS))
    }

    @Test
    fun anotherAppIsAlwaysANewVisit() {
        val c = counter()
        c.onForeground("ig", t0)
        c.onTouch(t0 + 1000)
        c.onForeground("x", t0 + 2000)
        assertEquals(0, c.visitSwipes())
        c.onTouch(t0 + 3000)
        c.onForeground("ig", t0 + 4000) // straight back, but x was the app in between
        assertEquals(0, c.visitSwipes())
        assertEquals(2, c.todayTotal(t0 + 5000))
    }

    @Test
    fun stayingInTheAppKeepsTheVisitAcrossPolls() {
        val c = counter()
        c.onForeground("ig", t0)
        c.onTouch(t0 + 1000)
        c.onForeground("ig", t0 + 2000)
        c.onForeground("ig", t0 + 90_000)
        assertEquals(1, c.visitSwipes())
        assertEquals(90_000L, c.visitElapsedMs(t0 + 90_000))
    }

    @Test
    fun todayStartsOverOnANewDayAndRestoresAStoredTotal() {
        val day = t0 / 86_400_000
        val c = ScrollCounter(utc, day = day, today = 40)
        assertEquals(40, c.todayTotal(t0))
        assertEquals(0, c.todayTotal(t0 + 86_400_000))
        c.onForeground("ig", t0 + 86_400_000)
        c.onTouch(t0 + 86_400_000 + 1000)
        assertEquals(1, c.todayTotal(t0 + 86_400_000 + 1000))
        assertEquals(day + 1, c.storedDay())
    }

    @Test
    fun animalLadderEscalates() {
        fun r(n: Int) = ScrollPill.stage(n).resource
        assertEquals("scroll_owl", r(0))
        assertEquals("scroll_owl", r(49))
        assertEquals("scroll_cat_face", r(50))
        assertEquals("scroll_cat_face", r(99))
        assertEquals("scroll_panda", r(100))
        assertEquals("scroll_panda", r(5000))
        assertEquals("🦉", ScrollPill.stage(30).emoji)
        assertEquals("😺", ScrollPill.stage(60).emoji)
        assertEquals("🐼", ScrollPill.stage(150).emoji)
    }

    @Test
    fun everyStageHasItsGifInRaw() {
        for (st in ScrollPill.LADDER) {
            assertTrue(st.resource, java.io.File("src/main/res/raw/${st.resource}.gif").isFile)
        }
        assertEquals(ScrollPill.LADDER.map { it.from }.sorted(), ScrollPill.LADDER.map { it.from })
    }

    @Test
    fun pillTextShowsSwipesAndTime() {
        assertEquals("27 · 3:05", ScrollPill.text(27, 185_000))
        assertEquals("0 · 0:00", ScrollPill.text(0, -5))
        assertEquals("120 · 61:01", ScrollPill.text(120, 3_661_000))
    }
}
