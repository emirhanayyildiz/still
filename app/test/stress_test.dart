import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/engine.dart';
import 'package:timetrack/screens/stress.dart';
import 'package:timetrack/ui/theme.dart';

Widget wrap(Widget c) => MaterialApp(theme: monoTheme(), home: Scaffold(body: ListView(children: [c])));

void main() {
  test('stress_entry_reads_the_channel_map_with_context', () {
    final e = StressEntry.fromMap({
      'id': 5,
      'timeMs': 1800000000000,
      'level': 'stressed',
      'cause': 'sleep',
      'context': {'inSession': true, 'mode': 'SHIP', 'minutesIn': 12, 'app': 'com.x', 'scrolls': 4, 'screenMin': 90},
    });
    expect((e.id, e.level, e.cause), (5, 'stressed', 'sleep'));
    expect((e.context.inSession, e.context.mode, e.context.minutesIn), (true, 'SHIP', 12));
    expect((e.context.app, e.context.scrolls, e.context.screenMin), ('com.x', 4, 90));
  });

  test('old_records_without_context_read_as_unknown', () {
    final u = UrgeRecord.fromMap({'id': 1, 'timeMs': 1800000000000, 'pkg': 'p', 'label': 'P', 'outcome': 'closed'});
    expect(u.context.inSession, isFalse);
    expect(u.context.scrolls, isNull);
    expect(u.context.screenMin, isNull);
  });

  test('fake_engine_logs_and_sets_a_cause', () async {
    final e = FakeEngine();
    final id = await e.logStress('ok');
    expect((await e.stressLog()).single.level, 'ok');
    expect(await e.stressCause(id, 'hungry'), isTrue);
    expect((await e.stressLog()).single.cause, 'hungry');
    expect(await e.stressCause(999, 'sleep'), isFalse);
    expect(await e.urgeLog(), isEmpty);
  });

  testWidgets('three_buttons_log_then_optional_causes_then_done', (t) async {
    final e = FakeEngine();
    await t.pumpWidget(wrap(StressPanel(engine: e)));
    expect(find.text('calm'), findsOneWidget);
    expect(find.text('ok'), findsOneWidget);
    expect(find.text('stressed'), findsOneWidget);
    expect(find.text('sleep'), findsNothing);
    await t.tap(find.byKey(const Key('stress-stressed')));
    await t.pumpAndSettle();
    expect(e.calls, contains('logStress:stressed'));
    expect(find.text('logged: stressed'), findsOneWidget);
    expect(find.text('skip'), findsOneWidget);
    for (final c in stressCauses) {
      expect(find.text(c), findsOneWidget);
    }
    await t.tap(find.text("don't know"));
    await t.pumpAndSettle();
    expect(e.calls, contains("stressCause:1:don't know"));
    expect(find.text('sleep'), findsNothing);
  });

  testWidgets('skip_closes_the_causes_without_a_call', (t) async {
    final e = FakeEngine();
    await t.pumpWidget(wrap(StressPanel(engine: e)));
    await t.tap(find.byKey(const Key('stress-calm')));
    await t.pumpAndSettle();
    await t.tap(find.text('skip'));
    await t.pumpAndSettle();
    expect(find.text('sleep'), findsNothing);
    expect(e.calls.where((c) => c.startsWith('stressCause')), isEmpty);
  });
}
