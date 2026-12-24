import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/engine.dart';
import 'package:timetrack/screens/chill.dart';
import 'package:timetrack/screens/focus.dart';
import 'package:timetrack/ui/theme.dart';

final t0 = DateTime(2026, 12, 19, 21);

void tw(String name, Future<void> Function(WidgetTester) body) => testWidgets(name, (t) async {
      t.platformDispatcher.accessibilityFeaturesTestValue = const FakeAccessibilityFeatures(disableAnimations: true);
      addTearDown(t.platformDispatcher.clearAccessibilityFeaturesTestValue);
      t.view.physicalSize = const Size(1080, 2400);
      t.view.devicePixelRatio = 2.5;
      addTearDown(t.view.reset);
      await body(t);
    });

Future<void> show(WidgetTester t, Widget w) async {
  await t.pumpWidget(MaterialApp(theme: monoTheme(), home: Scaffold(body: SingleChildScrollView(child: w))));
  await t.pumpAndSettle();
}

void main() {
  test('time_left_is_rounded_up_and_short', () {
    expect(chillLeft(const Duration(minutes: 42, seconds: 10)), '43 min left');
    expect(chillLeft(const Duration(minutes: 60)), '1 h left');
    expect(chillLeft(const Duration(minutes: 72)), '1 h 12 min left');
    expect(chillLeft(const Duration(seconds: 20)), '1 min left');
    expect(chillLeft(Duration.zero), 'done');
  });

  tw('idle_offers_three_lengths_and_says_nothing_else', (t) async {
    final e = FakeEngine()..clock = (() => t0);
    await show(t, ChillPanel(engine: e, clock: () => t0));
    expect(find.text('CHILL'), findsOneWidget);
    for (final m in [30, 60, 120]) {
      expect(find.byKey(Key('chill-$m')), findsOneWidget);
    }
    expect(find.byKey(const Key('chill-end')), findsNothing);
  });

  tw('tapping_a_length_starts_chill_on_the_phone_and_tells_the_laptop', (t) async {
    final e = FakeEngine()..clock = (() => t0);
    await show(t, ChillPanel(engine: e, clock: () => t0));
    await t.tap(find.byKey(const Key('chill-60')));
    await t.pumpAndSettle();
    expect(e.chillUntil, t0.add(const Duration(minutes: 60)));
    expect(e.commands.single.$1, 'chill_start');
    expect(e.commands.single.$2, {'minutes': 60});
    expect(find.byKey(const Key('chill-30')), findsNothing);
    expect(find.text('1 h left'), findsOneWidget);
    expect(find.byKey(const Key('chill-note')), findsOneWidget);
  });

  tw('end_stops_it_here_and_on_the_laptop', (t) async {
    final e = FakeEngine()
      ..clock = (() => t0)
      ..chillUntil = t0.add(const Duration(minutes: 20));
    await show(t, ChillPanel(engine: e, clock: () => t0));
    expect(find.text('20 min left'), findsOneWidget);
    await t.tap(find.byKey(const Key('chill-end')));
    await t.pumpAndSettle();
    expect(e.chillUntil, isNull);
    expect(e.commands.map((c) => c.$1), ['chill_stop']);
    expect(find.byKey(const Key('chill-30')), findsOneWidget);
  });

  tw('a_chill_that_has_run_out_shows_the_lengths_again', (t) async {
    final e = FakeEngine()
      ..clock = (() => t0)
      ..chillUntil = t0.subtract(const Duration(minutes: 1));
    await show(t, ChillPanel(engine: e, clock: () => t0));
    expect(find.byKey(const Key('chill-30')), findsOneWidget);
  });

  tw('hidden_while_a_block_runs', (t) async {
    final e = FakeEngine()..clock = (() => t0);
    await show(t, ChillPanel(engine: e, clock: () => t0, hidden: true));
    expect(find.text('CHILL'), findsNothing);
  });

  tw('starting_a_block_ends_a_chill', (t) async {
    final e = FakeEngine()
      ..clock = (() => t0)
      ..chillUntil = t0.add(const Duration(minutes: 20));
    await e.sessionStart(25);
    expect(e.chillUntil, isNull);
  });

  tw('the_focus_tab_has_the_chill_row_only_while_no_block_runs', (t) async {
    final e = FakeEngine()..clock = (() => t0);
    await t.pumpWidget(MaterialApp(theme: monoTheme(), home: Scaffold(body: FocusScreen(engine: e, clock: () => t0))));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('chill-30')), findsOneWidget);
    await t.tap(find.byKey(const Key('session-25')));
    await t.pumpAndSettle();
    expect(find.byKey(const Key('chill-30')), findsNothing);
  });
}
