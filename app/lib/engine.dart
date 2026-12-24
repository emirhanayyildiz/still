/// Typed wrapper over the `timetrack/engine` MethodChannel. All sync, crypto and storage live in
/// the Kotlin engine; Flutter only asks it for state and shows it.
library;

import 'dart:convert';

import 'package:flutter/services.dart';

import 'stress.dart';
import 'snapshot.dart';

export 'stress.dart';

DateTime? _ms(Object? v) => v is num ? DateTime.fromMillisecondsSinceEpoch(v.toInt()) : null;

class Checks {
  const Checks({
    required this.usageAccess,
    required this.notifications,
    required this.batteryUnrestricted,
    required this.paired,
  });
  final bool usageAccess, notifications, batteryUnrestricted, paired;
  bool get allOk => usageAccess && notifications && batteryUnrestricted && paired;

  factory Checks.fromMap(Map<Object?, Object?> m) => Checks(
        usageAccess: m['usageAccess'] == true,
        notifications: m['notifications'] == true,
        batteryUnrestricted: m['batteryUnrestricted'] == true,
        paired: m['paired'] == true,
      );
}

class EngineStatus {
  const EngineStatus({
    this.paired = false,
    this.usageAccess = false,
    this.lastCollected,
    this.lastUpload,
    this.lastAckSeq = 0,
    this.lastAck,
    this.buffered = 0,
    this.snapshotAt,
    this.lastSyncOk,
    this.relayOk = false,
    this.lastError,
  });

  final bool paired, usageAccess, relayOk;
  final DateTime? lastCollected, lastUpload, lastAck, snapshotAt, lastSyncOk;
  final int lastAckSeq, buffered;
  final String? lastError;

  factory EngineStatus.fromMap(Map<Object?, Object?> m) => EngineStatus(
        paired: m['paired'] == true,
        usageAccess: m['usageAccess'] == true,
        lastCollected: _ms(m['lastCollectedMs']),
        lastUpload: _ms(m['lastUploadMs']),
        lastAckSeq: (m['lastAckSeq'] as num?)?.toInt() ?? 0,
        lastAck: _ms(m['lastAckMs']),
        buffered: (m['buffered'] as num?)?.toInt() ?? 0,
        snapshotAt: _ms(m['snapshotMs']),
        lastSyncOk: _ms(m['lastSyncOkMs']),
        relayOk: m['relayOk'] == true,
        lastError: m['lastError'] as String?,
      );
}

class AppUsage {
  const AppUsage(this.package, this.seconds, [this.opens]);
  final String package;
  final int seconds;

  /// Times opened (runs, as on the laptop); null where not counted.
  final int? opens;
}

/// The phone's own day from Android: apps (≥ 30 s, longest first), opens and unlocks.
class PhoneDay {
  const PhoneDay(this.apps, this.opens, this.unlocks);
  static const empty = PhoneDay([], 0, 0);
  final List<AppUsage> apps;
  final int opens, unlocks;
  int get totalS => apps.fold(0, (s, a) => s + a.seconds);

  factory PhoneDay.fromMap(Map<Object?, Object?> m) => PhoneDay(
        [
          for (final e in (m['apps'] as List?) ?? const [])
            if (e is Map) AppUsage(e['package'] as String, (e['seconds'] as num).toInt(), (e['opens'] as num?)?.toInt()),
        ],
        (m['opens'] as num?)?.toInt() ?? 0,
        (m['unlocks'] as num?)?.toInt() ?? 0,
      );
}

/// How a remote-control command went: laptops that heard it (0 = offline), or what failed.
class CommandResult {
  const CommandResult(this.listeners, this.error);
  final int listeners;
  final String? error;
  bool get offline => error == null && listeners == 0;
}

/// One app the pause screen stops in front of.
class FocusApp {
  const FocusApp(this.package, this.label);
  final String package, label;
}

/// Pause screen and grey hours, as the Focus settings show them.
class FocusState {
  const FocusState({
    this.pauseOn = false,
    this.serviceOn = false,
    this.apps = const [],
    this.greyOn = false,
    this.greyStart = 22 * 60,
    this.greyEnd = 8 * 60,
    this.greyPermission = false,
    this.greyActive = false,
    this.scrollOn = true,
    this.scrollToday = 0,
    this.weekendBypass = false,
  });

  /// The in-app switch, and whether Android lets the pause screen open over other apps.
  final bool pauseOn, serviceOn;

  /// The apps the laptop marks as distracting; empty until a snapshot lists them.
  final List<FocusApp> apps;
  final bool greyOn, greyPermission, greyActive;

  /// The scroll counter pill, and the swipes it counted today (an estimate: touches, not reels).
  final bool scrollOn;
  final int scrollToday;

  /// No pause screen on Saturday and Sunday.
  final bool weekendBypass;

  /// Minutes after local midnight.
  final int greyStart, greyEnd;

  /// Pausing happens only when both switches are on.
  bool get pausing => pauseOn && serviceOn;

  FocusState copyWith({bool? pauseOn, bool? serviceOn, List<FocusApp>? apps, bool? greyOn, int? greyStart,
          int? greyEnd, bool? greyPermission, bool? greyActive, bool? scrollOn, int? scrollToday,
          bool? weekendBypass}) =>
      FocusState(
        pauseOn: pauseOn ?? this.pauseOn,
        serviceOn: serviceOn ?? this.serviceOn,
        apps: apps ?? this.apps,
        greyOn: greyOn ?? this.greyOn,
        greyStart: greyStart ?? this.greyStart,
        greyEnd: greyEnd ?? this.greyEnd,
        greyPermission: greyPermission ?? this.greyPermission,
        greyActive: greyActive ?? this.greyActive,
        scrollOn: scrollOn ?? this.scrollOn,
        scrollToday: scrollToday ?? this.scrollToday,
        weekendBypass: weekendBypass ?? this.weekendBypass,
      );

  factory FocusState.fromMap(Map<Object?, Object?> m) => FocusState(
        pauseOn: m['pauseOn'] == true,
        serviceOn: m['serviceOn'] == true,
        apps: [
          for (final a in (m['apps'] as List?) ?? const [])
            if (a is Map) FocusApp(a['package'] as String, (a['label'] as String?) ?? a['package'] as String),
        ],
        greyOn: m['greyOn'] == true,
        greyStart: (m['greyStart'] as num?)?.toInt() ?? 22 * 60,
        greyEnd: (m['greyEnd'] as num?)?.toInt() ?? 8 * 60,
        greyPermission: m['greyPermission'] == true,
        greyActive: m['greyActive'] == true,
        scrollOn: m['scrollOn'] != false,
        scrollToday: (m['scrollToday'] as num?)?.toInt() ?? 0,
        weekendBypass: m['weekendBypass'] == true,
      );
}

/// Where the phone's focus session stands. `paused` is a block frozen by the user (phone only);
/// `rest` is the break after a block.
enum SessionPhase { idle, focus, paused, rest }

/// The phone's focus session (kept on the phone, so it runs with the laptop offline).
class FocusSession {
  const FocusSession({
    this.phase = SessionPhase.idle,
    this.startedAt,
    this.endsAt,
    this.minutes = 0,
    this.strict = false,
    this.breakUntil,
    this.extended = false,
    this.needsNote = false,
    this.nextStep,
    this.suggestion,
    this.dndAccess = false,
    this.dndOn = false,
    this.urges = 0,
    this.urgesHeld = 0,
    this.pausedAt,
    this.strictDefault = false,
    this.mode = 'CUSTOM',
    this.goal = '',
    this.lastMode,
    this.modeGoals = const {},
    this.weekByMode = const {},
  });

  /// This session's mode id and one-line goal (empty when none).
  final String mode, goal;

  /// The mode used last, the goal remembered per mode, and focused minutes per mode this week.
  final String? lastMode;
  final Map<String, String> modeGoals;
  final Map<String, int> weekByMode;

  final SessionPhase phase;
  final DateTime? startedAt, endsAt, breakUntil;

  /// When the block was paused; while paused, [left] stays what it was then.
  final DateTime? pausedAt;

  /// The "strict" toggle next to the start buttons, remembered on the phone.
  final bool strictDefault;
  final int minutes;

  /// No "open anyway" on the pause screen for this session.
  final bool strict;

  /// "+5 min" was used on this break.
  final bool extended;

  /// The end-of-session "next step" question is still open.
  final bool needsNote;

  /// The last "next step" line, kept on the phone only.
  final String? nextStep;

  /// A phone-free idea for the break.
  final String? suggestion;

  /// Notification-policy access granted, and whether the session's DND is on now.
  final bool dndAccess, dndOn;

  /// Pause screens shown during this session's focus block, and how many were closed ("held").
  final int urges, urgesHeld;

  /// Time left in the block or the break (zero when idle or past the edge).
  Duration left(DateTime now) {
    if (phase == SessionPhase.paused) {
      final end = endsAt, at = pausedAt;
      if (end == null || at == null || !end.isAfter(at)) return Duration.zero;
      return end.difference(at);
    }
    final end = switch (phase) { SessionPhase.focus => endsAt, SessionPhase.rest => breakUntil, _ => null };
    if (end == null || !end.isAfter(now)) return Duration.zero;
    return end.difference(now);
  }

  /// How much of the block (or break) is behind you, 0..1; for the thin progress bar.
  double progress(DateTime now) {
    final total = switch (phase) {
      SessionPhase.focus || SessionPhase.paused => Duration(minutes: minutes),
      SessionPhase.rest => (breakUntil != null && endsAt != null) ? breakUntil!.difference(endsAt!) : Duration.zero,
      _ => Duration.zero,
    };
    if (total <= Duration.zero) return 0;
    return (1 - left(now).inMilliseconds / total.inMilliseconds).clamp(0.0, 1.0);
  }

  FocusSession copyWith({SessionPhase? phase, DateTime? endsAt, DateTime? breakUntil, DateTime? pausedAt, bool clearPausedAt = false, bool? needsNote}) =>
      FocusSession(
        phase: phase ?? this.phase,
        startedAt: startedAt,
        endsAt: endsAt ?? this.endsAt,
        minutes: minutes,
        strict: strict,
        breakUntil: breakUntil ?? this.breakUntil,
        extended: extended,
        needsNote: needsNote ?? this.needsNote,
        nextStep: nextStep,
        suggestion: suggestion,
        dndAccess: dndAccess,
        dndOn: dndOn,
        urges: urges,
        urgesHeld: urgesHeld,
        pausedAt: clearPausedAt ? null : (pausedAt ?? this.pausedAt),
        strictDefault: strictDefault,
        mode: mode,
        goal: goal,
        lastMode: lastMode,
        modeGoals: modeGoals,
        weekByMode: weekByMode,
      );

  factory FocusSession.fromMap(Map<Object?, Object?> m) {
    DateTime? at(String k) => (m[k] is num && (m[k] as num) > 0) ? _ms(m[k]) : null;
    return FocusSession(
      phase: switch (m['phase']) {
        'focus' => SessionPhase.focus,
        'paused' => SessionPhase.paused,
        'break' => SessionPhase.rest,
        _ => SessionPhase.idle,
      },
      pausedAt: at('pausedAt'),
      strictDefault: m['strictDefault'] == true,
      startedAt: at('startMs'),
      endsAt: at('endMs'),
      minutes: (m['minutes'] as num?)?.toInt() ?? 0,
      strict: m['strict'] == true,
      breakUntil: at('breakUntil'),
      extended: m['extended'] == true,
      needsNote: m['needsNote'] == true,
      nextStep: m['nextStep'] as String?,
      suggestion: m['suggestion'] as String?,
      dndAccess: m['dndAccess'] == true,
      dndOn: m['dndOn'] == true,
      urges: (m['urges'] as num?)?.toInt() ?? 0,
      urgesHeld: (m['urgesHeld'] as num?)?.toInt() ?? 0,
      mode: (m['mode'] as String?) ?? 'CUSTOM',
      goal: (m['goal'] as String?) ?? '',
      lastMode: m['lastMode'] as String?,
      modeGoals: {
        for (final e in ((m['modeGoals'] as Map?) ?? const {}).entries)
          if (e.value is String && (e.value as String).isNotEmpty) '${e.key}': e.value as String,
      },
      weekByMode: {
        for (final e in ((m['weekByMode'] as Map?) ?? const {}).entries)
          if (e.value is num) '${e.key}': (e.value as num).toInt(),
      },
    );
  }
}

/// The three optional "why now?" answers on the pause screen.
const urgeTags = ['stress', 'bored', 'habit', 'no idea'];

/// The most recent urge: a pause screen shown for a distracting app.
class LastUrge {
  const LastUrge({required this.id, required this.at, required this.label, required this.outcome, this.tag});
  final int id;
  final DateTime at;
  final String label;

  /// `closed`, `opened` or `left`.
  final String outcome;
  final String? tag;

  LastUrge withTag(String? t) => LastUrge(id: id, at: at, label: label, outcome: outcome, tag: t);
}

/// Urge counts for the Focus page (kept on the phone only).
class UrgeSummary {
  const UrgeSummary({
    this.today = 0,
    this.todayHeld = 0,
    this.session = 0,
    this.sessionHeld = 0,
    this.inSession = false,
    this.week = 0,
    this.weekHeld = 0,
    this.prevWeek = 0,
    this.byHour = const [],
    this.tags = const {},
    this.streak = 0,
    this.insight = '',
    this.last,
  });

  final int today, todayHeld, session, sessionHeld, week, weekHeld, prevWeek, streak;
  final bool inSession;

  /// 24 counts for the last 7 days, hour of day 0..23 (empty when unknown).
  final List<int> byHour;

  /// stress / bored / habit / untagged, over the last 7 days.
  final Map<String, int> tags;
  final String insight;
  final LastUrge? last;

  /// Share of the last 7 days' urges that were closed, 0..1; null with none.
  double? get heldRate => week == 0 ? null : weekHeld / week;

  UrgeSummary withLast(LastUrge? l) => UrgeSummary(
        today: today, todayHeld: todayHeld, session: session, sessionHeld: sessionHeld, inSession: inSession,
        week: week, weekHeld: weekHeld, prevWeek: prevWeek, byHour: byHour, tags: tags, streak: streak,
        insight: insight, last: l,
      );

  factory UrgeSummary.fromMap(Map<Object?, Object?> m) {
    int n(String k) => (m[k] as num?)?.toInt() ?? 0;
    final l = m['last'];
    final tags = m['tags'];
    return UrgeSummary(
      today: n('today'),
      todayHeld: n('todayHeld'),
      session: n('session'),
      sessionHeld: n('sessionHeld'),
      inSession: m['inSession'] == true,
      week: n('week'),
      weekHeld: n('weekHeld'),
      prevWeek: n('prevWeek'),
      byHour: [for (final v in (m['byHour'] as List?) ?? const []) (v as num).toInt()],
      tags: {if (tags is Map) for (final e in tags.entries) '${e.key}': (e.value as num).toInt()},
      streak: n('streak'),
      insight: (m['insight'] as String?) ?? '',
      last: l is Map && _ms(l['timeMs']) != null
          ? LastUrge(
              id: (l['id'] as num).toInt(),
              at: _ms(l['timeMs'])!,
              label: (l['label'] as String?) ?? '',
              outcome: (l['outcome'] as String?) ?? 'left',
              tag: l['tag'] as String?,
            )
          : null,
    );
  }
}

/// Thrown by [Engine.pair] for a code that is not a valid `tt1:` pairing URI.
class BadPairingCode implements Exception {
  BadPairingCode(this.message);
  final String message;
  @override
  String toString() => message;
}

abstract class Engine {
  Future<Checks> checks();
  Future<void> openSetting(String which);
  Future<void> pair(String uri);
  Future<void> unpair();
  Future<EngineStatus> status();
  Future<EngineStatus> syncNow();
  Future<EngineStatus> refresh();

  /// Null when the laptop has not published one yet; throws [UnsupportedSnapshot] for a newer schema.
  Future<Snapshot?> snapshot();
  Future<List<AppUsage>> phoneSince(DateTime from);

  /// The phone's own apps, opens and unlocks since [from], for a day the laptop has not seen.
  Future<PhoneDay> phoneDay(DateTime from);

  /// Sends a command to the laptop and waits (≤ 10 s) for the snapshot it republishes.
  Future<CommandResult> command(String name, [Map<String, Object?> args = const {}]);

  /// Text shared to the app from another one (Share → timetrack), once; null if none.
  Future<String?> sharedText();

  /// Pause screen and grey hours settings; each setter returns the new state.
  Future<FocusState> focus();
  Future<FocusState> setPause(bool on);
  Future<FocusState> setWeekendBypass(bool on);
  Future<FocusState> setGrey({required bool on, required int start, required int end});

  /// The scroll counter pill over distracting apps.
  Future<FocusState> setScroll(bool on);

  /// Chill mode (no pause screen, no nudges): the end time while it lasts, else null. Telling the
  /// laptop is a separate [command] (`chill_start` / `chill_stop`).
  Future<DateTime?> chill();
  Future<DateTime?> chillStart(int minutes);
  Future<DateTime?> chillStop();

  /// The phone's focus session; each change returns the new state. These are local and quick:
  /// telling the laptop is a separate [command] (`focus_start` / `focus_stop`).
  Future<FocusSession> session();
  Future<FocusSession> sessionStart(int minutes, {bool strict = false, String mode = 'CUSTOM', String goal = ''});
  Future<FocusSession> sessionStop();

  /// Freezes the running block / resumes it (phone only; the laptop's session is left alone).
  Future<FocusSession> sessionPause();
  Future<FocusSession> sessionResume();

  /// Takes back a stop from the last few seconds; [left] is the time the block had.
  Future<FocusSession> sessionUndo(Duration left);
  Future<FocusSession> sessionExtend();
  Future<FocusSession> sessionStrict(bool on);

  /// The answer to "next step?"; null or blank skips it. Either way the question is done.
  Future<FocusSession> sessionNote(String? text);

  /// How often the urge to open a distracting app hit (pause screens shown), kept on the phone.
  Future<UrgeSummary> urges();

  /// Tags urge [id] with `stress` / `bored` / `habit`, or clears it with null; false if it is gone.
  Future<bool> tagUrge(int id, String? tag);

  /// One-tap stress log: [level] is calm / ok / stressed. Returns the entry id. Phone only.
  /// [mode], [minutes] and [startedAt] describe the finished block the tap is about.
  Future<int> logStress(String level, {String? mode, int? minutes, DateTime? startedAt});

  /// The optional cause for entry [id] (null clears it); false if the entry is gone.
  Future<bool> stressCause(int id, String? cause);

  /// Every stress entry with its context, oldest first (for a later weekly view).
  Future<List<StressEntry>> stressLog();

  /// Every urge record with its context, oldest first.
  Future<List<UrgeRecord>> urgeLog();

  /// DESK: keep the screen on while it is open.
  Future<void> keepScreenOn(bool on);
}

class ChannelEngine implements Engine {
  static const _ch = MethodChannel('timetrack/engine');

  Future<Map<Object?, Object?>> _map(String method, [Object? args]) async =>
      (await _ch.invokeMethod<Map<Object?, Object?>>(method, args)) ?? const {};

  @override
  Future<Checks> checks() async => Checks.fromMap(await _map('checks'));

  @override
  Future<void> openSetting(String which) => _ch.invokeMethod('openSetting', {'which': which});

  @override
  Future<void> pair(String uri) async {
    try {
      await _ch.invokeMethod('pair', {'uri': uri.trim()});
    } on PlatformException catch (e) {
      if (e.code == 'bad_uri') throw BadPairingCode(e.message ?? 'Not a timetrack pairing code');
      rethrow;
    }
  }

  @override
  Future<void> unpair() => _ch.invokeMethod('unpair');

  @override
  Future<EngineStatus> status() async => EngineStatus.fromMap(await _map('status'));

  @override
  Future<EngineStatus> syncNow() async => EngineStatus.fromMap(await _map('syncNow'));

  @override
  Future<EngineStatus> refresh() async => EngineStatus.fromMap(await _map('refresh'));

  @override
  Future<Snapshot?> snapshot() async {
    final json = await _ch.invokeMethod<String>('snapshot');
    if (json == null) return null;
    return Snapshot.fromJson(jsonDecode(json) as Map<String, dynamic>);
  }

  @override
  Future<CommandResult> command(String name, [Map<String, Object?> args = const {}]) async {
    final m = await _map('command', {'name': name, 'args': args});
    return CommandResult((m['listeners'] as num?)?.toInt() ?? 0, m['error'] as String?);
  }

  @override
  Future<String?> sharedText() => _ch.invokeMethod<String>('sharedText');

  @override
  Future<PhoneDay> phoneDay(DateTime from) async =>
      PhoneDay.fromMap(await _map('phoneDay', {'fromMs': from.millisecondsSinceEpoch}));

  @override
  Future<FocusState> focus() async => FocusState.fromMap(await _map('focus'));

  @override
  Future<FocusState> setPause(bool on) async => FocusState.fromMap(await _map('setPause', {'on': on}));
  @override
  Future<FocusState> setWeekendBypass(bool on) async => FocusState.fromMap(await _map('setWeekendBypass', {'on': on}));

  @override
  Future<FocusState> setScroll(bool on) async => FocusState.fromMap(await _map('setScroll', {'on': on}));

  @override
  Future<FocusState> setGrey({required bool on, required int start, required int end}) async =>
      FocusState.fromMap(await _map('setGrey', {'on': on, 'start': start, 'end': end}));

  Future<DateTime?> _chill(String method, [Object? args]) async {
    final ms = (await _map(method, args))['untilMs'] as num?;
    return ms == null ? null : DateTime.fromMillisecondsSinceEpoch(ms.toInt());
  }

  @override
  Future<DateTime?> chill() => _chill('chill');

  @override
  Future<DateTime?> chillStart(int minutes) => _chill('chillStart', {'minutes': minutes});

  @override
  Future<DateTime?> chillStop() => _chill('chillStop');

  Future<FocusSession> _session(String method, [Object? args]) async =>
      FocusSession.fromMap(await _map(method, args));

  @override
  Future<FocusSession> session() => _session('session');

  @override
  Future<FocusSession> sessionStart(int minutes, {bool strict = false, String mode = 'CUSTOM', String goal = ''}) =>
      _session('sessionStart', {'minutes': minutes, 'strict': strict, 'mode': mode, 'goal': goal});

  @override
  Future<FocusSession> sessionStop() => _session('sessionStop');

  @override
  Future<FocusSession> sessionPause() => _session('sessionPause');

  @override
  Future<FocusSession> sessionResume() => _session('sessionResume');

  @override
  Future<FocusSession> sessionUndo(Duration left) => _session('sessionUndo', {'leftMs': left.inMilliseconds});

  @override
  Future<FocusSession> sessionExtend() => _session('sessionExtend');

  @override
  Future<FocusSession> sessionStrict(bool on) => _session('sessionStrict', {'on': on});

  @override
  Future<FocusSession> sessionNote(String? text) => _session('sessionNote', {'text': text});

  @override
  Future<UrgeSummary> urges() async => UrgeSummary.fromMap(await _map('urges'));

  @override
  Future<bool> tagUrge(int id, String? tag) async =>
      await _ch.invokeMethod<bool>('tagUrge', {'id': id, 'tag': tag}) ?? false;

  @override
  Future<int> logStress(String level, {String? mode, int? minutes, DateTime? startedAt}) async =>
      (await _ch.invokeMethod<num>('logStress', {
        'level': level,
        'mode': ?mode,
        'minutes': ?minutes,
        'startMs': ?startedAt?.millisecondsSinceEpoch,
      }))?.toInt() ??
      0;

  @override
  Future<bool> stressCause(int id, String? cause) async =>
      await _ch.invokeMethod<bool>('stressCause', {'id': id, 'cause': cause}) ?? false;

  @override
  Future<List<StressEntry>> stressLog() async => [
        for (final m in await _ch.invokeListMethod<Map<Object?, Object?>>('stressLog') ?? const <Map<Object?, Object?>>[])
          StressEntry.fromMap(m),
      ];

  @override
  Future<List<UrgeRecord>> urgeLog() async => [
        for (final m in await _ch.invokeListMethod<Map<Object?, Object?>>('urgeLog') ?? const <Map<Object?, Object?>>[])
          UrgeRecord.fromMap(m),
      ];

  @override
  Future<void> keepScreenOn(bool on) => _ch.invokeMethod('keepScreenOn', {'on': on});

  @override
  Future<List<AppUsage>> phoneSince(DateTime from) async {
    final list = await _ch.invokeMethod<List<Object?>>('phoneSince', {'fromMs': from.millisecondsSinceEpoch});
    return [
      for (final e in list ?? const [])
        if (e is Map) AppUsage(e['package'] as String, (e['seconds'] as num).toInt()),
    ];
  }
}

/// In-memory engine for widget tests.
class FakeEngine implements Engine {
  Checks checksValue = const Checks(usageAccess: true, notifications: true, batteryUnrestricted: true, paired: true);
  EngineStatus statusValue = const EngineStatus(paired: true, usageAccess: true, relayOk: true);
  Snapshot? snapshotValue;
  Object? snapshotError;
  Object? statusError;
  Object? checksError;
  List<AppUsage> phoneSinceValue = const [];
  DateTime? phoneSinceFrom;
  PhoneDay phoneDayValue = PhoneDay.empty;
  DateTime? phoneDayFrom;
  final List<String> calls = [];
  final List<String> paired = [];
  final List<String> openedSettings = [];
  final List<(String, Map<String, Object?>)> commands = [];
  CommandResult commandValue = const CommandResult(1, null);
  String? sharedTextValue;
  FocusState focusValue = const FocusState();
  FocusSession sessionValue = const FocusSession();

  /// "MODE|goal" for each sessionStart.
  final List<String> modeCalls = [];
  DateTime Function() clock = DateTime.now;
  final List<bool> screenOn = [];

  @override
  Future<FocusSession> session() async {
    calls.add('session');
    return sessionValue;
  }

  /// Chill mode's end time; a block ends it.
  DateTime? chillUntil;

  @override
  Future<DateTime?> chill() async => chillUntil;

  @override
  Future<DateTime?> chillStart(int minutes) async => chillUntil = clock().add(Duration(minutes: minutes));

  @override
  Future<DateTime?> chillStop() async => chillUntil = null;

  @override
  Future<FocusSession> sessionStart(int minutes, {bool strict = false, String mode = 'CUSTOM', String goal = ''}) async {
    calls.add('sessionStart:$minutes:$strict');
    chillUntil = null;
    modeCalls.add('$mode|$goal');
    final now = clock();
    final end = now.add(Duration(minutes: minutes));
    return sessionValue = FocusSession(
      phase: SessionPhase.focus,
      startedAt: now,
      endsAt: end,
      minutes: minutes,
      strict: strict,
      mode: mode,
      goal: goal.trim(),
      lastMode: mode,
      modeGoals: {...sessionValue.modeGoals, if (goal.trim().isNotEmpty) mode: goal.trim()},
      weekByMode: sessionValue.weekByMode,
      breakUntil: end.add(Duration(minutes: minutes <= 25 ? 5 : minutes <= 50 ? 8 : 10)),
      nextStep: sessionValue.nextStep,
      strictDefault: sessionValue.strictDefault,
      dndAccess: sessionValue.dndAccess,
      dndOn: sessionValue.dndAccess,
    );
  }

  /// The session before the last stop, for [sessionUndo].
  FocusSession? stoppedSession;

  @override
  Future<FocusSession> sessionPause() async {
    calls.add('sessionPause');
    final s = sessionValue;
    if (s.phase != SessionPhase.focus) return s;
    return sessionValue = s.copyWith(phase: SessionPhase.paused, pausedAt: clock());
  }

  @override
  Future<FocusSession> sessionResume() async {
    calls.add('sessionResume');
    final s = sessionValue;
    if (s.phase != SessionPhase.paused) return s;
    final gap = clock().difference(s.pausedAt!);
    return sessionValue = s.copyWith(
      phase: SessionPhase.focus,
      endsAt: s.endsAt!.add(gap),
      breakUntil: s.breakUntil?.add(gap),
      clearPausedAt: true,
    );
  }

  @override
  Future<FocusSession> sessionUndo(Duration left) async {
    calls.add('sessionUndo:${left.inSeconds}');
    final b = stoppedSession;
    if (b == null) return sessionValue;
    stoppedSession = null;
    return sessionValue = b.copyWith(phase: SessionPhase.focus, endsAt: clock().add(left), clearPausedAt: true, needsNote: false);
  }

  @override
  Future<FocusSession> sessionStop() async {
    calls.add('sessionStop');
    final s = sessionValue;
    if (s.phase == SessionPhase.focus || s.phase == SessionPhase.paused) stoppedSession = s;
    return sessionValue = FocusSession(
      needsNote: s.phase == SessionPhase.focus || s.phase == SessionPhase.paused || s.needsNote,
      nextStep: s.nextStep,
      dndAccess: s.dndAccess,
    );
  }

  @override
  Future<FocusSession> sessionExtend() async {
    calls.add('sessionExtend');
    final s = sessionValue;
    if (s.phase != SessionPhase.rest || s.extended) return s;
    return sessionValue = FocusSession(
      phase: s.phase,
      startedAt: s.startedAt,
      endsAt: s.endsAt,
      minutes: s.minutes,
      breakUntil: s.breakUntil?.add(const Duration(minutes: 5)),
      extended: true,
      needsNote: s.needsNote,
      nextStep: s.nextStep,
      suggestion: s.suggestion,
      dndAccess: s.dndAccess,
    );
  }

  @override
  Future<FocusSession> sessionStrict(bool on) async {
    calls.add('sessionStrict:$on');
    final s = sessionValue;
    return sessionValue = FocusSession(
      phase: s.phase,
      startedAt: s.startedAt,
      endsAt: s.endsAt,
      minutes: s.minutes,
      strict: s.phase == SessionPhase.focus ? on : s.strict,
      breakUntil: s.breakUntil,
      nextStep: s.nextStep,
      dndAccess: s.dndAccess,
      dndOn: s.dndOn,
      strictDefault: s.phase == SessionPhase.focus ? s.strictDefault : on,
    );
  }

  @override
  Future<FocusSession> sessionNote(String? text) async {
    calls.add('sessionNote:$text');
    final s = sessionValue;
    final t = text?.trim();
    return sessionValue = FocusSession(
      phase: s.phase,
      startedAt: s.startedAt,
      endsAt: s.endsAt,
      minutes: s.minutes,
      breakUntil: s.breakUntil,
      extended: s.extended,
      nextStep: t == null || t.isEmpty ? null : t,
      suggestion: s.suggestion,
      dndAccess: s.dndAccess,
    );
  }

  @override
  Future<void> keepScreenOn(bool on) async => screenOn.add(on);

  final stressEntries = <StressEntry>[];
  final urgeRecords = <UrgeRecord>[];

  /// The phone-quiet minutes the next taps are logged with.
  int? quietMinValue;

  @override
  Future<int> logStress(String level, {String? mode, int? minutes, DateTime? startedAt}) async {
    calls.add('logStress:$level');
    final id = stressEntries.length + 1;
    stressEntries.add(StressEntry(
      id: id,
      at: clock(),
      level: level,
      context: LogContext(blockMode: mode, blockMin: minutes, blockStartedAt: startedAt, quietMin: quietMinValue),
    ));
    return id;
  }

  @override
  Future<bool> stressCause(int id, String? cause) async {
    calls.add('stressCause:$id:$cause');
    final i = stressEntries.indexWhere((e) => e.id == id);
    if (i < 0) return false;
    stressEntries[i] = stressEntries[i].withCause(cause);
    return true;
  }

  @override
  Future<List<StressEntry>> stressLog() async => List.of(stressEntries);

  @override
  Future<List<UrgeRecord>> urgeLog() async => List.of(urgeRecords);

  UrgeSummary urgesValue = const UrgeSummary();
  Object? urgesError;

  @override
  Future<UrgeSummary> urges() async {
    calls.add('urges');
    if (urgesError != null) throw urgesError!;
    return urgesValue;
  }

  @override
  Future<bool> tagUrge(int id, String? tag) async {
    calls.add('tagUrge:$id:$tag');
    final l = urgesValue.last;
    if (l == null || l.id != id) return false;
    urgesValue = urgesValue.withLast(l.withTag(tag));
    return true;
  }

  @override
  Future<FocusState> focus() async {
    calls.add('focus');
    return focusValue;
  }

  @override
  Future<FocusState> setPause(bool on) async {
    calls.add('setPause:$on');
    return focusValue = focusValue.copyWith(pauseOn: on);
  }

  @override
  Future<FocusState> setWeekendBypass(bool on) async {
    calls.add('setWeekendBypass:$on');
    return focusValue = focusValue.copyWith(weekendBypass: on);
  }

  @override
  Future<FocusState> setScroll(bool on) async {
    calls.add('setScroll:$on');
    return focusValue = focusValue.copyWith(scrollOn: on);
  }

  @override
  Future<FocusState> setGrey({required bool on, required int start, required int end}) async {
    calls.add('setGrey:$on:$start-$end');
    return focusValue = focusValue.copyWith(greyOn: on, greyStart: start, greyEnd: end);
  }

  @override
  Future<CommandResult> command(String name, [Map<String, Object?> args = const {}]) async {
    commands.add((name, args));
    return commandValue;
  }

  @override
  Future<String?> sharedText() async {
    final t = sharedTextValue;
    sharedTextValue = null;
    return t;
  }

  @override
  Future<Checks> checks() async {
    calls.add('checks');
    if (checksError != null) throw checksError!;
    return checksValue;
  }

  @override
  Future<void> openSetting(String which) async => openedSettings.add(which);

  @override
  Future<void> pair(String uri) async {
    calls.add('pair');
    if (!uri.trim().startsWith('tt1:')) throw BadPairingCode('Not a timetrack pairing code');
    paired.add(uri.trim());
  }

  @override
  Future<void> unpair() async => calls.add('unpair');

  @override
  Future<EngineStatus> status() async {
    calls.add('status');
    if (statusError != null) throw statusError!;
    return statusValue;
  }

  @override
  Future<EngineStatus> syncNow() async {
    calls.add('syncNow');
    if (statusError != null) throw statusError!;
    return statusValue;
  }

  @override
  Future<EngineStatus> refresh() async {
    calls.add('refresh');
    return statusValue;
  }

  @override
  Future<Snapshot?> snapshot() async {
    calls.add('snapshot');
    if (snapshotError != null) throw snapshotError!;
    return snapshotValue;
  }

  @override
  Future<List<AppUsage>> phoneSince(DateTime from) async {
    calls.add('phoneSince');
    phoneSinceFrom = from;
    return phoneSinceValue;
  }

  @override
  Future<PhoneDay> phoneDay(DateTime from) async {
    calls.add('phoneDay');
    phoneDayFrom = from;
    return phoneDayValue;
  }
}
