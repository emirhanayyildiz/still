# timetrack: Stage 0 research

Sources: product pages and comparisons for ActivityWatch, RescueTime, Rize, Timing, WakaTime,
Toggl Track, StayFree, ActionDash, Digital Wellbeing, iOS Screen Time, one sec, and Opal; ActivityWatch
forum and GitHub issues; AOSP `UserUsageStatsService.java`; the niri IPC docs and issue tracker; the
one sec PNAS 2023 study; and blog and HN posts on personal time tracking. Many comparison pages are
written by vendors, so I've used them for feature lists, not for quality claims. Some product details
(for example ActivityWatch's regex categories and RescueTime's −2…+2 scale) come from what I already
knew about these tools, not from this round of searching.

Probed directly on this machine (2026-10-31): niri 26.04, real `niri msg --json event-stream` output,
DankMaterialShell (`dms run`) as the shell, adb present, Ollama with qwen3:4b / qwen2.5 / gemma2 / llama3.
Missing: `uv`, `swayidle`, `gh`, `playerctl`, `swaylock` (it's bound in config but not installed).

## 1. Feature matrix

Value is to you (H/M/L). Effort: S < 1 day, M 1–2 days, L > 2 days or needs a new app.

| # | Feature | Seen in | Value | Effort | Build? |
|---|---------|---------|:-----:|:------:|:------:|
| 1 | Automatic focused-window tracking (app_id + title) | ActivityWatch, RescueTime, Rize, Timing | H | M | **yes** |
| 2 | Browser site detection from window title | ActivityWatch (via ext), Timing, RescueTime | H | S | **yes** |
| 2b | Exact URL via a tiny local Firefox extension (title prefix) | aw-watcher-web, Timing | H | M | **ask** |
| 3 | AFK/idle detection (3 min), with the idle period backdated | all desktop trackers | H | M | **yes** |
| 4 | "Media playing = active" (watching video ≠ AFK) | ActivityWatch ("audible as active") | H | S | **yes** |
| 5 | Lock screen and suspend excluded | Timing, ActivityWatch | H | S | **yes** |
| 6 | Regex category rules (app/title/site/package) | ActivityWatch, Timing, RescueTime | H | S | **yes** |
| 7 | Productivity score −2…+2 per category | RescueTime | H | S | **yes** |
| 8 | Retroactive recategorize | ActivityWatch, Timing | H | S | **yes** |
| 9 | "Top uncategorized" fixer UI | Timing, RescueTime | H | M | **yes** |
| 10 | Deep-work / focus sessions (≥25 min productive) | Rize, RescueTime FocusTime | H | M | **yes** |
| 11 | Context-switch and fragmentation metrics | Rize | H | S | **yes** |
| 12 | Goals/limits with streaks | RescueTime, WakaTime, StayFree, Digital Wellbeing | H | M | **yes** |
| 13 | Desktop notification when a limit is exceeded (`notify-send`) | RescueTime alerts, StayFree | M | S | **built** (+ short-form, breaks, downtime, recap) |
| 14 | Friction/"pause before opening" intervention | one sec, Opal | H* | L | **built for Firefox** (phone still needs an app) |
| 15 | Hard blocking / app timers | Digital Wellbeing, Opal, StayFree | M | L | no |
| 16 | Phone per-app foreground time | Digital Wellbeing, StayFree, ActionDash, aw-android | H | M | **yes** |
| 17 | Phone unlocks/pickups | Digital Wellbeing, iOS, ActionDash | H | S | **yes** (from `KEYGUARD_HIDDEN`) |
| 18 | First app opened after a pickup | iOS Screen Time | M | S | **yes** (cheap once events exist) |
| 19 | Notification counts per app | Digital Wellbeing, iOS | M | M | **built** (from dumpsys) |
| 20 | Timeline (Gantt) view | ActivityWatch, Timing, Rize | H | M | **yes** |
| 21 | Hour × weekday heatmap | RescueTime (similar) | H | S | **yes** |
| 22 | Trends, rolling averages, period-vs-period comparison | all | H | S | **yes** |
| 23 | Weekly report | Rize, RescueTime, WakaTime emails | H | S | **yes** (markdown + PNGs) |
| 24 | Auto-generated insight cards | Rize, RescueTime highlights | H | M | **yes** |
| 25 | LLM-written weekly summary | Rize AI, Dayflow | M | S | **yes, optional (Ollama)** |
| 26 | Distraction triggers ("what were you doing right before Instagram?") | none seen; novel | H | S | **yes** |
| 27 | Project detection from editor/terminal titles (VS Code `… - <project> - Visual Studio Code`) | WakaTime, Timing | M | S | **built** |
| 28 | Privacy: exclude/redact titles by rule (private windows, password manager) | ActivityWatch, Timing | M | S | **yes** |
| 29 | CSV/JSON export | ActivityWatch | M | S | **yes** |
| 30 | Status-bar widget (DMS/waybar JSON) showing today's score | Rize, RescueTime | M | S | **built** (`timetrack bar`) |
| 31 | Manual timers, projects, billing | Toggl, Timing, Rize | L | M | no |
| 33 | Focus sessions with live distraction alerts | Opal, Rize | H | S | **built** (`timetrack focus`) |
| 34 | YouTube Shorts → normal video redirect | popular "remove Shorts" extensions | H | S | **built** (Firefox helper) |
| 35 | Downtime / bedtime nudges | iOS Screen Time, Digital Wellbeing | M | S | **built** (laptop) |
| 32 | Screenshots/screen recording | Dayflow, employee monitors | L | M | no (privacy, noise) |

\*The one sec PNAS study (N=280, 6 weeks) reported 57% fewer target-app opens. The app's developer
co-authored it. It's the strongest evidence in this space, but it needs an on-phone app, so it's out of
scope here.

## 2. Insights that change behavior

Recurring lessons from users and researchers:

1. **Weekly review beats real-time dashboards.** Most writers say the weekly review is what produced
   change; constant monitoring mostly causes guilt. → Make `timetrack report` and the Insights tab the
   main product.
2. **Compare to your own baseline, not absolutes.** "+42 min of YouTube vs your 4-week average" works;
   "you used YouTube 2 h" doesn't. All cards show a delta against the rolling baseline.
3. **Name the slip window.** "11 pm–1 am, Instagram, 5 of 7 nights" is actionable. That's the heatmap
   plus the auto-detected worst hour band.
4. **Find the trigger, not just the sink.** The app/category used just before each distracting session
   ("62% of Reddit sessions start within 1 min of a terminal build") points at a fix, such as a break
   habit, which "Reddit = bad" does not.
5. **Annualize the cost.** "35 min/day = 213 h/year ≈ 5 work-weeks" lands harder than minutes.
6. **Celebrate wins first.** Lead with the longest focus block and the best day, then show losses.
   Reviewers who did this kept the habit; shame-first framing led people to quit tracking.
7. **Goals with streaks** (≤30 min Instagram, ≥3 h deep work). Missing one day shouldn't feel like
   failure, so also show "4 of the last 7 days".
8. **Phone pickups during laptop focus** are a direct measure of interrupted deep work.
9. **Late-night use vs next-day focus.** A sleep proxy (last activity at night, first in the morning) set
   against next-day deep-work hours.
10. **Fragmentation.** Median uninterrupted stretch and switches per hour. Rize reports that this, not
    total hours, tracks how a day feels.
11. **Suggestions are rule-based and tied to evidence.** For example, if the slip window is after 10 pm,
    suggest a phone-free hour or app limit; if the trigger is "after build", suggest a 2-min break.
12. **Hawthorne caveat:** the first 1–2 weeks of tracking look better than normal. Baselines should
    ignore the first week, or the report should warn about it.

## 3. Pitfalls others hit, and how we avoid them

### Wayland window tracking
- Wayland has no global "active window" API. ActivityWatch's Wayland watcher needs
  `wlr-foreign-toplevel`, and community posts say niri users have to find and configure a third-party
  watcher. **We avoid this with niri IPC**, which I verified emits `WindowsChanged` (full list with
  `is_focused`) on connect, then incremental events.
- **Titles change without a focus change** (switching tabs in Firefox or files in VS Code), so a new
  session has to start on a title change of the focused window, not just on focus changes.
- **Generic app_ids:** the Claude desktop app shows up as `app_id: "electron"` with title "Claude"
  (seen in your real event stream). Categories must be able to match on the title, not only the app_id.
- Firefox titles hold only the page title (`"GitHub — Mozilla Firefox"`), not the URL. Site detection
  from titles works for big sites (YouTube, GitHub, Reddit) but misses the long tail and can't reliably
  tell Shorts from normal videos. A local extension that prefixes the URL host fixes that (row 2b).
- Private-window titles should be redactable.

### AFK
- **Input-only AFK marks video watching as AFK.** This is the most-repeated ActivityWatch complaint;
  their fix was "audible as active". Our approach: swayidle's normal idle notification respects idle
  inhibitors (Firefox inhibits during video playback), plus a check over MPRIS/D-Bus for anything
  `Playing`.
- **The first 3 minutes of idle must be backdated.** When idle fires at t, the user actually left at
  t−180 s. The session has to be closed at t−180 s, not t.
- **Lock screen:** swayidle's `lock`/`unlock` hooks come from logind signals, not from the real locker.
  Your locker is probably DMS's built-in one. Whether it sets logind `LockedHint` needs a live test (it's
  `no` right now). Fallback: treat lock as AFK once idle fires.
- **Suspend:** watch logind `PrepareForSleep` and also catch wall-clock jumps against `time.monotonic()`,
  which doesn't advance during suspend.
- **Crash or power loss:** close dangling sessions on startup at the last heartbeat/flush time, never at
  "now".

### Android usage stats
- The `dumpsys usagestats` format isn't documented and changes between versions. From AOSP source, event
  lines are `key=value` pairs: `time`, `type`, `package`, `class`, `instanceId`, `taskRootPackage`,
  `flags` …, and per-interval aggregations include `screen-interactive`, `keyguard-shown` and
  `keyguard-hidden` counts. **The parser must be checked against a dump from your phone.**
- `ACTIVITY_RESUMED`/`PAUSED` are per **activity**, not per package, so they have to be paired by
  `instanceId`/class. Ignore events left unpaired across `DEVICE_SHUTDOWN`/`DEVICE_STARTUP`.
- **Event history is only kept for a few days** (daily aggregates last longer), so sync often (daily
  auto-sync when the phone is reachable). Aggregate `totalTimeUsed` vs `totalTimeVisible` vs Digital
  Wellbeing numbers will all differ somewhat. StayFree users report "half of Digital Wellbeing" for some
  apps.
- "Screen interactive" isn't the same as "display on", and apps shown over the lock screen leave the
  keyguard shown (from an aw-android PR). Count pickups as `KEYGUARD_HIDDEN`.
- Wireless ADB: Android 11+ pairs once, but the connect port changes whenever wireless debugging is
  toggled. Use `adb mdns services` to find the phone automatically.
- aw-android exports use the standard ActivityWatch JSON (buckets → events with an ISO-UTC
  `timestamp`, `duration`, and `data`). Bucket IDs need to be confirmed against a real export.

## 4. Proposed shortlist (v1)

**Laptop:** niri IPC collector · title-change splitting · AFK with backdating + media-aware · lock/suspend
handling · crash-safe flushing · systemd user service · privacy redaction rules.
**Phone:** dumpsys sync (sessions, pickups, first app after pickup) with mDNS auto-connect · aw-android
JSON import · dedupe · friendly names.
**Categories:** YAML regex rules · −2…+2 scores · recategorize · uncategorized fixer.
**Insights:** trends/rolling/period deltas · ranked time sinks with % change · heatmap · switches and
fragmentation · deep-work blocks and streaks · doomscroll (long distracting sessions, pickup bursts,
late night) · laptop vs phone · phone pickups during laptop focus · goals with streaks · trigger
analysis · annualized cost · insight cards + rule-based suggestions · optional Ollama summary.
**Interfaces:** rich CLI · Streamlit dark dashboard · weekly markdown report with PNGs · CSV/JSON export ·
`timetrack demo`.
**Later:** limit-exceeded notifications · project detection · status-bar widget · notification counts.
**No:** blocking/interventions, manual timers/billing, screenshots.

## 5. Update 2026-12: phone sync through an encrypted relay

ADB and Bluetooth both needed the phone and laptop near each other (same Wi-Fi with wireless
debugging switched on, or Bluetooth range), and wireless debugging turns itself off after reboots
and network changes, so phone data arrived late or not at all. The phone app now uploads its usage
to a relay that the owner deploys on Cloudflare's free plan, and the laptop fetches it over HTTPS
and a WebSocket; the laptop still opens no port. Everything is end-to-end encrypted with
ChaCha20-Poly1305 under a key that only the phone and laptop hold (shared by QR code), so the relay
stores ciphertext, timestamps and sizes, never usage data. This is why the phone app now has the
`INTERNET` permission, which it deliberately lacked before; it talks only to the paired relay. The
ADB and Bluetooth code stays for manual use. Tailscale is used separately for SSH and the remote
dashboard, not for sync. Wire format: `protocol/README.md`.
