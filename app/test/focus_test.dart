import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/engine.dart';
import 'package:timetrack/main.dart';
import 'package:timetrack/screens/focus.dart';
import 'package:timetrack/ui/theme.dart';

Widget wrap(Widget child) => MaterialApp(theme: monoTheme(), home: Scaffold(body: child));

void tw(String name, Future<void> Function(WidgetTester) body) => testWidgets(name, (t) async {
      t.platformDispatcher.accessibilityFeaturesTestValue = const FakeAccessibilityFeatures(disableAnimations: true);
      addTearDown(t.platformDispatcher.clearAccessibilityFeaturesTestValue);
      // tall enough for the whole page: SESSION sits above the pause and grey sections
      t.view.physicalSize = const Size(1080, 5600);
      t.view.devicePixelRatio = 2.5;
      addTearDown(t.view.reset);
      await body(t);
    });

const _apps = [FocusApp('com.instagram.android', 'Instagram'), FocusApp('com.reddit.frontpage', 'Reddit')];

Finder inKey(String key, Finder f) => find.descendant(of: find.byKey(Key(key)), matching: f);

void main() {
  test('hhmm_pads_hours_and_minutes', () {
    expect(hhmm(0), '00:00');
    expect(hhmm(22 * 60), '22:00');
    expect(hhmm(8 * 60 + 5), '08:05');
  });

  test('focus_state_reads_the_channel_map', () {
    final s = FocusState.fromMap({
      'pauseOn': true,
      'serviceOn': false,
      'apps': [
        {'package': 'com.instagram.android', 'label': 'Instagram'},
        {'package': 'x.y'},
      ],
      'greyOn': true,
      'greyStart': 1290,
      'greyEnd': 420,
      'greyPermission': true,
      'greyActive': true,
    });
    expect(s.pausing, isFalse);
    expect(s.apps.map((a) => a.label), ['Instagram', 'x.y']);
    expect((s.greyStart, s.greyEnd, s.greyActive), (1290, 420, true));
    final d = FocusState.fromMap(const {});
    expect((d.greyStart, d.greyEnd), (22 * 60, 8 * 60));
    expect(d.apps, isEmpty);
  });

  tw('focus_lists_the_apps_it_pauses', (tester) async {
    final e = FakeEngine()..focusValue = const FocusState(pauseOn: true, serviceOn: true, apps: _apps, greyPermission: true);
    await tester.pumpWidget(wrap(FocusScreen(engine: e)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('focus-settings')));
    await tester.pumpAndSettle();
    expect(find.text('pauses before'), findsOneWidget);
    expect(find.byKey(const Key('focus-app-com.instagram.android')), findsOneWidget);
    expect(find.text('Reddit'), findsOneWidget);
    expect(find.byKey(const Key('focus-no-apps')), findsNothing);
    expect(find.byKey(const Key('focus-service-off')), findsNothing);
  });

  tw('focus_says_when_the_laptop_lists_no_apps', (tester) async {
    final e = FakeEngine()..focusValue = const FocusState(pauseOn: true, serviceOn: true);
    await tester.pumpWidget(wrap(FocusScreen(engine: e)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('focus-settings')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('focus-no-apps')), findsOneWidget);
    expect(find.textContaining('not marked any phone app as distracting'), findsOneWidget);
  });

  tw('focus_asks_for_display_over_other_apps_while_it_is_off', (tester) async {
    final e = FakeEngine()..focusValue = const FocusState(pauseOn: true, serviceOn: false, apps: _apps);
    await tester.pumpWidget(wrap(FocusScreen(engine: e)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('focus-settings')));
    await tester.pumpAndSettle();
    expect(find.text('would pause before'), findsOneWidget);
    await tester.tap(find.byKey(const Key('focus-overlay')));
    expect(e.openedSettings, ['overlay']);
  });

  tw('focus_pause_turns_off_and_back_on_with_one_tap', (tester) async {
    final e = FakeEngine()..focusValue = const FocusState(pauseOn: true, serviceOn: true, apps: _apps);
    await tester.pumpWidget(wrap(FocusScreen(engine: e)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('focus-settings')));
    await tester.pumpAndSettle();
    expect(inKey('focus-pause', find.text('ON')), findsOneWidget);
    await tester.tap(find.byKey(const Key('focus-pause')));
    await tester.pumpAndSettle();
    expect(e.calls, contains('setPause:false'));
    expect(inKey('focus-pause', find.text('OFF')), findsOneWidget);
    expect(find.textContaining('one tap does that'), findsOneWidget);
    await tester.tap(find.byKey(const Key('focus-pause')));
    await tester.pumpAndSettle();
    expect(e.calls, contains('setPause:true'));
    expect(inKey('focus-pause', find.text('ON')), findsOneWidget);
  });

  tw('focus_weekend_bypass_is_off_by_default_and_toggles', (tester) async {
    final e = FakeEngine()..focusValue = const FocusState(pauseOn: true, serviceOn: true, apps: _apps);
    expect(FocusState.fromMap(const {}).weekendBypass, isFalse);
    expect(FocusState.fromMap(const {'weekendBypass': true}).weekendBypass, isTrue);
    await tester.pumpWidget(wrap(FocusScreen(engine: e)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('focus-settings')));
    await tester.pumpAndSettle();
    expect(inKey('focus-weekend', find.text('OFF')), findsOneWidget);
    await tester.tap(find.byKey(const Key('focus-weekend')));
    await tester.pumpAndSettle();
    expect(e.calls, contains('setWeekendBypass:true'));
    expect(inKey('focus-weekend', find.text('ON')), findsOneWidget);
  });

  tw('focus_grey_shows_the_exact_adb_command_without_permission', (tester) async {
    String? copied;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'] as String;
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    final e = FakeEngine()..focusValue = const FocusState(greyOn: true, greyPermission: false);
    await tester.pumpWidget(wrap(FocusScreen(engine: e)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('focus-settings')));
    await tester.pumpAndSettle();
    expect(find.text('adb shell pm grant dev.timetrack.app android.permission.WRITE_SECURE_SETTINGS'), findsOneWidget);
    expect(find.text('Waiting for the permission below.'), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('focus-adb-copy')));
    await tester.tap(find.byKey(const Key('focus-adb-copy')));
    await tester.pump();
    expect(copied, greyGrantCommand);
  });

  tw('focus_grey_hides_the_command_once_granted_and_toggles', (tester) async {
    final e = FakeEngine()..focusValue = const FocusState(greyPermission: true);
    await tester.pumpWidget(wrap(FocusScreen(engine: e)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('focus-settings')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('focus-grey-permission')), findsNothing);
    expect(find.text('22:00'), findsOneWidget);
    expect(find.text('08:00'), findsOneWidget);
    expect(find.text('Off. The screen keeps its colours.'), findsOneWidget);
    await tester.tap(find.byKey(const Key('focus-grey')));
    await tester.pumpAndSettle();
    expect(e.calls, contains('setGrey:true:1320-480'));
    expect(find.text('Colour now, grey from 22:00.'), findsOneWidget);
  });

  tw('focus_grey_says_when_it_is_grey_now', (tester) async {
    final e = FakeEngine()
      ..focusValue = const FocusState(greyOn: true, greyPermission: true, greyActive: true, greyStart: 1290, greyEnd: 420);
    await tester.pumpWidget(wrap(FocusScreen(engine: e)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('focus-settings')));
    await tester.pumpAndSettle();
    expect(find.text('Grey now, colour again at 07:00.'), findsOneWidget);
  });

  tw('focus_grey_says_it_is_stuck_when_the_permission_is_gone', (tester) async {
    final e = FakeEngine()..focusValue = const FocusState(greyOn: true, greyPermission: false, greyActive: true);
    await tester.pumpWidget(wrap(FocusScreen(engine: e)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('focus-settings')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Stuck grey'), findsOneWidget);
    expect(find.text(greyUndoHint), findsOneWidget);
  });

  tw('focus_grey_start_time_is_picked_in_24h', (tester) async {
    final e = FakeEngine()..focusValue = const FocusState(greyOn: true, greyPermission: true);
    await tester.pumpWidget(wrap(FocusScreen(engine: e)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('focus-settings')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('focus-grey-start')));
    await tester.pumpAndSettle();
    expect(find.byType(TimePickerDialog), findsOneWidget);
    await tester.tap(find.text('OK'));
    await tester.pumpAndSettle();
    expect(e.calls, contains('setGrey:true:1320-480'));
  });

  tw('focus_shows_engine_errors_instead_of_spinning', (tester) async {
    await tester.pumpWidget(wrap(FocusScreen(engine: _FailingFocus())));
    await tester.pumpAndSettle();
    expect(find.textContaining('focus down'), findsOneWidget);
  });

  tw('status_opens_focus', (tester) async {
    final e = FakeEngine()..focusValue = const FocusState(pauseOn: true, serviceOn: true, apps: _apps);
    await tester.pumpWidget(TimetrackApp(engine: e));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('tab-status')));
    await tester.pumpAndSettle();
    expect(find.textContaining('focus: idle'), findsOneWidget); // Status keeps only a one-line pointer
    await tester.tap(find.byKey(const Key('status-focus')));
    await tester.pumpAndSettle();
    expect(find.byType(FocusScreen), findsOneWidget);
    await tester.tap(find.byKey(const Key('focus-settings')));
    await tester.pumpAndSettle();
    expect(find.text('Instagram'), findsOneWidget);
  });
}

class _FailingFocus extends FakeEngine {
  @override
  Future<FocusState> focus() async => throw Exception('focus down');
}
