import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/engine.dart';
import 'package:timetrack/screens/desk.dart';
import 'package:timetrack/ui/theme.dart';

import 'session_test.dart' show panel, tw, t0, engineAt;

void main() {
  tw('chips_default_to_ship_and_exam_turns_strict_on', (tester) async {
    await panel(tester);
    expect(tester.widget<ChoiceChip>(find.byKey(const Key('mode-SHIP'))).selected, true);
    expect(find.text('OFF'), findsOneWidget);
    await tester.tap(find.byKey(const Key('mode-EXAM')));
    await tester.pump();
    expect(find.text('ON'), findsOneWidget); // follows the mode default
    expect(tester.widget(find.byKey(const Key('session-90'))), isA<FilledButton>());
    await tester.tap(find.byKey(const Key('session-strict'))); // still changeable
    await tester.pump();
    expect(find.text('OFF'), findsOneWidget);
  });

  tw('leetcode_adds_its_45_button_highlighted', (tester) async {
    await panel(tester);
    await tester.tap(find.byKey(const Key('mode-LEETCODE')));
    await tester.pump();
    expect(tester.widget(find.byKey(const Key('session-45'))), isA<FilledButton>());
    expect(tester.widget(find.byKey(const Key('session-50'))), isA<OutlinedButton>());
  });

  tw('one_tap_starts_with_the_mode_and_goal_and_goal_is_optional', (tester) async {
    final e = await panel(tester);
    await tester.tap(find.byKey(const Key('mode-STUDY')));
    await tester.enterText(find.byKey(const Key('session-goal')), '  chapter 4  ');
    await tester.tap(find.byKey(const Key('session-25')));
    await tester.pump();
    await tester.pump();
    expect(e.modeCalls, ['STUDY|chapter 4']);
    expect(find.byKey(const Key('session-mode')), findsOneWidget);
    expect(find.text('STUDY · chapter 4'), findsOneWidget);
  });

  tw('no_goal_still_starts_and_shows_just_the_mode', (tester) async {
    final e = await panel(tester);
    await tester.tap(find.byKey(const Key('session-50')));
    await tester.pump();
    await tester.pump();
    expect(e.modeCalls, ['SHIP|']);
    expect(find.text('SHIP'), findsOneWidget);
  });

  tw('last_mode_and_its_goal_are_remembered', (tester) async {
    final e = engineAt(t0)
      ..sessionValue = const FocusSession(lastMode: 'EXAM', modeGoals: {'EXAM': 'OS paper', 'SHIP': 'sync'});
    await panel(tester, engine: e);
    expect(tester.widget<ChoiceChip>(find.byKey(const Key('mode-EXAM'))).selected, true);
    expect(find.text('OS paper'), findsOneWidget);
    expect(find.text('ON'), findsOneWidget);
    await tester.tap(find.byKey(const Key('mode-SHIP')));
    await tester.pump();
    expect(find.text('sync'), findsOneWidget);
  });

  tw('week_line_by_mode_is_one_tap_away', (tester) async {
    final e = engineAt(t0)..sessionValue = const FocusSession(weekByMode: {'SHIP': 200, 'EXAM': 90});
    await panel(tester, engine: e);
    expect(find.byKey(const Key('session-week')), findsNothing);
    await tester.tap(find.byKey(const Key('session-more')));
    await tester.pumpAndSettle();
    expect(find.text('this week: SHIP 3h 20m · EXAM 1h 30m'), findsOneWidget);
  });

  tw('desk_shows_mode_and_goal_while_focusing', (tester) async {
    final e = engineAt(t0)
      ..sessionValue = FocusSession(
        phase: SessionPhase.focus,
        startedAt: t0,
        endsAt: t0.add(const Duration(minutes: 50)),
        minutes: 50,
        mode: 'SHIP',
        goal: 'fix sync',
      );
    await tester.pumpWidget(MaterialApp(theme: monoTheme(), home: Scaffold(body: DeskScreen(engine: e, clock: () => t0, seed: 1))));
    await tester.pump();
    await tester.pump();
    expect(find.text('SHIP · fix sync'), findsOneWidget);
  });
}
