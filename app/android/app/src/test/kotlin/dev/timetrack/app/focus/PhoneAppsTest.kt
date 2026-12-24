package dev.timetrack.app.focus

import org.junit.Assert.assertEquals
import org.junit.Test

class PhoneAppsTest {
    private val snapshot = """
        {"v": 1, "generated_at": 1, "today": {"total_s": 0},
         "phone_apps": [
           {"package": "com.instagram.android", "label": "Instagram", "score": -2},
           {"package": "org.wikipedia", "label": "Wikipedia", "score": 1},
           {"package": "com.reddit.frontpage", "label": "Reddit", "score": -1},
           {"package": "com.whatsapp", "label": "WhatsApp", "score": 0},
           {"package": "", "label": "no package", "score": -2},
           {"package": "no.score", "label": "No score"},
           {"package": "com.instagram.android", "label": "dup", "score": 3},
           {"package": "com.zhiliaoapp.musically", "score": -2.0},
           {"package": "com.netflix.mediaclient", "label": "Netflix", "score": -0.5},
           "junk"
         ]}
    """.trimIndent()

    @Test
    fun parsesEveryValidEntry() {
        val apps = PhoneApps.parse(snapshot)
        assertEquals(
            listOf("com.instagram.android", "org.wikipedia", "com.reddit.frontpage", "com.whatsapp", "com.zhiliaoapp.musically",
                "com.netflix.mediaclient"),
            apps.map { it.pkg },
        )
        assertEquals("Instagram", apps[0].label) // the first entry wins over a duplicate
    }

    @Test
    fun distractingIsANegativeScoreSortedByLabel() {
        val got = PhoneApps.distracting(snapshot)
        assertEquals(
            listOf(
                PhoneApp("com.zhiliaoapp.musically", "com.zhiliaoapp.musically", -2.0), // no label: the package
                PhoneApp("com.instagram.android", "Instagram", -2.0),
                PhoneApp("com.netflix.mediaclient", "Netflix", -0.5), // a fraction below zero still counts
                PhoneApp("com.reddit.frontpage", "Reddit", -1.0),
            ),
            got,
        )
    }

    @Test
    fun missingFieldSnapshotOrBadJsonGiveNothing() {
        assertEquals(emptyList<PhoneApp>(), PhoneApps.parse("""{"v": 1, "today": {}}"""))
        assertEquals(emptyList<PhoneApp>(), PhoneApps.parse("""{"phone_apps": null}"""))
        assertEquals(emptyList<PhoneApp>(), PhoneApps.parse("""{"phone_apps": {"a": 1}}"""))
        assertEquals(emptyList<PhoneApp>(), PhoneApps.parse(null))
        assertEquals(emptyList<PhoneApp>(), PhoneApps.parse(""))
        assertEquals(emptyList<PhoneApp>(), PhoneApps.parse("not json"))
    }

    @Test
    fun cacheJsonRoundTrips() {
        val apps = PhoneApps.distracting(snapshot)
        assertEquals(apps, PhoneApps.fromJson(PhoneApps.toJson(apps)))
        assertEquals(emptyList<PhoneApp>(), PhoneApps.fromJson(null))
        assertEquals(emptyList<PhoneApp>(), PhoneApps.fromJson("{"))
    }
}
