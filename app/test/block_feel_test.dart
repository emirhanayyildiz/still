import 'package:timetrack/screens/block_feel.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/block_feel.dart';
import 'package:timetrack/engine.dart';
import 'package:timetrack/screens/focus.dart';
import 'package:timetrack/screens/session.dart';
import 'package:timetrack/ui/theme.dart';

void main() {
  engineTests();
  summaryTests();
  sheetTests();
  focusRowTests();
}

final start = DateTime(2026, 12, 17, 9, 0);

void engineTests() {
  test('log_context_reads_the_finished_block_and_phone_quiet', () {
    final c = LogContext.fromMap({'blockMode': 'SHIP', 'blockMin': 50, 'blockStartMs': start.millisecondsSinceEpoch, 'quietMin': 410});
    expect((c.blockMode, c.blockMin, c.blockStartedAt, c.quietMin), ('SHIP', 50, start, 410));
    final old = LogContext.fromMap({'mode': 'SHIP', 'screenMin': 9});
    expect((old.blockMode, old.blockMin, old.blockStartedAt, old.quietMin), (null, null, null, null));
  });

  test('channel_sends_the_finished_block_and_stays_as_before_without_one', () async {
    TestWidgetsFlutterBinding.ensureInitialized();
    final seen = <Object?>[];
    const channel = MethodChannel('timetrack/engine');
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(channel, (call) async {
      seen.add(call.arguments);
      return 1;
    });
    addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
    await ChannelEngine().logStress('ok');
    await ChannelEngine().logStress('stressed', mode: 'SHIP', minutes: 50, startedAt: start);
    expect(seen, [
      {'level': 'ok'},
      {'level': 'stressed', 'mode': 'SHIP', 'minutes': 50, 'startMs': start.millisecondsSinceEpoch},
    ]);
  });

  test('fake_engine_keeps_the_block_with_the_entry', () async {
    final e = FakeEngine()..quietMinValue = 300;
    await e.logStress('calm', mode: 'STUDY', minutes: 25, startedAt: start);
    final c = (await e.stressLog()).single.context;
    expect((c.blockMode, c.blockMin, c.blockStartedAt, c.quietMin), ('STUDY', 25, start, 300));
    expect(e.calls, ['logStress:calm']);
  });
}

/// A tap about a block that started on [day] at [hour].
StressEntry felt(String level, {String mode = 'SHIP', int day = 17, int hour = 9, int? quiet, DateTime? at}) {
  final began = DateTime(2026, 12, day, hour);
  return StressEntry(
    id: began.millisecondsSinceEpoch,
    at: at ?? began.add(const Duration(minutes: 50)),
    level: level,
    context: LogContext(blockMode: mode, blockMin: 50, blockStartedAt: began, quietMin: quiet),
  );
}

/// A tap from the old panel or widget: not about a block.
final oldTap = StressEntry(id: 1, at: DateTime(2026, 12, 17, 8), level: 'stressed', context: const LogContext(mode: 'SHIP'));

final noon = DateTime(2026, 12, 17, 12);

void summaryTests() {
  test('line_waits_for_three_blocks_of_the_mode', () {
    final two = [felt('stressed'), felt('ok', hour: 10), felt('stressed', mode: 'STUDY', hour: 11), oldTap];
    expect(feelLine(two, 'SHIP'), 'logged. patterns show after a few blocks');
    expect(feelLine(const [], 'SHIP'), 'logged. patterns show after a few blocks');
  });

  test('line_counts_stressed_over_the_last_five_blocks_of_the_mode', () {
    final all = [
      felt('stressed', day: 10), // sixth newest: left out
      felt('stressed', day: 11),
      felt('ok', day: 12),
      felt('stressed', day: 13),
      felt('calm', day: 14),
      felt('stressed', day: 15),
      felt('calm', mode: 'EXAM', day: 16),
      oldTap,
    ];
    expect(feelLine(all, 'SHIP'), 'SHIP: stressed after 3 of your last 5 blocks');
    expect(feelLine(all.sublist(1, 4), 'SHIP'), 'SHIP: stressed after 2 of your last 3 blocks');
  });

  test('headline_covers_every_mode_and_is_empty_until_a_block_is_logged', () {
    expect(feltHeadline(const []), isNull);
    expect(feltHeadline([oldTap]), isNull);
    final all = [for (var d = 1; d <= 6; d++) felt(d > 3 ? 'stressed' : 'ok', day: d, mode: d.isEven ? 'SHIP' : 'EXAM')];
    expect(feltHeadline(all), 'stressed 3 of last 5');
    expect(feltHeadline([felt('calm')]), 'stressed 0 of last 1');
  });

  test('by_mode_in_the_apps_order_and_by_start_hour', () {
    final all = [
      felt('stressed', mode: 'EXAM', hour: 23),
      felt('ok', mode: 'EXAM', day: 16, hour: 2),
      felt('stressed', hour: 5),
      felt('calm', hour: 11),
      felt('ok', hour: 12),
      felt('stressed', hour: 17),
      oldTap,
    ];
    expect(feltByMode(all), ['SHIP: stressed 2 of 4', 'EXAM: stressed 1 of 2']);
    expect(feltByTime(all), [
      'morning (05\u201312): stressed 1 of 2',
      'afternoon (12\u201317): stressed 0 of 1',
      'evening (17\u201322): stressed 1 of 1',
      'night (22\u201305): stressed 1 of 2',
    ]);
  });

  test('quiet_nights_compare_only_with_three_on_each_side', () {
    final short = [felt('stressed', day: 1, quiet: 200), felt('stressed', day: 2, quiet: 359), felt('ok', day: 3, quiet: 0)];
    final other = [felt('ok', day: 4, quiet: 360), felt('stressed', day: 5, quiet: 500), felt('calm', day: 6, quiet: 480)];
    expect(feltByQuiet([...short, ...other, felt('stressed', day: 7)]), [
      'phone quiet under 6 h: stressed 2 of 3',
      'other nights: stressed 1 of 3',
    ]);
    expect(feltByQuiet([...short, ...other.take(2), felt('ok', day: 7)]), isEmpty);
    expect(feltByQuiet([...short.take(2), ...other]), isEmpty);
  });

  test('last_night_comes_only_from_a_tap_made_today', () {
    expect(lastNightQuiet([felt('ok', quiet: 400), felt('ok', hour: 10, quiet: 425)], noon), 'last night: phone quiet 7 h 05 min');
    expect(lastNightQuiet([felt('ok', quiet: 45), felt('ok', hour: 10)], noon), 'last night: phone quiet 45 min');
    expect(lastNightQuiet([felt('ok', day: 16, quiet: 400)], noon), isNull);
    expect(lastNightQuiet([felt('ok')], noon), isNull);
  });
}

void tw(String name, Future<void> Function(WidgetTester) body) => testWidgets(name, (t) async {
      t.platformDispatcher.accessibilityFeaturesTestValue = const FakeAccessibilityFeatures(disableAnimations: true);
      addTearDown(t.platformDispatcher.clearAccessibilityFeaturesTestValue);
      t.view.physicalSize = const Size(1080, 4400);
      t.view.devicePixelRatio = 2.5;
      addTearDown(t.view.reset);
      await body(t);
    });

Widget wrap(Widget child) => MaterialApp(theme: monoTheme(), home: Scaffold(body: child));

/// A SHIP block that just finished and is now in its break.
FocusSession finished({int ran = 50}) => FocusSession(
      phase: SessionPhase.rest,
      startedAt: start,
      endsAt: start.add(Duration(minutes: ran)),
      minutes: 50,
      breakUntil: start.add(Duration(minutes: ran + 8)),
      mode: 'SHIP',
      needsNote: true,
    );

Future<void> openSheet(WidgetTester tester, Engine engine, FocusSession? session) async {
  await tester.pumpWidget(wrap(Builder(
    builder: (context) => TextButton(onPressed: () => askNextStep(context, engine, session: session), child: const Text('open')),
  )));
  await tester.tap(find.text('open'));
  await tester.pumpAndSettle();
}

Future<void> tap(WidgetTester tester, String key) async {
  await tester.tap(find.byKey(Key(key)));
  await tester.pumpAndSettle();
}

void sheetTests() {
  tw('sheet_asks_how_the_block_felt_and_shows_one_line_back', (tester) async {
    final e = FakeEngine()..stressEntries.addAll([felt('stressed', day: 15), felt('ok', day: 16)]);
    await openSheet(tester, e, finished());
    expect(find.text('how did that block feel?'), findsOneWidget);
    for (final l in ['calm', 'ok', 'stressed']) {
      expect(find.byKey(Key('feel-$l')), findsOneWidget);
    }
    await tap(tester, 'feel-stressed');
    expect(e.calls, contains('logStress:stressed'));
    final c = (await e.stressLog()).last.context;
    expect((c.blockMode, c.blockMin, c.blockStartedAt), ('SHIP', 50, start));
    expect(find.text('SHIP: stressed after 2 of your last 3 blocks'), findsOneWidget);
    expect(find.byKey(const Key('feel-calm')), findsNothing); // one answer per block
    await tap(tester, 'next-step-skip');
    expect(find.text('block done'), findsNothing);
    expect(e.calls, contains('sessionNote:'));
  });

  tw('a_block_stopped_early_is_logged_with_the_time_it_ran', (tester) async {
    final e = FakeEngine();
    await openSheet(tester, e, finished(ran: 20));
    await tap(tester, 'feel-calm');
    expect((await e.stressLog()).single.context.blockMin, 20);
    expect(find.text('logged. patterns show after a few blocks'), findsOneWidget);
  });

  tw('closing_without_an_answer_works_as_before', (tester) async {
    final e = FakeEngine();
    await openSheet(tester, e, finished());
    await tap(tester, 'next-step-skip');
    expect(find.text('block done'), findsNothing);
    expect(e.calls, ['sessionNote:']);
  });

  tw('an_answer_that_cannot_be_saved_can_be_tried_again', (tester) async {
    final e = _FailingLog();
    await openSheet(tester, e, finished());
    await tap(tester, 'feel-ok');
    expect(find.byKey(const Key('feel-ok')), findsOneWidget);
    expect(find.byKey(const Key('feel-line')), findsNothing);
  });
}

class _FailingLog extends FakeEngine {
  @override
  Future<int> logStress(String level, {String? mode, int? minutes, DateTime? startedAt}) async => throw Exception('down');
}

Future<void> openFocus(WidgetTester tester, FakeEngine e) async {
  await tester.pumpWidget(wrap(FocusScreen(engine: e, clock: () => noon)));
  await tester.pumpAndSettle();
}

void focusRowTests() {
  tw('focus_has_no_blocks_row_until_a_block_is_logged', (tester) async {
    await openFocus(tester, FakeEngine()..stressEntries.add(oldTap));
    expect(find.text('BLOCKS FELT'), findsNothing);
  });

  tw('blocks_row_sits_under_urges_and_opens_to_plain_counts', (tester) async {
    final e = FakeEngine()
      ..stressEntries.addAll([
        felt('stressed', day: 12, quiet: 200),
        felt('stressed', day: 13, quiet: 300),
        felt('ok', day: 14, quiet: 320),
        felt('ok', day: 15, quiet: 480),
        felt('calm', day: 16, mode: 'STUDY', hour: 18, quiet: 500),
        felt('stressed', day: 17, mode: 'STUDY', quiet: 425),
      ]);
    await openFocus(tester, e);
    expect(find.text('stressed 2 of last 5 \u203a'), findsOneWidget);
    expect(tester.getTopLeft(find.text('BLOCKS FELT')).dy, greaterThan(tester.getTopLeft(find.text('URGES TODAY')).dy));
    expect(find.textContaining('SHIP:'), findsNothing); // closed: one line

    await tap(tester, 'felt-row');
    for (final line in [
      'SHIP: stressed 2 of 4',
      'STUDY: stressed 1 of 2',
      'morning (05\u201312): stressed 3 of 5',
      'evening (17\u201322): stressed 0 of 1',
      'phone quiet under 6 h: stressed 2 of 3',
      'other nights: stressed 1 of 3',
      'last night: phone quiet 7 h 05 min',
    ]) {
      expect(find.text(line), findsOneWidget, reason: line);
    }
    expect(find.textContaining('%'), findsNothing);
    expect(find.textContaining('sleep'), findsNothing);

    await tap(tester, 'felt-hide');
    expect(find.textContaining('SHIP:'), findsNothing);
    expect(find.byKey(const Key('felt-row')), findsOneWidget);
  });

  tw('blocks_row_appears_after_the_first_answer_on_the_sheet', (tester) async {
    final e = FakeEngine()
      ..clock = (() => noon)
      ..sessionValue = finished();
    await openFocus(tester, e); // the sheet is waiting for this block
    await tap(tester, 'feel-stressed');
    await tap(tester, 'next-step-skip');
    expect(find.text('stressed 1 of last 1 \u203a'), findsOneWidget);
  });

  testWidgets('feeling_words_stay_on_one_line_on_a_narrow_phone', (t) async {
    t.view.physicalSize = const Size(360, 780);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    await t.pumpWidget(MaterialApp(
        theme: monoTheme(), home: Scaffold(body: Padding(padding: const EdgeInsets.all(24), child: BlockFeelQuestion(engine: FakeEngine())))));
    double height(String w) => t.getSize(find.text(w)).height;
    expect(height('stressed'), height('ok'));
  });
}
