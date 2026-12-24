package dev.timetrack.app.focus

import android.content.Context
import dev.timetrack.app.engine.Engines
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/** One phone app as the laptop rates it; a negative score means distracting. */
data class PhoneApp(val pkg: String, val label: String, val score: Double)

/**
 * Reads the optional top-level `phone_apps` list from the laptop's snapshot JSON:
 * `[{"package": "com.instagram.android", "label": "Instagram", "score": -2}, …]`.
 * A missing snapshot, missing field or bad JSON gives an empty list, never an error.
 */
object PhoneApps {
    fun parse(snapshotJson: String?): List<PhoneApp> {
        if (snapshotJson.isNullOrBlank()) return emptyList()
        val arr = try {
            JSONObject(snapshotJson).optJSONArray("phone_apps")
        } catch (e: JSONException) {
            null
        } ?: return emptyList()
        return fromArray(arr)
    }

    /** Only the distracting ones (score < 0), sorted by label. */
    fun distracting(snapshotJson: String?): List<PhoneApp> =
        parse(snapshotJson).filter { it.score < 0 }.sortedBy { it.label.lowercase() }

    fun toJson(apps: List<PhoneApp>): String {
        val arr = JSONArray()
        for (a in apps) arr.put(JSONObject().put("package", a.pkg).put("label", a.label).put("score", a.score))
        return arr.toString()
    }

    fun fromJson(json: String?): List<PhoneApp> {
        if (json.isNullOrBlank()) return emptyList()
        return try {
            fromArray(JSONArray(json))
        } catch (e: JSONException) {
            emptyList()
        }
    }

    /** The one phone_apps reader: the pause screen and the daily limit both use it. */
    fun fromArray(arr: JSONArray): List<PhoneApp> {
        val out = ArrayList<PhoneApp>()
        val seen = HashSet<String>()
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            val pkg = o.optString("package", "").trim()
            if (pkg.isEmpty() || !seen.add(pkg)) continue
            val score = o.opt("score")
            if (score !is Number) continue
            val label = o.optString("label", "").trim().ifEmpty { pkg }
            out.add(PhoneApp(pkg, label, score.toDouble()))
        }
        return out
    }
}

/**
 * The distracting apps, cached in prefs and memory so the accessibility service never parses the
 * snapshot on an event. Refreshed after every sync that may have stored a new snapshot.
 */
object DistractingApps {
    private const val PREFS = "focus"
    private const val KEY = "distracting"

    @Volatile
    private var cache: List<PhoneApp>? = null

    fun list(ctx: Context): List<PhoneApp> {
        cache?.let { return it }
        val saved = prefs(ctx).getString(KEY, null)
        // never filled yet (fresh install or update): read the cached snapshot now, not at the next sync
        if (saved == null) refresh(ctx)
        cache?.let { return it }
        val apps = PhoneApps.fromJson(saved)
        cache = apps
        return apps
    }

    fun packages(ctx: Context): Set<String> = list(ctx).mapTo(HashSet()) { it.pkg }

    fun label(ctx: Context, pkg: String): String = list(ctx).firstOrNull { it.pkg == pkg }?.label ?: pkg

    /** Re-reads the cached snapshot; never throws. */
    fun refresh(ctx: Context) {
        try {
            val apps = PhoneApps.distracting(Engines.get(ctx).snapshotJson())
            prefs(ctx).edit().putString(KEY, PhoneApps.toJson(apps)).apply()
            cache = apps
        } catch (e: Exception) {
            // keep the old list; a bad snapshot must not break syncing
        }
    }

    private fun prefs(ctx: Context) = ctx.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
}
