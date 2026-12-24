import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/day.dart';
import 'package:timetrack/engine.dart';
import 'package:timetrack/main.dart';
import 'package:timetrack/screens/laptop.dart';
import 'package:timetrack/screens/setup.dart';
import 'package:timetrack/screens/status.dart';
import 'package:timetrack/screens/today.dart';
import 'package:timetrack/snapshot.dart';
import 'package:timetrack/format.dart';
import 'package:timetrack/ui/theme.dart';

Snapshot demoSnapshot({int totalS = 11400, DateTime? coveredUntil, String? firstLabel, bool emptyTop = false,
    bool extras = true, List<Map<String, Object>>? installs, Map<String, Object?>? laptop, DateTime? generatedAt,
    String? date, void Function(Map<String, dynamic> json)? edit}) {
  final j = jsonDecode(File('test/fixtures/snapshot_demo.json').readAsStringSync()) as Map<String, dynamic>;
  final today = j['today'] as Map<String, dynamic>;
  // from today unless asked otherwise, so Today shows it rather than the phone-only day
  today['date'] = date ?? isoDate(logicalDate(DateTime.now(), j['day_start_hour'] as int));
  // the fixture's 14 days end on its own date: move them to end on today's
  final end = DateTime.parse(today['date'] as String);
  final daily = j['daily'] as List;
  for (var i = 0; i < daily.length; i++) {
    (daily[i] as Map)['date'] = isoDate(DateTime(end.year, end.month, end.day - (daily.length - 1 - i)));
  }
  if (!extras) {
    today..remove('unlocks')..remove('productive_s')..remove('distracting_s');
    for (final r in today['top'] as List) {
      (r as Map<String, dynamic>)..remove('opens')..remove('longest_s');
    }
  }
  if (installs != null) j['installs'] = installs;
  if (laptop != null) j['laptop'] = laptop;
  if (generatedAt != null) j['generated_at'] = generatedAt.millisecondsSinceEpoch;
  today['total_s'] = totalS;
  if (firstLabel != null) ((today['top'] as List).first as Map<String, dynamic>)['label'] = firstLabel;
  if (emptyTop) today['top'] = [];
  if (coveredUntil != null) j['phone_covered_until'] = coveredUntil.millisecondsSinceEpoch;
  edit?.call(j);
  return Snapshot.fromJson(j);
}

Widget wrap(Widget child) => MaterialApp(theme: monoTheme(), home: Scaffold(body: child));

/// Android "Remove animations": screens show final text and start no timers, so they settle.
void reduceMotion(WidgetTester t) {
  t.platformDispatcher.accessibilityFeaturesTestValue = const FakeAccessibilityFeatures(disableAnimations: true);
  addTearDown(t.platformDispatcher.clearAccessibilityFeaturesTestValue);
}

/// A widget test that runs with reduced motion.
void tw(String name, Future<void> Function(WidgetTester) body) => testWidgets(name, (t) async {
      reduceMotion(t);
      await body(t);
    });

Finder iconIn(String key, IconData icon) =>
    find.descendant(of: find.byKey(Key(key)), matching: find.byIcon(icon));

void main() {
  tw('setup_shows_missing_usage_access', (tester) async {
    final e = FakeEngine()
      ..checksValue = const Checks(usageAccess: false, notifications: true, batteryUnrestricted: true, paired: true);
    var done = 0;
    await tester.pumpWidget(wrap(SetupScreen(engine: e, onAllOk: () => done++)));
    await tester.pumpAndSettle();
    expect(find.text('Usage access'), findsOneWidget);
    expect(find.descendant(of: find.byKey(const Key('setup-usage')), matching: find.text('○')), findsOneWidget);
    expect(find.descendant(of: find.byKey(const Key('setup-notifications')), matching: find.text('●')), findsOneWidget);
    expect(find.textContaining('Samsung puts apps to sleep'), findsOneWidget);
    await tester.tap(find.descendant(of: find.byKey(const Key('setup-usage')), matching: find.byType(FilledButton)));
    expect(e.openedSettings, ['usage']);
    expect(done, 0);
  });

  tw('setup_shows_engine_errors_instead_of_spinning', (tester) async {
    final e = FakeEngine()..checksError = Exception('engine down');
    await tester.pumpWidget(wrap(SetupScreen(engine: e, onAllOk: () {})));
    await tester.pumpAndSettle();
    expect(find.byType(CircularProgressIndicator), findsNothing);
    expect(find.textContaining('engine down'), findsOneWidget);
  });

  tw('setup_calls_onAllOk_when_everything_passes', (tester) async {
    var done = 0;
    await tester.pumpWidget(wrap(SetupScreen(engine: FakeEngine(), onAllOk: () => done++)));
    await tester.pumpAndSettle();
    expect(done, 1);
  });

  tw('setup_pastes_a_pairing_code', (tester) async {
    final e = FakeEngine()
      ..checksValue = const Checks(usageAccess: true, notifications: true, batteryUnrestricted: true, paired: false);
    await tester.pumpWidget(wrap(SetupScreen(engine: e, onAllOk: () {})));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'nonsense');
    await tester.tap(find.text('Pair'));
    await tester.pumpAndSettle();
    expect(find.text('Not a timetrack pairing code'), findsOneWidget);
    await tester.enterText(find.byType(TextField), ' tt1:abc ');
    await tester.tap(find.text('Pair'));
    await tester.pumpAndSettle();
    expect(e.paired, ['tt1:abc']);
  });

  tw('today_without_snapshot_is_the_phone_alone', (tester) async {
    final now = DateTime(2026, 12, 14, 15, 30);
    final e = FakeEngine()..phoneDayValue = const PhoneDay([AppUsage('com.whatsapp', 1800, 4)], 6, 9);
    await tester.pumpWidget(wrap(TodayScreen(engine: e, clock: () => now)));
    await tester.pumpAndSettle();
    expect(e.phoneDayFrom, DateTime(2026, 12, 14));               // no snapshot: local midnight
    expect(e.calls, isNot(contains('phoneSince')));
    expect(find.text('30m'), findsWidgets);
    expect(find.text('laptop 0m · phone 30m'), findsOneWidget);
    expect(find.text('laptop: nothing today'), findsOneWidget);
    expect(find.text('unlocked 9× · opened 6×'), findsOneWidget);
    expect(find.textContaining('productive'), findsNothing);    // no scores without a snapshot
    expect(find.text('com.whatsapp'), findsOneWidget);
    expect(find.textContaining('Could not'), findsNothing);
    expect(find.textContaining('No laptop data'), findsNothing);
  });

  tw('today_with_yesterdays_snapshot_is_the_phone_alone_scored_by_phone_apps', (tester) async {
    final now = DateTime(2026, 12, 14, 15, 30);
    final e = FakeEngine()
      ..snapshotValue = demoSnapshot(date: '2026-12-13', generatedAt: DateTime(2026, 12, 13, 22))
      ..phoneDayValue = const PhoneDay(
          [AppUsage('com.instagram.android', 3720, 5), AppUsage('com.anthropic.claude', 600, 2), AppUsage('com.new.app', 300, 1)], 8, 12);
    await tester.pumpWidget(wrap(TodayScreen(engine: e, clock: () => now)));
    await tester.pumpAndSettle();
    expect(e.phoneDayFrom, DateTime(2026, 12, 14, 4));            // the snapshot's day_start_hour
    expect(find.text('1h 17m'), findsOneWidget);                  // 4620 s, the laptop's 3h 10m is gone
    expect(find.text('3h 10m'), findsNothing);
    expect(find.text('productive 10m · distracting 1h 2m'), findsOneWidget);
    expect(find.text('laptop: nothing today · last synced 17 h ago'), findsOneWidget);
    expect(find.text('Instagram'), findsOneWidget);               // named by the snapshot
    await tester.tap(find.text('Instagram'));
    await tester.pumpAndSettle();
    expect(find.textContaining('opened 5×'), findsOneWidget);
  });

  tw('today_before_the_day_starts_still_uses_yesterdays_snapshot', (tester) async {
    final now = DateTime(2026, 12, 14, 2, 30);                    // 02:30, day starts at 04:00
    final e = FakeEngine()..snapshotValue = demoSnapshot(date: '2026-12-13', coveredUntil: DateTime(2026, 12, 14, 2));
    await tester.pumpWidget(wrap(TodayScreen(engine: e, clock: () => now)));
    await tester.pumpAndSettle();
    expect(e.calls, isNot(contains('phoneDay')));
    expect(find.text('3h 10m'), findsOneWidget);
    expect(e.phoneSinceFrom, DateTime(2026, 12, 14, 2));
  });

  tw('today_with_newer_schema_asks_for_update', (tester) async {
    final e = FakeEngine()..snapshotError = UnsupportedSnapshot(2);
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.text("Update the app to read the laptop's newer data."), findsOneWidget);
  });

  tw('today_shows_totals_and_phone_since_section_separately', (tester) async {
    final covered = DateTime(2026, 12, 12, 14, 5);
    final e = FakeEngine()
      ..snapshotValue = demoSnapshot(totalS: 11400, coveredUntil: covered, date: '2026-12-12')
      ..phoneSinceValue = const [AppUsage('com.reddit.frontpage', 600), AppUsage('com.unknown.app', 120)];
    await tester.pumpWidget(wrap(TodayScreen(engine: e, clock: () => DateTime(2026, 12, 12, 15))));
    await tester.pumpAndSettle();
    expect(find.text('3h 10m'), findsOneWidget);
    expect(find.text('3h 20m'), findsNothing);                 // phone-since is not added to the total
    expect(e.phoneSinceFrom, covered);
    await tester.scrollUntilVisible(find.text('Phone since 14:05'), 300);
    expect(find.text('Phone since 14:05'), findsOneWidget);
    // draw the jump first: a stale frame would make the next search scroll past the row
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(find.text('com.unknown.app'), 300);
    expect(find.text('Reddit'), findsWidgets);                 // named via snapshot.labels
    expect(find.text('com.unknown.app'), findsOneWidget);      // no label: package name
  });

  tw('pull_to_refresh_calls_refresh', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot();
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    final before = e.calls.where((c) => c == 'refresh').length;
    expect(before, 1);                                          // on open
    await tester.fling(find.byType(ListView), const Offset(0, 400), 1000);
    await tester.pumpAndSettle();
    expect(e.calls.where((c) => c == 'refresh').length, before + 1);
  });

  tw('status_old_snapshot_is_quiet_while_the_phone_syncs_and_red_when_it_does_not', (tester) async {
    final now = DateTime.now();
    final e = FakeEngine()
      ..statusValue = EngineStatus(
        paired: true, usageAccess: true, relayOk: true,
        lastCollected: now, lastUpload: now, lastSyncOk: now, lastAck: now,
        snapshotAt: now.subtract(const Duration(hours: 49)),
      );
    await tester.pumpWidget(wrap(StatusScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(iconIn('status-snapshot', Icons.bedtime_outlined), findsOneWidget);   // laptop off: not an error
    expect(iconIn('status-snapshot', Icons.error), findsNothing);
    expect(iconIn('status-relay', Icons.check_circle), findsOneWidget);
    e.statusValue = EngineStatus(paired: true, usageAccess: true, relayOk: false, lastError: 'relay busy (429)', snapshotAt: now);
    await tester.tap(find.text('Sync now'));
    await tester.pumpAndSettle();
    expect(e.calls, contains('syncNow'));
    expect(find.text('relay busy (429)'), findsOneWidget);
    expect(iconIn('status-snapshot', Icons.check_circle), findsOneWidget);
    expect(iconIn('status-relay', Icons.error), findsOneWidget);
    e.statusValue = EngineStatus(paired: true, usageAccess: true, relayOk: false, lastError: 'offline',
        snapshotAt: now.subtract(const Duration(hours: 49)));
    await tester.tap(find.text('Sync now'));
    await tester.pumpAndSettle();
    expect(iconIn('status-snapshot', Icons.error), findsOneWidget);              // the phone can't reach it either
  });

  tw('status_laptop_that_has_not_answered_is_calm', (tester) async {
    final now = DateTime.now();
    final e = FakeEngine()
      ..statusValue = EngineStatus(
        paired: true, usageAccess: true, relayOk: true, buffered: 240,
        lastCollected: now, lastUpload: now, lastSyncOk: now,
        lastAck: now.subtract(const Duration(days: 3)), snapshotAt: now.subtract(const Duration(days: 3)),
      );
    await tester.pumpWidget(wrap(StatusScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.text('phone synced'), findsOneWidget);
    expect(find.textContaining('problem'), findsNothing);
    expect(find.textContaining('laptop quiet'), findsOneWidget);
    expect(iconIn('status-ack', Icons.bedtime_outlined), findsOneWidget);
    expect(find.byIcon(Icons.error), findsNothing);
  });

  tw('today_shows_engine_errors_instead_of_spinning', (tester) async {
    final e = FakeEngine()..snapshotError = Exception('keystore broke');
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.byType(CircularProgressIndicator), findsNothing);
    expect(find.textContaining('keystore broke'), findsOneWidget);
    expect(find.text('laptop: nothing today'), findsOneWidget);  // the phone's own day still shows
    expect(e.calls, contains('phoneDay'));
  });

  tw('status_shows_engine_errors_and_keeps_sync_button_usable', (tester) async {
    final e = FakeEngine()..statusError = Exception('engine down');
    await tester.pumpWidget(wrap(StatusScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.byType(CircularProgressIndicator), findsNothing);
    expect(find.textContaining('engine down'), findsOneWidget);
    await tester.tap(find.text('Sync now'));
    await tester.pumpAndSettle();
    final button = tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Sync now'));
    expect(button.onPressed, isNotNull);
  });

  tw('app_starts_on_setup_until_checks_pass_then_today', (tester) async {
    final e = FakeEngine()
      ..checksValue = const Checks(usageAccess: true, notifications: true, batteryUnrestricted: true, paired: false);
    await tester.pumpWidget(TimetrackApp(engine: e));
    await tester.pumpAndSettle();
    expect(find.byType(SetupScreen), findsOneWidget);
    await tester.pumpWidget(TimetrackApp(engine: FakeEngine(), key: UniqueKey()));
    await tester.pumpAndSettle();
    expect(find.byType(TodayScreen), findsOneWidget);
    await tester.tap(find.text('STATUS'));
    await tester.pumpAndSettle();
    expect(find.byType(StatusScreen), findsOneWidget);
  });

  tw('today_app_row_expands_with_category_and_share', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot();
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.text('70% of today'), findsNothing);
    await tester.tap(find.text('Instagram').first);
    await tester.pumpAndSettle();
    expect(find.text('Social/Distraction'), findsOneWidget);
    expect(find.text('70% of today'), findsOneWidget);           // 7983 s of 11400 s
    await tester.tap(find.text('youtube.com').first);
    await tester.pumpAndSettle();
    expect(find.text('70% of today'), findsNothing);
    expect(find.text('54% of today'), findsOneWidget);           // 6212 s of 11400 s
  });

  tw('today_long_label_does_not_overflow', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot(firstLabel: 'Visual Studio Code - Insiders (laptop) ' * 3);
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  });

  tw('today_empty_top_list_shows_nothing_yet', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot(totalS: 0, emptyTop: true);
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.text('nothing yet'), findsWidgets);
    expect(tester.takeException(), isNull);
  });

  testWidgets('today_disposes_cleanly_mid_animation', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot();
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.byType(TodayScreen), findsOneWidget);
    await tester.pumpWidget(const SizedBox());                   // pending timers would fail the test
  });

  tw('status_big_line_counts_problems', (tester) async {
    final now = DateTime.now();
    final e = FakeEngine()
      ..statusValue = EngineStatus(
        paired: true, usageAccess: true, relayOk: true,
        lastCollected: now, lastUpload: now, lastSyncOk: now, lastAck: now,
        snapshotAt: now.subtract(const Duration(hours: 49)),
      );
    await tester.pumpWidget(wrap(StatusScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.text('phone synced'), findsOneWidget);           // an old snapshot alone is the laptop being off
    e.statusValue = EngineStatus(
      paired: true, usageAccess: false, relayOk: true,
      lastCollected: now, lastUpload: now, lastSyncOk: now, lastAck: now, snapshotAt: now,
    );
    await tester.tap(find.text('Sync now'));
    await tester.pumpAndSettle();
    expect(find.text('1 problem'), findsOneWidget);
    e.statusValue = EngineStatus(
      paired: true, usageAccess: true, relayOk: true,
      lastCollected: now, lastUpload: now, lastSyncOk: now, lastAck: now, snapshotAt: now,
    );
    await tester.tap(find.text('Sync now'));
    await tester.pumpAndSettle();
    expect(find.text('all good'), findsOneWidget);
  });

  tw('tabs_keep_today_state', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot();
    await tester.pumpWidget(TimetrackApp(engine: e));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Instagram').first);
    await tester.pumpAndSettle();
    expect(find.text('70% of today'), findsOneWidget);
    await tester.tap(find.byKey(const Key('tab-status')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('tab-today')));
    await tester.pumpAndSettle();
    expect(find.text('70% of today'), findsOneWidget);
  });

  tw('today_app_times_line_up_on_the_right', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot();
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    final a = tester.getTopRight(find.text('2h 13m')).dx;       // Instagram, 7983 s
    final b = tester.getTopRight(find.text('1h 44m')).dx;       // youtube.com, 6212 s
    expect(a, b);
  });

  tw('today_shows_productive_unlocks_and_no_notes', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot();
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.text('productive 3h 52m · distracting 3h 32m'), findsOneWidget);
    expect(find.text('unlocked 36×'), findsOneWidget);
    expect(find.text('NOTES'), findsNothing);
  });

  tw('today_marks_the_distracting_line', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot();         // distracting 3h 32m, line 1h
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('limit-mark')), findsOneWidget);
    expect(find.text('past your 1h line'), findsOneWidget);
  });

  tw('today_line_counts_phone_distracting_time_since_the_snapshot', (tester) async {
    final e = FakeEngine()
      ..snapshotValue = demoSnapshot(edit: (j) {
        (j['today'] as Map)['distracting_s'] = 3000;
        j['limits'] = {'distracting_s': 2 * 3600};
      })
      ..phoneSinceValue = const [AppUsage('com.instagram.android', 900), AppUsage('com.whatsapp', 600)];
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.text('2h line · 55m left'), findsOneWidget);       // 3000 + 900 s of 7200
  });

  tw('today_phone_since_never_reaches_back_before_the_day_start', (tester) async {
    final e = FakeEngine()
      ..snapshotValue = demoSnapshot(date: '2026-12-14', coveredUntil: DateTime(2026, 12, 13, 22), edit: (j) {
        (j['today'] as Map)['distracting_s'] = 600;
      })
      ..phoneSinceValue = const [AppUsage('com.instagram.android', 600)];
    await tester.pumpWidget(wrap(TodayScreen(engine: e, clock: () => DateTime(2026, 12, 14, 9))));
    await tester.pumpAndSettle();
    expect(e.phoneSinceFrom, DateTime(2026, 12, 14, 4));          // the day start, not yesterday 22:00
    expect(find.text('1h line · 40m left'), findsOneWidget);
  });

  tw('today_without_a_line_marks_nothing', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot(edit: (j) => j['limits'] = {'distracting_s': null});
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('limit-mark')), findsNothing);
    expect(find.byKey(const Key('limit-note')), findsNothing);
  });

  tw('today_phone_only_marks_the_line_from_phone_scores', (tester) async {
    final e = FakeEngine()
      ..snapshotValue = demoSnapshot(date: '2020-01-01')
      ..phoneDayValue = const PhoneDay([AppUsage('com.reddit.frontpage', 1200, 3)], 3, 4);
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('limit-mark')), findsOneWidget);
    expect(find.text('1h line · 40m left'), findsOneWidget);
  });

  tw('today_lists_earlier_days_by_date_and_opens_one', (tester) async {
    final d = logicalDate(DateTime.now(), 4);
    String back(int n) => isoDate(DateTime(d.year, d.month, d.day - n));
    Map<String, Object> day(int n, int total, int distracting) =>
        {'date': back(n), 'total_s': total, 'distracting_s': distracting, 'unlocks': 50 + n, 'opens': 40 + n};
    final e = FakeEngine()
      ..snapshotValue = demoSnapshot(edit: (j) => j['daily'] = [for (var n = 9; n >= 0; n--) day(n, 3600 * 2 + n * 60, 600)]);
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    final yesterday = find.byKey(Key('day-${back(1)}'));
    await tester.scrollUntilVisible(yesterday, 300);
    expect(find.text('EARLIER DAYS'), findsOneWidget);
    expect(find.byKey(Key('day-${back(0)}')), findsNothing); // today is the top of the page
    expect(find.descendant(of: yesterday, matching: find.text('yesterday')), findsOneWidget);
    expect(find.descendant(of: yesterday, matching: find.text(duration(3600 * 2 + 60))), findsOneWidget);
    expect(find.descendant(of: yesterday, matching: find.text(duration(600))), findsOneWidget);
    expect(find.text('51 unlocks · 41 app opens'), findsNothing);
    await tester.tap(yesterday);
    await tester.pumpAndSettle();
    expect(find.text('51 unlocks · 41 app opens'), findsOneWidget);
    // a week at first, the rest behind "older"
    expect(find.byKey(Key('day-${back(8)}')), findsNothing);
    await tester.scrollUntilVisible(find.byKey(const Key('days-more')), 300);
    await tester.tap(find.byKey(const Key('days-more')));
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(find.byKey(Key('day-${back(9)}')), 300);
    expect(find.byKey(Key('day-${back(9)}')), findsOneWidget);
  });

  tw('today_shows_this_week_against_last', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot();
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(find.byKey(const Key('week-total')), 300);
    expect(find.text('WEEK'), findsOneWidget);
    // fixture: this week today's 12717 s plus 9000 + 300·k s on six days; last week 12600 + 300·k s a day
    final dist = find.byKey(const Key('week-distracting'));
    expect(find.descendant(of: dist, matching: find.text('20h 17m')), findsOneWidget);     // 73017 s
    expect(find.descendant(of: dist, matching: find.text('vs 26h 15m')), findsOneWidget);  // 94500 s
    expect(find.descendant(of: dist, matching: find.text('↓ 23%')), findsOneWidget);
    expect(find.textContaining('no laptop data'), findsNothing);
  });

  tw('today_week_in_phone_only_mode_uses_the_phone_day_and_says_what_is_missing', (tester) async {
    final now = DateTime.now();
    final d = logicalDate(now, 4);
    final twoDaysAgo = isoDate(DateTime(d.year, d.month, d.day - 2));
    final e = FakeEngine()
      ..snapshotValue = demoSnapshot(date: twoDaysAgo)
      ..phoneDayValue = const PhoneDay([AppUsage('com.instagram.android', 600, 2)], 2, 3);
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(find.byKey(const Key('week-total')), 300);
    expect(find.text('WEEK'), findsOneWidget);
    expect(find.textContaining('no laptop data for 1 of the 14 days'), findsOneWidget);   // yesterday; today is the phone's
  });

  tw('today_without_daily_has_no_week', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot(edit: (j) => j.remove('daily'));
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.text('WEEK', skipOffstage: false), findsNothing);
  });

  tw('today_app_row_shows_opens', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot();
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Instagram').first);
    await tester.pumpAndSettle();
    expect(find.text('opened 14× · longest 54m'), findsOneWidget);
  });

  tw('today_lists_installs', (tester) async {
    final at = DateTime.now().subtract(const Duration(days: 3)).millisecondsSinceEpoch;
    final e = FakeEngine()
      ..snapshotValue = demoSnapshot(installs: [{'label': 'Instagram', 'kind': 'uninstall', 'at': at}]);
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(find.text('uninstalled'), 300);
    expect(find.text('INSTALLS'), findsOneWidget);
    expect(find.text('uninstalled'), findsOneWidget);
    expect(find.text('3 days ago'), findsOneWidget);
  });

  tw('today_old_snapshot_hides_extras', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot(extras: false);
    await tester.pumpWidget(wrap(TodayScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.textContaining('productive'), findsNothing);
    expect(find.textContaining('unlocked'), findsNothing);
    expect(find.text('INSTALLS'), findsNothing);
    await tester.tap(find.text('Instagram').first);
    await tester.pumpAndSettle();
    expect(find.textContaining('opened'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('switching_tabs_fades_today_out_with_motion_on', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot();
    await tester.pumpWidget(TimetrackApp(engine: e));
    await tester.pump(const Duration(seconds: 2));
    await tester.tap(find.byKey(const Key('tab-status')));
    await tester.pump();                                         // starts the fade
    await tester.pump(const Duration(seconds: 1));
    final fade = find.descendant(
        of: find.ancestor(of: find.byType(TodayScreen), matching: find.byType(AnimatedOpacity)),
        matching: find.byType(FadeTransition)).first;
    expect(tester.widget<FadeTransition>(fade).opacity.value, 0);  // Today no longer drawn under Status
    await tester.pumpWidget(const SizedBox());
  });

  Map<String, Object?> laptopJson({Map<String, Object?>? clipboard, String? screen = 'on'}) => {
        'battery': 64, 'charging': true,
        'awake_since': DateTime.now().subtract(const Duration(hours: 3, minutes: 12)).millisecondsSinceEpoch,
        'screen': screen, 'locked_at': null,
        'media': {'title': 'Around the World', 'artist': 'Daft Punk', 'playing': true},
        'clipboard': clipboard, 'last_cmd': null,
      };

  Future<FakeEngine> laptopTab(WidgetTester tester, {Snapshot? snap, String? initialText}) async {
    final e = FakeEngine()..snapshotValue = snap ?? demoSnapshot(laptop: laptopJson(), generatedAt: DateTime.now());
    await tester.pumpWidget(wrap(LaptopScreen(engine: e, initialText: initialText)));
    await tester.pumpAndSettle();
    return e;
  }

  tw('laptop_shows_status', (tester) async {
    await laptopTab(tester);
    expect(find.text('64% · charging'), findsOneWidget);
    expect(find.text('awake 3h 12m'), findsOneWidget);
    expect(find.text('Around the World — Daft Punk'), findsOneWidget);
    expect(find.text('online'), findsOneWidget);
  });

  tw('laptop_without_status_says_so', (tester) async {
    await laptopTab(tester, snap: demoSnapshot(generatedAt: DateTime.now()));
    expect(find.textContaining('no laptop status yet'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  tw('laptop_buttons_send_commands', (tester) async {
    final e = await laptopTab(tester);
    for (final key in ['screen-off', 'screen-on', 'media-previous', 'media-play_pause', 'media-next',
                       'volume-down', 'volume-mute', 'volume-up', 'clip-get']) {
      await tester.ensureVisible(find.byKey(Key(key)));
      await tester.tap(find.byKey(Key(key)));
      await tester.pumpAndSettle();
    }
    expect(e.commands.map((c) => '${c.$1}${c.$2['action'] == null ? '' : ':${c.$2['action']}'}').toList(), [
      'screen_off', 'screen_on', 'media:previous', 'media:play_pause', 'media:next',
      'volume:down', 'volume:mute', 'volume:up', 'clip_get',
    ]);
  });

  tw('lock_and_sleep_ask_first', (tester) async {
    final e = await laptopTab(tester);
    await tester.ensureVisible(find.byKey(const Key('lock')));
    await tester.tap(find.byKey(const Key('lock')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('cancel'));
    await tester.pumpAndSettle();
    expect(e.commands, isEmpty);
    await tester.tap(find.byKey(const Key('lock')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('confirm')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('sleep')));
    await tester.tap(find.byKey(const Key('sleep')));
    await tester.pumpAndSettle();
    expect(find.textContaining("can't wake it"), findsOneWidget);
    await tester.tap(find.byKey(const Key('confirm')));
    await tester.pumpAndSettle();
    expect(e.commands.map((c) => c.$1).toList(), ['lock', 'sleep']);
  });

  tw('laptop_offline_is_said_at_once', (tester) async {
    final e = await laptopTab(tester);
    e.commandValue = const CommandResult(0, null);
    await tester.tap(find.byKey(const Key('screen-off')));
    await tester.pumpAndSettle();
    expect(find.textContaining('laptop offline'), findsWidgets);
  });

  tw('send_text_and_shared_text_prefills', (tester) async {
    final e = await laptopTab(tester, initialText: 'https://example.com');
    expect(find.text('https://example.com'), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('send')));
    await tester.tap(find.byKey(const Key('send')));
    await tester.pumpAndSettle();
    expect(e.commands.single.$1, 'send');
    expect(e.commands.single.$2, {'text': 'https://example.com'});
  });

  tw('shared_text_can_be_saved_for_later', (tester) async {
    final e = await laptopTab(tester, initialText: ' https://example.com/read ');
    expect(find.text('open on laptop'), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('save-later')));
    await tester.tap(find.byKey(const Key('save-later')));
    await tester.pumpAndSettle();
    expect(e.commands.single.$1, 'later_add');
    expect(e.commands.single.$2, {'text': 'https://example.com/read'});
    expect(find.text('saved for later on the laptop'), findsOneWidget);
  });

  tw('later_lists_waiting_items_with_done', (tester) async {
    final now = DateTime.now();
    final e = await laptopTab(tester,
        snap: demoSnapshot(
            laptop: laptopJson(),
            generatedAt: now,
            edit: (j) => j['later'] = {
                  'waiting': 23,
                  'items': [
                    {'id': 9, 'text': 'https://example.com/a', 'added': now.subtract(const Duration(minutes: 5)).millisecondsSinceEpoch},
                    {'id': 7, 'text': 'call the bank', 'added': now.subtract(const Duration(hours: 3)).millisecondsSinceEpoch},
                  ],
                }));
    await tester.scrollUntilVisible(find.byKey(const Key('later-7')), 300, scrollable: find.byType(Scrollable).first);
    expect(find.text('LATER'), findsOneWidget);
    expect(find.text('23 waiting'), findsOneWidget);
    expect(find.text('https://example.com/a'), findsOneWidget);
    expect(find.text('5 min ago'), findsOneWidget);
    await tester.tap(find.byKey(const Key('later-done-7')));
    await tester.pumpAndSettle();
    expect(e.commands.single.$1, 'later_done');
    expect(e.commands.single.$2, {'id': 7});
  });

  tw('later_is_hidden_for_a_laptop_that_does_not_send_it', (tester) async {
    await laptopTab(tester);
    await tester.scrollUntilVisible(find.byKey(const Key('sleep')), 300, scrollable: find.byType(Scrollable).first);
    expect(find.text('LATER'), findsNothing);
    expect(find.byKey(const Key('later-empty')), findsNothing);
  });

  tw('clipboard_from_laptop_is_shown_with_copy', (tester) async {
    await laptopTab(tester,
        snap: demoSnapshot(
            laptop: laptopJson(clipboard: {'text': 'hello from laptop', 'at': DateTime.now().millisecondsSinceEpoch}),
            generatedAt: DateTime.now()));
    await tester.scrollUntilVisible(find.text('hello from laptop'), 300, scrollable: find.byType(Scrollable).first);
    expect(find.byKey(const Key('clip-copy')), findsOneWidget);
  });

  tw('home_has_a_laptop_tab', (tester) async {
    final e = FakeEngine()..snapshotValue = demoSnapshot(laptop: laptopJson(), generatedAt: DateTime.now());
    await tester.pumpWidget(TimetrackApp(engine: e));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('tab-laptop')));
    await tester.pumpAndSettle();
    expect(find.byType(LaptopScreen), findsOneWidget);
    expect(find.text('64% · charging'), findsOneWidget);
  });

  tw('shared_text_opens_the_laptop_tab', (tester) async {
    final e = FakeEngine()
      ..snapshotValue = demoSnapshot(laptop: laptopJson(), generatedAt: DateTime.now())
      ..sharedTextValue = 'https://shared.example';
    await tester.pumpWidget(TimetrackApp(engine: e));
    await tester.pumpAndSettle();
    expect(find.text('https://shared.example'), findsOneWidget);
  });
}
