import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/engine.dart';
import 'package:timetrack/screens/desk.dart';
import 'package:timetrack/screens/focus.dart';
import 'package:timetrack/screens/urges.dart';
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

final t0 = DateTime(2026, 12, 15, 15, 0);

UrgeSummary sample({LastUrge? last}) => UrgeSummary(
      today: 3,
      todayHeld: 2,
      session: 2,
      sessionHeld: 2,
      inSession: true,
      week: 7,
      weekHeld: 5,
      prevWeek: 10,
      byHour: [for (var h = 0; h < 24; h++) h == 15 ? 4 : (h == 16 ? 2 : 0)],
      tags: const {'stress': 4, 'bored': 1, 'habit': 0, 'untagged': 2},
      streak: 2,
      insight: 'most urges 3–5 pm, mostly stress',
      last: last,
    );

Future<void> panel(WidgetTester tester, FakeEngine e) async {
  await tester.pumpWidget(wrap(ListView(children: [UrgesPanel(engine: e)])));
  await tester.pumpAndSettle();
}

void main() {
  test('urge_summary_reads_the_channel_map', () {
    final u = UrgeSummary.fromMap({
      'today': 3,
      'todayHeld': 2,
      'inSession': true,
      'session': 1,
      'week': 7,
      'weekHeld': 5,
      'prevWeek': 9,
      'byHour': List.filled(24, 1),
      'tags': {'stress': 2, 'untagged': 5},
      'insight': 'x',
      'last': {'id': 4, 'timeMs': t0.millisecondsSinceEpoch, 'label': 'Instagram', 'outcome': 'closed', 'tag': null},
    });
    expect((u.today, u.todayHeld, u.session, u.week, u.prevWeek), (3, 2, 1, 7, 9));
    expect(u.inSession, isTrue);
    expect(u.byHour.length, 24);
    expect(u.tags['stress'], 2);
    expect(u.last!.label, 'Instagram');
    expect(u.heldRate, closeTo(5 / 7, 1e-9));
    final empty = UrgeSummary.fromMap(const {});
    expect((empty.today, empty.last, empty.heldRate), (0, null, null));
  });

  test('focus_session_carries_the_block_urges', () {
    final s = FocusSession.fromMap({'phase': 'focus', 'urges': 3, 'urgesHeld': 2});
    expect((s.urges, s.urgesHeld), (3, 2));
    expect(blockUrges(s), 'urges this block: 3, held 2');
    expect(FocusSession.fromMap(const {}).urges, 0);
  });

  test('delta_held_and_tag_text', () {
    expect((signed(2), signed(-3), signed(0)), ('+2', '\u22123', '0'));
    expect(heldOf(5, 7), 'held 5 of 7');
    expect(tagSplit(const {'stress': 4, 'bored': 0, 'untagged': 2}), 'stress 4');
  });

  tw('urges_panel_shows_counts_bar_strip_week_rows_and_insight', (tester) async {
    final e = FakeEngine()..urgesValue = sample();
    await panel(tester, e);
    expect(find.text('URGES TODAY'), findsOneWidget);
    expect(find.text('3'), findsOneWidget);
    expect(find.text('held 2 of 3'), findsOneWidget);
    expect(find.text('this block: 2 · held 2 of 2'), findsOneWidget);
    expect(find.text('most at 15:00'), findsOneWidget);
    expect(find.text('vs 10'), findsOneWidget);
    expect(find.text('−3'), findsOneWidget);
    expect(find.text('5 of 7'), findsOneWidget);
    expect(find.text('stress 4 · bored 1'), findsOneWidget); // untagged is not a reason
    expect(find.textContaining('in a row'), findsNothing); // no streaks
    expect(tester.widget<Expanded>(find.byKey(const Key('urges-bar-held'))).flex, 2);
    expect(find.text('most urges 3–5 pm, mostly stress'), findsOneWidget);
    expect(find.byKey(const Key('urges-strip')), findsOneWidget);
    for (var h = 0; h < 24; h++) {
      expect(find.byKey(Key('urge-bar-$h')), findsOneWidget);
    }
    final tall = tester.getSize(find.byKey(const Key('urge-bar-15'))).height;
    final short = tester.getSize(find.byKey(const Key('urge-bar-16'))).height;
    final none = tester.getSize(find.byKey(const Key('urge-bar-3'))).height;
    expect(tall > short && short > none, isTrue);
  });

  tw('urges_panel_hides_the_block_line_outside_a_session', (tester) async {
    final u = sample();
    final e = FakeEngine()
      ..urgesValue = UrgeSummary(today: u.today, todayHeld: u.todayHeld, week: u.week, weekHeld: u.weekHeld, byHour: u.byHour);
    await panel(tester, e);
    expect(find.byKey(const Key('urges-session')), findsNothing);
  });

  tw('urges_panel_says_so_when_there_are_none', (tester) async {
    await panel(tester, FakeEngine());
    expect(find.byKey(const Key('urges-empty')), findsOneWidget);
    expect(find.byKey(const Key('urges-strip')), findsNothing);
  });

  tw('urges_panel_survives_an_engine_error', (tester) async {
    await panel(tester, FakeEngine()..urgesError = Exception('down'));
    expect(find.textContaining('could not read urges'), findsOneWidget);
  });

  tw('the_last_urge_can_be_tagged_once', (tester) async {
    final last = LastUrge(id: 9, at: DateTime(2026, 12, 15, 14, 32), label: 'Instagram', outcome: 'closed');
    final e = FakeEngine()..urgesValue = sample(last: last);
    await panel(tester, e);
    expect(find.text('Instagram 14:32 · held'), findsOneWidget);
    await tester.tap(find.byKey(const Key('urge-tag-stress')));
    await tester.pumpAndSettle();
    expect(e.calls, contains('tagUrge:9:stress'));
    expect(find.text('Instagram 14:32 · held · stress'), findsOneWidget);
    expect(find.byKey(const Key('urge-tag-stress')), findsNothing);
  });

  tw('focus_page_has_an_urges_section', (tester) async {
    final e = FakeEngine()
      ..focusValue = const FocusState(pauseOn: true, serviceOn: true, greyPermission: true)
      ..urgesValue = sample();
    await tester.pumpWidget(wrap(FocusScreen(engine: e)));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('urges-strip')), findsNothing); // closed: headline only
    expect(find.text('3 · held 2 of 3 \u203a'), findsOneWidget); // closed: one line
    expect(find.byKey(const Key('urges-strip')), findsNothing);
    await tester.tap(find.byKey(const Key('urges-row')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('urges-strip')), findsOneWidget);
    expect(e.calls, contains('urges'));
  });

  tw('desk_shows_urges_this_block_while_focusing', (tester) async {
    final e = FakeEngine()
      ..clock = (() => t0)
      ..sessionValue = FocusSession(
        phase: SessionPhase.focus,
        startedAt: t0.subtract(const Duration(minutes: 10)),
        endsAt: t0.add(const Duration(minutes: 40)),
        minutes: 50,
        urges: 2,
        urgesHeld: 2,
      );
    await tester.pumpWidget(MaterialApp(theme: monoTheme(), home: Scaffold(body: DeskScreen(engine: e, clock: () => t0, seed: 1))));
    await tester.pump();
    await tester.pump();
    expect(find.text('urges this block: 2, held 2'), findsOneWidget);
  });

  tw('desk_has_no_urge_line_when_idle', (tester) async {
    final e = FakeEngine()..clock = (() => t0);
    await tester.pumpWidget(MaterialApp(theme: monoTheme(), home: Scaffold(body: DeskScreen(engine: e, clock: () => t0, seed: 1))));
    await tester.pump();
    await tester.pump();
    expect(find.byKey(const Key('desk-urges')), findsNothing);
  });
}
