package dev.timetrack.app.focus

/** One kind of focus session: its defaults and wording. The Dart side mirrors this table. */
data class FocusMode(
    val id: String,
    val minutes: Int,
    val strict: Boolean,
    /** Break length for a block of this many minutes. */
    private val breakRule: (Int) -> Int,
    val goalHint: String,
    val suggestions: List<String>,
) {
    fun breakMinutes(focusMinutes: Int): Int = breakRule(focusMinutes)
}

object FocusModes {
    const val MAX_GOAL = 120
    const val DEFAULT_ID = "CUSTOM"

    private val GENERIC = listOf(
        "walk for a few minutes, away from the desk",
        "look out of a window, at something far away",
        "stand up and stretch: shoulders, back, neck",
    )

    val all: List<FocusMode> = listOf(
        FocusMode("SHIP", 50, false, SessionRules::standardBreak, "what are you shipping?", GENERIC),
        FocusMode(
            "LEETCODE", 45, false, { 5 }, "which problem or pattern?",
            listOf("stand up and look far away; no screens", "walk to the window; let the problem sit", "water and a stretch: shoulders, wrists"),
        ),
        FocusMode(
            "EXAM", 90, true, { SessionRules.standardBreak(it) + 2 }, "which paper or topic?",
            listOf("walk for 10 minutes outside if you can", "water, food, fresh air; no phone", "stand, stretch, look at the horizon"),
        ),
        FocusMode(
            "STUDY", 50, false, SessionRules::standardBreak, "what are you learning?",
            listOf("walk and say the key idea out loud", "look away from the page; recall it from memory", "stretch and drink some water"),
        ),
        FocusMode(DEFAULT_ID, 50, false, SessionRules::standardBreak, "what is this block for?", GENERIC),
    )

    /** Unknown or missing ids (old saved sessions) are CUSTOM, which keeps the old behaviour. */
    fun byId(id: String?): FocusMode = all.firstOrNull { it.id == id } ?: all.last()

    /** One line, trimmed, capped. */
    fun cleanGoal(goal: String?): String =
        (goal ?: "").replace(Regex("\\s+"), " ").trim().take(MAX_GOAL).trim()

    /** "SHIP · goal" or just "SHIP". */
    fun tag(mode: String, goal: String): String {
        val g = cleanGoal(goal)
        return if (g.isEmpty()) mode else "$mode · $g"
    }
}
