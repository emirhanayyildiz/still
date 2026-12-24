import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/engine.dart';
import 'package:timetrack/main.dart';
import 'package:timetrack/screens/desk.dart';
import 'package:timetrack/screens/focus.dart';
import 'package:timetrack/screens/session.dart';
import 'package:timetrack/ui/theme.dart';

import 'screens_test.dart' show demoSnapshot;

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

FakeEngine engineAt(DateTime now) => FakeEngine()..clock = () => now;

Future<FakeEngine> panel(WidgetTester tester, {FakeEngine? engine}) async {
  final e = engine ?? engineAt(t0);
  await tester.pumpWidget(wrap(ListView(children: [SessionPanel(key: UniqueKey(), engine: e, clock: () => t0, onOpenDesk: () {})])));
  await tester.pumpAndSettle();
  return e;
}

FocusSession rest({bool extended = false}) => FocusSession(
      phase: SessionPhase.rest,
      startedAt: t0.subtract(const Duration(minutes: 52)),
      endsAt: t0.subtract(const Duration(minutes: 2)),
      minutes: 50,
      breakUntil: t0.add(const Duration(minutes: 6)),
      extended: extended,
      suggestion: 'walk for a few minutes, away from the desk',
    );

void main() {
  urgeSheetTests();
  pauseAndStopTests();
  test('clock_text_pads_and_grows_hours', () {
    expect(clockText(const Duration(minutes: 23, seconds: 5)), '23:05');
    expect(clockText(const Duration(minutes: 90)), '1:30:00');
    expect(clockText(const Duration(seconds: -3)), '00:00');
  });

  test('focus_session_reads_the_channel_map', () {
    final s = FocusSession.fromMap({
      'phase': 'break',
      'startMs': t0.millisecondsSinceEpoch,
      'endMs': t0.add(const Duration(minutes: 50)).millisecondsSinceEpoch,
      'breakUntil': t0.add(const Duration(minutes: 58)).millisecondsSinceEpoch,
      'minutes': 50,
      'extended': true,
      'nextStep': 'write the test',
      'dndAccess': true,
    });
    expect(s.phase, SessionPhase.rest);
    expect(s.left(t0.add(const Duration(minutes: 55))), const Duration(minutes: 3));
    expect((s.extended, s.nextStep, s.dndAccess, s.strict), (true, 'write the test', true, false));
    final idle = FocusSession.fromMap({'phase': 'idle', 'endMs': 0});
    expect(idle.phase, SessionPhase.idle);
    expect(idle.endsAt, isNull);
    expect(idle.left(t0), Duration.zero);
  });

  tw('session_offers_25_50_90_with_50_as_the_default', (tester) async {
    await panel(tester);
    for (final m in [25, 50, 90]) {
      expect(find.byKey(Key('session-$m')), findsOneWidget);
    }
    expect(tester.widget(find.byKey(const Key('session-50'))), isA<FilledButton>());
    expect(tester.widget(find.byKey(const Key('session-25'))), isA<OutlinedButton>());
    expect(find.text('OFF'), findsOneWidget); // strict is off by default
  });

  tw('session_start_runs_on_the_phone_then_tells_the_laptop', (tester) async {
    final e = await panel(tester);
    await tester.tap(find.byKey(const Key('session-50')));
    await tester.pump();
    await tester.pump();
    expect(e.calls, contains('sessionStart:50:false'));
    expect(e.commands.single.$1, 'focus_start');
    expect(e.commands.single.$2, {'minutes': 50});
    expect(find.text('50:00'), findsOneWidget);
    expect(find.text('laptop is focusing too'), findsOneWidget);
    expect(find.byKey(const Key('session-stop')), findsOneWidget);
  });

  tw('session_with_the_laptop_offline_is_phone_only', (tester) async {
    final e = engineAt(t0)..commandValue = const CommandResult(0, null);
    await panel(tester, engine: e);
    await tester.tap(find.byKey(const Key('session-25')));
    await tester.pumpAndSettle();
    expect(find.text('laptop offline: phone only'), findsOneWidget);
    expect(find.text('25:00'), findsOneWidget);
  });

  tw('session_strict_is_chosen_per_session', (tester) async {
    final e = await panel(tester);
    await tester.tap(find.byKey(const Key('session-strict')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('session-90')));
    await tester.pumpAndSettle();
    expect(e.calls, contains('sessionStart:90:true'));
    expect(find.text('ON'), findsOneWidget);
    await tester.tap(find.byKey(const Key('session-strict')));
    await tester.pumpAndSettle();
    expect(e.calls, contains('sessionStrict:false'));
  });

  tw('session_stop_tells_the_laptop_and_shows_the_block_summary', (tester) async {
    final e = await panel(tester);
    await tester.tap(find.byKey(const Key('session-50')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('session-stop')));
    await tester.pumpAndSettle();
    expect(e.commands.last.$1, 'focus_stop');
    expect(e.commands.last.$2, isEmpty);
    expect(find.text('block done'), findsOneWidget);
    expect(find.byKey(const Key('next-step-field')), findsNothing);
    await tester.tap(find.byKey(const Key('next-step-skip')));
    await tester.pumpAndSettle();
    expect(e.calls, contains('sessionNote:'));
  });

  tw('session_start_opens_the_full_screen_timer', (tester) async {
    var opened = 0;
    final e = engineAt(t0);
    await tester.pumpWidget(MaterialApp(
        theme: monoTheme(), home: Scaffold(body: SessionPanel(engine: e, onOpenDesk: () => opened++, clock: () => t0))));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('session-50')));
    await tester.pumpAndSettle();
    expect(opened, 1);
  });

  tw('session_left_open_asks_once_when_the_page_opens', (tester) async {
    final e = engineAt(t0)..sessionValue = const FocusSession(needsNote: true, nextStep: 'old');
    await panel(tester, engine: e);
    expect(find.text('block done'), findsOneWidget);
    await tester.tap(find.byKey(const Key('next-step-skip')));
    await tester.pumpAndSettle();
    expect(e.calls, contains('sessionNote:'));
    expect(find.text('block done'), findsNothing);
    expect(find.byKey(const Key('session-next-step')), findsNothing);
  });

  tw('session_break_extends_once_and_ends', (tester) async {
    final e = engineAt(t0)..sessionValue = rest();
    await panel(tester, engine: e);
    expect(find.text('06:00'), findsOneWidget);
    expect(find.textContaining('walk for a few minutes'), findsOneWidget);
    await tester.tap(find.byKey(const Key('session-extend')));
    await tester.pumpAndSettle();
    expect(find.text('11:00'), findsOneWidget);
    expect(find.byKey(const Key('session-extend')), findsNothing);
    await tester.tap(find.byKey(const Key('session-stop')));
    await tester.pumpAndSettle();
    expect(e.commands, isEmpty); // ending a break is the phone's business
    expect(find.byKey(const Key('session-50')), findsOneWidget);
  });

  tw('session_without_dnd_access_offers_the_grant_screen', (tester) async {
    final e = engineAt(t0);
    await tester.pumpWidget(wrap(DndSetting(engine: e)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('session-dnd')));
    expect(e.openedSettings, ['dnd']);
    final granted = engineAt(t0)..sessionValue = const FocusSession(dndAccess: true);
    await tester.pumpWidget(wrap(DndSetting(key: UniqueKey(), engine: granted)));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('session-dnd')), findsNothing);
    expect(find.byKey(const Key('session-dnd-state')), findsOneWidget);
  });

  tw('focus_page_starts_with_the_session_and_opens_desk', (tester) async {
    var opened = 0;
    final e = FakeEngine();
    await tester.pumpWidget(wrap(FocusScreen(engine: e, onOpenDesk: () => opened++)));
    await tester.pumpAndSettle();
    // the desk is one tap away from the top of the tab, running or not
    await tester.tap(find.byKey(const Key('open-desk')));
    expect(opened, 1);
    await tester.tap(find.byKey(const Key('session-50')));
    await tester.pumpAndSettle();
    expect(opened, 2); // starting a block still goes straight there
    await tester.tap(find.byKey(const Key('open-desk'))); // and back again later
    expect(opened, 3);
  });

  group('desk', () {
    Future<FakeEngine> desk(WidgetTester tester, FakeEngine e) async {
      await tester.pumpWidget(MaterialApp(theme: monoTheme(), home: Scaffold(body: DeskScreen(engine: e, clock: () => t0, seed: 1))));
      await tester.pump();
      await tester.pump();
      return e;
    }

    tw('desk_keeps_the_screen_on_and_shows_the_time_left', (tester) async {
      final e = engineAt(t0)
        ..sessionValue = FocusSession(
            phase: SessionPhase.focus,
            startedAt: t0.subtract(const Duration(minutes: 27)),
            endsAt: t0.add(const Duration(minutes: 23)),
            minutes: 50,
            nextStep: 'write the test')
        ..snapshotValue = demoSnapshot(
            generatedAt: t0,
            edit: (j) => j
              ..['now'] = {'label': 'VS Code', 'category': 'Dev', 'since': t0.millisecondsSinceEpoch}
              ..['work'] = {'last_productive': null, 'streak_s': 0, 'productive_today_s': 3 * 3600 + 600});
      await desk(tester, e);
      expect(e.screenOn, [true]);
      expect(find.text('23:00'), findsOneWidget);
      expect(find.byKey(const Key('desk-phase')), findsOneWidget);
      expect(find.text('productive today 3h 10m'), findsOneWidget);
      expect(find.text('laptop: VS Code'), findsOneWidget);
      expect(find.text('next step: write the test'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
      expect(e.screenOn, [true, false]);
    });

    tw('desk_refreshes_every_two_minutes_and_drifts', (tester) async {
      final e = await desk(tester, engineAt(t0)..sessionValue = rest());
      expect(e.calls.where((c) => c == 'refresh'), isEmpty);
      Offset drift() {
        final v = tester.widget<Transform>(find.byType(Transform).first).transform.getTranslation();
        return Offset(v.x, v.y);
      }

      expect(drift(), Offset.zero);
      await tester.pump(const Duration(minutes: 1));
      final first = drift();
      expect(first, isNot(Offset.zero));
      expect(first.dx.abs() <= DeskScreen.maxDrift && first.dy.abs() <= DeskScreen.maxDrift, isTrue);
      await tester.pump(const Duration(minutes: 1));
      expect(e.calls.where((c) => c == 'refresh'), hasLength(1));
      await tester.pumpWidget(const SizedBox());
    });

    tw('desk_idle_starts_a_block', (tester) async {
      final e = await desk(tester, engineAt(t0));
      await tester.tap(find.byKey(const Key('desk-50')));
      await tester.pump();
      await tester.pump();
      expect(e.calls, contains('sessionStart:50:false'));
      expect(e.commands.single.$1, 'focus_start');
    expect(e.commands.single.$2, {'minutes': 50});
      expect(find.text('50:00'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });

    tw('today_opens_desk', (tester) async {
      final e = FakeEngine();
      await tester.pumpWidget(TimetrackApp(engine: e));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('today-desk')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 500));
      expect(find.byType(DeskScreen), findsOneWidget);
      expect(e.screenOn, [true]);
      await tester.pumpWidget(const SizedBox());
    });
  });
}

class _HangingLaptop extends FakeEngine {
  final Completer<CommandResult> answer = Completer();
  @override
  Future<CommandResult> command(String name, [Map<String, Object?> args = const {}]) {
    commands.add((name, args));
    return answer.future;
  }
}

void pauseAndStopTests() {
  FocusSession running() => FocusSession(
        phase: SessionPhase.focus,
        startedAt: t0.subtract(const Duration(minutes: 10)),
        endsAt: t0.add(const Duration(minutes: 40)),
        minutes: 50,
        breakUntil: t0.add(const Duration(minutes: 48)),
      );

  test('paused_session_reads_the_channel_and_freezes_the_time', () {
    final s = FocusSession.fromMap({
      'phase': 'paused',
      'startMs': t0.subtract(const Duration(minutes: 10)).millisecondsSinceEpoch,
      'endMs': t0.add(const Duration(minutes: 40)).millisecondsSinceEpoch,
      'pausedAt': t0.millisecondsSinceEpoch,
      'minutes': 50,
    });
    expect(s.phase, SessionPhase.paused);
    expect(s.left(t0), const Duration(minutes: 40));
    expect(s.left(t0.add(const Duration(minutes: 9))), const Duration(minutes: 40));
    expect(s.progress(t0), closeTo(0.2, 1e-9));
  });

  test('clock_text_rounds_up_so_it_never_runs_ahead', () {
    expect(clockText(const Duration(milliseconds: 49500)), '00:50');
    expect(clockText(const Duration(milliseconds: 1)), '00:01');
    expect(clockText(Duration.zero), '00:00');
  });

  tw('stop_is_instant_even_when_the_laptop_never_answers', (tester) async {
    final e = _HangingLaptop()..clock = (() => t0)..sessionValue = running();
    await panel(tester, engine: e);
    await tester.tap(find.byKey(const Key('session-stop')));
    await tester.pump();
    await tester.pump();
    expect(e.calls, contains('sessionStop'));
    expect(e.commands.single.$1, 'focus_stop'); // asked, never answered
    expect(find.byKey(const Key('session-stop')), findsNothing); // the block is over on the phone
    expect(find.text('telling the laptop'), findsOneWidget);
    expect(find.byKey(const Key('session-undo')), findsOneWidget);
    e.answer.complete(const CommandResult(1, null));
    await tester.pump();
    await tester.pump();
    expect(find.text('laptop session stopped too'), findsOneWidget);
    await tester.pump(const Duration(seconds: 6));
    expect(find.byKey(const Key('session-undo')), findsNothing);
    await tester.pumpAndSettle();
  });

  tw('start_is_instant_even_when_the_laptop_never_answers', (tester) async {
    final e = _HangingLaptop()..clock = (() => t0);
    await panel(tester, engine: e);
    await tester.tap(find.byKey(const Key('session-50')));
    await tester.pump();
    await tester.pump();
    expect(find.byKey(const Key('session-stop')), findsOneWidget);
    expect(find.byKey(const Key('session-pause')), findsOneWidget);
    e.answer.complete(const CommandResult(1, null));
    await tester.pumpAndSettle();
  });

  tw('undo_restarts_the_remaining_time_and_the_laptop', (tester) async {
    final e = engineAt(t0)..sessionValue = running();
    await panel(tester, engine: e);
    await tester.tap(find.byKey(const Key('session-stop')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('next-step-skip')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('session-undo')));
    await tester.pumpAndSettle();
    expect(e.calls, contains('sessionUndo:2400'));
    expect(e.commands.last.$1, 'focus_start');
    expect(e.commands.last.$2, {'minutes': 40});
    expect(find.byKey(const Key('session-pause')), findsOneWidget);
    expect(find.text('40:00'), findsOneWidget);
    expect(find.byKey(const Key('session-undo')), findsNothing);
  });

  tw('pause_freezes_and_resume_restores_the_block', (tester) async {
    final e = engineAt(t0)..sessionValue = running();
    await panel(tester, engine: e);
    expect(find.byKey(const Key('session-progress')), findsOneWidget);
    await tester.tap(find.byKey(const Key('session-pause')));
    await tester.pumpAndSettle();
    expect(e.calls, contains('sessionPause'));
    expect(e.commands, isEmpty); // the laptop is left alone
    expect(find.text('paused · laptop still focusing'), findsOneWidget);
    expect(find.text('40:00'), findsOneWidget);
    expect(find.byKey(const Key('session-resume')), findsOneWidget);
    e.clock = () => t0.add(const Duration(minutes: 3));
    await tester.tap(find.byKey(const Key('session-resume')));
    await tester.pumpAndSettle();
    expect(e.calls, contains('sessionResume'));
    expect(find.byKey(const Key('session-pause')), findsOneWidget);
    expect(e.sessionValue.endsAt, t0.add(const Duration(minutes: 43)));
  });

  tw('stopping_while_paused_tells_the_laptop', (tester) async {
    final e = engineAt(t0)..sessionValue = running();
    await panel(tester, engine: e);
    await tester.tap(find.byKey(const Key('session-pause')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('session-stop')));
    await tester.pumpAndSettle();
    expect(e.commands.last.$1, 'focus_stop');
  });

  tw('desk_has_big_pause_and_stop_buttons', (tester) async {
    final e = engineAt(t0)..sessionValue = running();
    await tester.pumpWidget(MaterialApp(theme: monoTheme(), home: Scaffold(body: DeskScreen(engine: e, clock: () => t0, seed: 1))));
    await tester.pump();
    await tester.pump();
    expect(tester.getSize(find.byKey(const Key('desk-pause'))).height >= 56, isTrue);
    expect(find.byKey(const Key('desk-progress')), findsOneWidget);
    await tester.tap(find.byKey(const Key('desk-pause')));
    await tester.pump();
    await tester.pump();
    expect(find.text('paused · laptop still focusing'), findsOneWidget);
    await tester.tap(find.byKey(const Key('desk-resume')));
    await tester.pump();
    await tester.pump();
    expect(find.byKey(const Key('desk-pause')), findsOneWidget);
    await tester.tap(find.byKey(const Key('desk-stop')));
    await tester.pump();
    await tester.pump();
    expect(e.calls, contains('sessionStop'));
    expect(find.byKey(const Key('session-undo')), findsOneWidget);
    await tester.tap(find.byKey(const Key('session-undo')));
    await tester.pump();
    await tester.pump();
    expect(e.calls.any((c) => c.startsWith('sessionUndo')), isTrue);
    await tester.pumpWidget(const SizedBox());
  });
}

void urgeSheetTests() {
  tw('end_of_session_sheet_shows_urges_and_held', (tester) async {
    final e = engineAt(t0)
      ..sessionValue = FocusSession(
        phase: SessionPhase.rest,
        startedAt: t0.subtract(const Duration(minutes: 52)),
        endsAt: t0.subtract(const Duration(minutes: 2)),
        minutes: 50,
        breakUntil: t0.add(const Duration(minutes: 6)),
        needsNote: true,
        urges: 3,
        urgesHeld: 2,
      );
    await panel(tester, engine: e);
    expect(find.byKey(const Key('sheet-urges')), findsOneWidget);
    expect(find.text('urges this block: 3, held 2'), findsOneWidget);
  });
}
