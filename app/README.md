# timetrack phone app

Android app (Flutter UI, Kotlin engine) that collects phone usage, keeps it in an on-phone buffer
and syncs it to the laptop through the encrypted relay (`protocol/README.md`). It uploads every
15 minutes in the background and instantly when you open it; the laptop's acknowledgement is what
deletes events from the phone. Today shows the laptop's numbers plus a separate "Phone since"
list of what the laptop has not seen yet; the two are never added together.

## Build

Needs Flutter **3.47.9** (`~/SDKs/flutter-sdk`), the Android SDK at `/usr/lib/android-sdk` and
JDK 17 (`flutter config --jdk-dir /usr/lib/jvm/java-17-openjdk-amd64` if `flutter doctor`
complains).

```sh
cd app
flutter build apk --debug          # quick check
flutter build apk --release        # needs the release key below
```

### Release key (once)

The keystore lives outside the repo and is never committed:

```sh
mkdir -p ~/.config/timetrack
keytool -genkeypair -keystore ~/.config/timetrack/app-release.jks -alias timetrack \
  -keyalg RSA -keysize 4096 -validity 10000
chmod 600 ~/.config/timetrack/app-release.jks
```

Then create `app/android/key.properties` (gitignored, mode 600):

```properties
storeFile=~/.config/timetrack/app-release.jks
storePassword=…
keyAlias=timetrack
keyPassword=…
```

Keep the keystore backed up. An APK signed with another key cannot update the installed app.
You would have to uninstall it, and that deletes the events still waiting on the phone. The build
refuses to make a release APK without `key.properties` rather than fall back to the debug key.

## Install

Over USB with debugging on:

```sh
adb install -r build/app/outputs/flutter-apk/app-release.apk
```

Or copy `app-release.apk` to the phone and open it (allow installs from that app once).

## First run

The Setup screen lists four checks, each with a button:

1. **Usage access**: Settings → Usage access → timetrack → allow.
2. **Notifications**: allow, so the app can warn you when sync has stalled for a day.
3. **Battery "Unrestricted"**: Samsung puts apps to sleep. Settings → Apps → timetrack →
   Battery → Unrestricted, or background sync stops after a few days.
4. **Pair**: run `uv run timetrack pair` on the laptop and scan the QR it shows (or paste the
   `tt1:` code). Pairing again with a new code (`timetrack pair --new`) re-sends every event the
   laptop had not confirmed yet.

When all four show ● the app opens Today.

The UI is black and white in JetBrains Mono, with text that decrypts into place. Android's
**Settings → Accessibility → Remove animations** turns all of that motion off.

## Focus: pause screen and grey hours

**Status → Focus** holds two switches. Both are easy to turn off and just as easy to turn back on.

### Pause screen

When you open an app that the laptop scores as distracting (`phone_apps` in the snapshot,
score < 0), a black screen comes up first. It shows how many times you opened that app today and
counts down 10 s. **close it** goes to the home screen, and so does Back. **open anyway** wakes
up when the countdown ends, and the app is then left alone for 5 minutes. The Focus page lists
the apps it will pause. The list is empty until a synced snapshot includes them.

It uses no accessibility service: UPI and banking apps refuse to run while one they don't know
is on. Instead a quiet foreground service ("pause screen on" notification) reads usage events
about once a second while the screen is on, so the pause screen can arrive about a second after
the app opens. It needs:

1. Usage access (already given in Setup for screen time).
2. **Display over other apps**: Status → Focus → **Allow display over other apps**. Android lets
   a background app open the pause screen only with it.
3. Battery set to **Unrestricted** (Setup asks), so the watcher may start again by itself after
   a reboot or when Android stopped it. Without Unrestricted, Android may refuse that restart;
   the watcher then stays off until you open timetrack, which starts it again.

The **pause before distracting apps** switch on the Focus page turns pausing off and on without
going back into Android's settings.

### Grey hours

The screen goes black and white inside a daily window, 22:00–08:00 by default. Change the window
on the Focus page. It turns on Android's colour correction (monochromacy) and afterwards restores
whatever colour correction you had before. Android lets only adb grant the permission it needs,
so do this once over USB, with USB debugging on:

```sh
adb shell pm grant dev.timetrack.app android.permission.WRITE_SECURE_SETTINGS
```

The Focus page shows this command, with a copy button, until the permission is granted. It
survives app updates but not an uninstall. The switch is checked again at each window edge, after
a reboot or a clock change, when the app opens and on every background sync, so a missed alarm
fixes itself by the next sync. Turning grey hours off brings the colour back at once.

If the screen ever stays grey (the app was uninstalled or its data cleared while grey, or the
permission was taken away), timetrack cannot undo it: turn it off by hand in Settings →
Accessibility → Colour correction. The Focus page says so when it sees grey stuck on.

### Focus modes: what and why

Every block has a **mode** and an optional one-line **goal** ("why am I focusing?"). Chips above the
start buttons pick the mode (the last one is remembered, and so is the goal per mode): **SHIP**
50 min, **LEETCODE** 45, **EXAM** 90 and strict on, **STUDY** 50, **CUSTOM** 50. The mode sets the
highlighted length, the strict default (still changeable), the break (LEETCODE 5 min, EXAM +2) and
its suggestion. One tap on a length still starts at once; the goal is never required. "SHIP · goal"
shows on the timer, DESK, the break and summary notifications, and the pause screen says "you're in
SHIP: goal" during a block (a calm line, no extra step to close it). The Focus page keeps a small
capped history of finished blocks and shows "this week: SHIP 3h 20m · EXAM 1h 30m". Phone only: the
laptop is not told the mode or goal.

### Focus sessions

The top of the Focus page starts a block of **25 / 50 / 90 min** (50 is the default). The block
runs on the phone and is kept there, so it works with the laptop offline ("laptop offline: phone
only"). When the laptop is online it gets `focus_start` / `focus_stop` too. During a block:

- the pause screen waits **30 s** instead of 10 and says how long is left. With the per-session
  **strict** switch (off by default) it has no "open anyway"; stopping the session is the way out;
- with **Do Not Disturb access** (the Focus page has a button to grant it) the phone goes to
  priority-only and gets your own setting back afterwards. If DND was already on, or you change
  it during the block, timetrack leaves your setting alone.

When the block ends, a break runs: 5 min after ≤ 25, 8 after ≤ 50, 10 after longer blocks. Its
notification suggests something away from the phone and has **+5 min** (once). A "back to work"
notice follows. The pause screen stays on during the break. The next time Focus or DESK opens, it
asks for one "next step" line, kept on the phone and shown on DESK and at the next start. When
the laptop answers, a summary notification gives its numbers for the block. Alarms at each edge,
the 15-minute workers and the app opening all re-check the session, so a missed alarm fixes
itself.

The pause screen also says what you left: "you were in VS Code 2 min ago · 38 min focused" (from
the laptop's snapshot, when under 30 min old). It asks the laptop for newer numbers in the
background and rotates its phrasings.

**DESK** (from Focus or Today) is a full-screen dim timer that keeps the screen on while it is open:
time left in the block or break (or start buttons), productive time today, what the laptop is on
and the next step. It refreshes every 2 min and drifts a few pixels each minute.

### Save for later

Text shared to timetrack opens the LAPTOP tab. There, **open on laptop** sends it now and **save for
later** adds it to the laptop's later list. The LATER section lists what is waiting, each with
**done**.

## Urge tracking

Every time the pause screen comes up for a distracting app counts as one **urge**. The phone
keeps one record per pause: when, which app, whether a focus session was running, how it ended
(`closed` = close it / Back / home, `opened` = open anyway, `left` = the screen went away another
way), how many seconds it was up, and an optional tag. Under the countdown are three small chips,
`stress` · `bored` · `habit` ("why now?"). One tap tags the urge, a second tap clears it; they are
never required and never delay "close it".

**Held** means you did not open the app: you closed the pause or it went away on its own; only
"open anyway" is not held. The Focus page has an URGES section: today's count and "held 5 of 7", this
block's count while a session runs, a 24-bar by-hour strip for the last 7 days, the tag split,
the 7-day trend against the 7 before, the days in a row with fewer urges, and one plain sentence
("most urges 3–5 pm, mostly stress"). DESK shows "urges this block: 2, held 2" during a session,
and the session summary notification and the end-of-session sheet carry urges and held. The
last urge can be tagged afterwards from the Focus page.

Records live in `urges.jsonl` in the app's private files (one JSON object per line, the newest
90 days). **The data stays on the phone only.** It is not synced to the laptop or the relay;
uploading it (so the laptop could show urges next to its own focus numbers) would be a separate
follow-up, with its own protocol change.

## Scroll counter

While a distracting app (the pause screen's list) is in front, a small pill at the top of the screen
shows an animated animal, your swipes this visit and how long the visit has lasted ("27 · 3:05").
The animal escalates with the swipes: owl (0-49), cat face (50-99), panda (100+). Today's total shows on the Focus page ("scrolled today: 214
swipes"). The switch is in Focus → SETTINGS (on by default); it needs "display over other apps"
and is simply off without it.

How it works, with no accessibility service (that breaks UPI and banking apps): the pill and a
1x1 px window, both over other apps and neither able to take a touch, exist only while a
distracting app is in front and no pause screen is showing. The 1x1 window is told about every
touch outside it, and each touch (400 ms apart at most once) counts as one swipe. A visit is one
stay in an app; coming back within 30 s continues it. **This is an estimate**: it counts touches,
taps included, as a stand-in for reels scrolled, not an exact number. Nothing is drawn or counted
in any other app, and nothing leaves the phone.

Animals: Microsoft Fluent Emoji (animated), MIT license (see `THIRD_PARTY.md`),
112x112 GIFs in `android/app/src/main/res/raw/` (the pill) and `assets/animals/` (the Focus page). If a GIF cannot be decoded, a text emoji
of the same animal is shown instead.

## Pausing and stopping a session

**Stop** ends the block on the phone at once; the laptop is told in the background and its answer
appears when it arrives, so a slow or absent laptop never holds the button. A 5 s "undo" after a
stop brings the block back with the time it had left. **Pause** (phone only) freezes the remaining
time, turns Do Not Disturb and the 30 s pause-screen delay back to normal, and leaves the laptop's
session running; **resume** restores the time, the alarm and Do Not Disturb. A block paused for 15
minutes ends by itself (one notice). Breaks cannot be paused.

## Status rows

| Row | ● (ok) when; a bad row is shown inverted |
|---|---|
| Last collected | usage access is on and events were read in the last 24 h |
| Last upload | nothing is waiting, or an upload went through in the last 24 h |
| Laptop confirmed | nothing is waiting, or the laptop acked an upload in the last 24 h |
| Waiting on the phone | events not yet confirmed by the laptop (kept until it acks them) |
| Laptop data | the laptop's last snapshot is under 48 h old |
| Relay reachable | the last sync round reached the relay without an error |

**Last error** shows why the last round failed (no network, relay busy, pairing refused, …).
**Sync now** runs a round immediately. If there has been no successful sync for 24 h, or usage
access is off, the phone shows one notification per day.

## Tests

```sh
cd app && flutter test && flutter analyze
cd app/android && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 ./gradlew :app:testDebugUnitTest
uv run pytest tests/test_phone_app_interop.py   # from the repo root, after the Kotlin tests
```

The Kotlin tests check the crypto against `protocol/vectors.json` and leave a sealed upload in
`app/build/interop/` that the Python test opens and ingests with the laptop's code. If you run
`./gradlew` before any `flutter build`, run `flutter build apk --debug` once first (it generates
`gradlew` and the wrapper jar).

`test/fixtures/snapshot_*.json` are real `build_snapshot` output (demo database and an empty
one). Regenerate them if the snapshot schema changes.
