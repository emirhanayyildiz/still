import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/engine.dart';
import 'package:timetrack/main.dart';
import 'package:timetrack/screens/desk.dart';
import 'package:timetrack/screens/focus.dart';
import 'package:timetrack/ui/theme.dart';

Widget wrap(Widget child) => MaterialApp(theme: monoTheme(), home: Scaffold(body: child));

void tw(String name, Future<void> Function(WidgetTester) body) => testWidgets(name, (t) async {
      t.platformDispatcher.accessibilityFeaturesTestValue = const FakeAccessibilityFeatures(disableAnimations: true);
      addTearDown(t.platformDispatcher.clearAccessibilityFeaturesTestValue);
      t.view.physicalSize = const Size(1080, 4400);
      t.view.devicePixelRatio = 2.5;
      addTearDown(t.view.reset);
      await body(t);
    });

final t0 = DateTime(2026, 12, 15, 10, 0);

Future<FakeEngine> screen(WidgetTester tester, FakeEngine e) async {
  await tester.pumpWidget(wrap(FocusScreen(engine: e, clock: () => t0)));
  await tester.pumpAndSettle();
  return e;
}

FocusSession focusing() => FocusSession(
      phase: SessionPhase.focus,
      startedAt: t0.subtract(const Duration(minutes: 10)),
      endsAt: t0.add(const Duration(minutes: 40)),
      minutes: 50,
      nextStep: 'write the test',
      dndAccess: true,
      dndOn: true,
      urges: 2,
      urgesHeld: 2,
    );

void main() {
  scrollTests();
  tw('idle_shows_three_start_buttons_strict_and_the_urge_row', (tester) async {
    final e = FakeEngine()
      ..clock = (() => t0)
      ..sessionValue = const FocusSession(nextStep: 'write the test')
      ..urgesValue = const UrgeSummary(today: 2, todayHeld: 2, week: 2, weekHeld: 2);
    await screen(tester, e);
    for (final m in [25, 50, 90]) {
      expect(find.byKey(Key('session-$m')), findsOneWidget);
    }
    expect(find.byKey(const Key('session-strict')), findsOneWidget);
    expect(find.textContaining('next step'), findsNothing); // the tab stays short
    expect(find.byKey(const Key('urges-row')), findsOneWidget);
    expect(find.text('2 · held 2 of 2 \u203a'), findsOneWidget);
    // nothing else by default: settings are collapsed
    expect(find.text('PAUSE SCREEN'), findsNothing);
    expect(find.text('GREY HOURS'), findsNothing);
    expect(find.byKey(const Key('focus-settings')), findsOneWidget);
  });

  tw('idle_keeps_the_last_block_behind_more', (tester) async {
    final e = FakeEngine()
      ..sessionValue = FocusSession(
          startedAt: t0.subtract(const Duration(hours: 2)), endsAt: t0.subtract(const Duration(hours: 1)), minutes: 50, urges: 3, urgesHeld: 2);
    await screen(tester, e);
    expect(find.textContaining('min block'), findsNothing); // no history lines under the buttons
    await tester.tap(find.byKey(const Key('session-more')));
    await tester.pumpAndSettle();
    expect(find.text('last: 50 min block · urges 3, held 2'), findsOneWidget);
  });

  tw('one_tap_on_25_starts_the_session', (tester) async {
    final e = FakeEngine()..clock = (() => t0);
    await screen(tester, e);
    await tester.tap(find.byKey(const Key('session-25')));
    await tester.pump();
    await tester.pump();
    expect(e.calls, contains('sessionStart:25:false'));
    expect(e.commands.single.$1, 'focus_start');
    expect(find.byKey(const Key('session-stop')), findsOneWidget); // running, no confirm step
  });

  tw('strict_is_remembered_and_used_by_the_next_start', (tester) async {
    final e = FakeEngine()..clock = (() => t0)..sessionValue = const FocusSession(strictDefault: true);
    await screen(tester, e);
    expect(find.text('ON'), findsOneWidget); // the remembered value
    await tester.tap(find.byKey(const Key('session-90')));
    await tester.pump();
    await tester.pump();
    expect(e.calls, contains('sessionStart:90:true'));
  });

  tw('toggling_strict_while_idle_is_saved', (tester) async {
    final e = FakeEngine()..clock = (() => t0);
    await screen(tester, e);
    await tester.tap(find.byKey(const Key('session-strict')));
    await tester.pumpAndSettle();
    expect(e.calls, contains('sessionStrict:true'));
    expect(e.sessionValue.strictDefault, isTrue);
  });

  tw('active_shows_countdown_mode_and_buttons_the_rest_behind_more', (tester) async {
    final e = FakeEngine()..clock = (() => t0)..sessionValue = focusing();
    await screen(tester, e);
    expect(find.text('40:00'), findsOneWidget);
    expect(find.byKey(const Key('session-progress')), findsOneWidget);
    // only the time, the mode, pause and stop: the rest is on the timer screen
    expect(find.textContaining('min block'), findsNothing);
    expect(find.textContaining('next step'), findsNothing);
    expect(find.textContaining('urges this block'), findsNothing);
    expect(find.byKey(const Key('session-dnd-line')), findsNothing);
    await tester.tap(find.byKey(const Key('session-more')));
    await tester.pumpAndSettle();
    expect(find.text('focus · 50 min block'), findsOneWidget);
    expect(find.text('urges this block: 2, held 2'), findsOneWidget);
    expect(find.byKey(const Key('session-dnd-line')), findsOneWidget);
    expect(tester.getSize(find.byKey(const Key('session-pause'))).height >= 56, isTrue);
    expect(tester.getSize(find.byKey(const Key('session-stop'))).height >= 56, isTrue);
    expect(find.byKey(const Key('session-25')), findsNothing);
  });

  tw('paused_shows_frozen_time_resume_and_the_auto_end_warning', (tester) async {
    final e = FakeEngine()
      ..clock = (() => t0)
      ..sessionValue = focusing().copyWith(
          phase: SessionPhase.paused,
          pausedAt: t0.subtract(const Duration(seconds: 40)),
          endsAt: t0.add(const Duration(minutes: 40) - const Duration(seconds: 40)));
    await screen(tester, e);
    expect(find.text('40:00'), findsOneWidget);
    expect(find.byKey(const Key('session-paused')), findsOneWidget);
    expect(find.text('ends in 14:20 if paused'), findsOneWidget);
    expect(find.byKey(const Key('session-resume')), findsOneWidget);
    expect(tester.getSize(find.byKey(const Key('session-resume'))).height >= 56, isTrue);
  });

  tw('break_shows_countdown_suggestion_extend_and_end', (tester) async {
    final e = FakeEngine()
      ..clock = (() => t0)
      ..sessionValue = FocusSession(
        phase: SessionPhase.rest,
        startedAt: t0.subtract(const Duration(minutes: 52)),
        endsAt: t0.subtract(const Duration(minutes: 2)),
        minutes: 50,
        breakUntil: t0.add(const Duration(minutes: 6)),
        suggestion: 'look out of a window, at something far away',
      );
    await screen(tester, e);
    expect(find.text('06:00'), findsOneWidget);
    expect(find.textContaining('look out of a window'), findsOneWidget);
    expect(find.byKey(const Key('session-extend')), findsOneWidget);
    expect(find.text('end break'), findsOneWidget);
  });

  tw('stop_shows_the_undo_row_on_the_focus_screen', (tester) async {
    final e = FakeEngine()..clock = (() => t0)..sessionValue = focusing();
    await screen(tester, e);
    await tester.tap(find.byKey(const Key('session-stop')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('session-undo')), findsOneWidget);
  });

  tw('settings_hold_pause_screen_grey_hours_and_dnd', (tester) async {
    final e = FakeEngine()..focusValue = const FocusState(pauseOn: true, serviceOn: true);
    await screen(tester, e);
    await tester.tap(find.byKey(const Key('focus-settings')));
    await tester.pumpAndSettle();
    expect(find.text('PAUSE SCREEN'), findsOneWidget);
    expect(find.text('GREY HOURS'), findsOneWidget);
    expect(find.text('DO NOT DISTURB'), findsOneWidget);
    await tester.tap(find.byKey(const Key('focus-settings-back')));
    await tester.pumpAndSettle();
    expect(find.text('PAUSE SCREEN'), findsNothing);
  });

  tw('focus_is_its_own_tab', (tester) async {
    final e = FakeEngine();
    await tester.pumpWidget(TimetrackApp(engine: e));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('tab-focus')));
    await tester.pumpAndSettle();
    expect(find.byType(FocusScreen), findsOneWidget);
    expect(find.byKey(const Key('session-50')), findsOneWidget);
  });

  tw('desk_paused_shows_resume_and_the_auto_end_line', (tester) async {
    final e = FakeEngine()
      ..clock = (() => t0)
      ..sessionValue = focusing().copyWith(phase: SessionPhase.paused, pausedAt: t0.subtract(const Duration(minutes: 1)));
    await tester.pumpWidget(MaterialApp(theme: monoTheme(), home: Scaffold(body: DeskScreen(engine: e, clock: () => t0, seed: 1))));
    await tester.pump();
    await tester.pump();
    expect(find.byKey(const Key('desk-resume')), findsOneWidget);
    expect(find.text('ends in 14:00 if paused'), findsOneWidget);
  });
}

void scrollTests() {
  tw('scroll_counter_is_parked_and_hidden', (tester) async {
    final e = FakeEngine()..focusValue = const FocusState(scrollToday: 214);
    await screen(tester, e);
    await tester.tap(find.byKey(const Key('focus-settings')));
    await tester.pumpAndSettle();
    expect(find.text('SCROLL COUNTER'), findsNothing);
    expect(find.byKey(const Key('focus-scrolled')), findsNothing);
  });

  tw('settings_credit_the_animated_emoji', (tester) async {
    await screen(tester, FakeEngine());
    expect(find.byKey(const Key('focus-credit')), findsNothing);
    await tester.tap(find.byKey(const Key('focus-settings')));
    await tester.pumpAndSettle();
    expect(find.text('Animals: Microsoft Fluent Emoji (animated), MIT license'), findsOneWidget);
  });

  test('animal_asset_follows_the_swipe_ladder', () {
    expect(animalAsset(0), 'assets/animals/owl.gif');
    expect(animalAsset(49), 'assets/animals/owl.gif');
    expect(animalAsset(50), 'assets/animals/cat_face.gif');
    expect(animalAsset(99), 'assets/animals/cat_face.gif');
    expect(animalAsset(100), 'assets/animals/panda.gif');
    expect(animalAsset(9999), 'assets/animals/panda.gif');
  });

  test('focus_state_reads_the_scroll_fields', () {
    final s = FocusState.fromMap({'scrollOn': false, 'scrollToday': 9});
    expect((s.scrollOn, s.scrollToday), (false, 9));
    expect(FocusState.fromMap(const {}).scrollOn, isTrue);
  });
}
