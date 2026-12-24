import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/ui/bits.dart';
import 'package:timetrack/ui/decrypt_text.dart';
import 'package:timetrack/ui/motion.dart';
import 'package:timetrack/ui/theme.dart';

Widget reduced(Widget child, {bool off = true}) => MediaQuery(
      data: MediaQueryData(disableAnimations: off),
      child: Directionality(textDirection: TextDirection.ltr, child: child),
    );

void main() {
  test('theme_is_black_and_mono', () {
    final t = monoTheme();
    expect(t.scaffoldBackgroundColor, Mono.black);
    expect(t.textTheme.bodyMedium!.fontFamily, 'JetBrainsMono');
  });

  testWidgets('motion_follows_disable_animations', (tester) async {
    bool? seen;
    await tester.pumpWidget(reduced(Builder(builder: (c) {
      seen = motionOn(c);
      return const SizedBox();
    })));
    expect(seen, false);
    await tester.pumpWidget(reduced(Builder(builder: (c) {
      seen = motionOn(c);
      return const SizedBox();
    }), off: false));
    expect(seen, true);
  });

  String shown(WidgetTester t) => t.widget<Text>(find.byType(Text)).data!;

  testWidgets('decrypt_ends_on_final_text', (tester) async {
    await tester.pumpWidget(reduced(const DecryptText('3h 10m'), off: false));
    await tester.pump(const Duration(milliseconds: 600));
    expect(find.text('3h 10m'), findsOneWidget);
  });

  testWidgets('decrypt_mid_way_keeps_length_and_spaces', (tester) async {
    await tester.pumpWidget(reduced(const DecryptText('3h 10m'), off: false));
    await tester.pump(const Duration(milliseconds: 260));
    final s = shown(tester);
    expect(s.length, 6);
    expect(s[2], ' ');
    expect(s, isNot('3h 10m'));
    await tester.pump(const Duration(seconds: 1));
  });

  testWidgets('decrypt_retargets_when_text_changes', (tester) async {
    await tester.pumpWidget(reduced(const DecryptText('1h 00m'), off: false));
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pumpWidget(reduced(const DecryptText('2h 00m'), off: false));
    await tester.pump(const Duration(milliseconds: 700));
    expect(find.text('2h 00m'), findsOneWidget);
    expect(find.text('1h 00m'), findsNothing);
  });

  testWidgets('decrypt_motion_off_is_instant', (tester) async {
    await tester.pumpWidget(reduced(const DecryptText('5h 06m')));
    expect(find.text('5h 06m'), findsOneWidget);
  });

  test('lit_cells_edges', () {
    expect(litCells(0, 96, 28), 0);
    expect(litCells(5, 0, 28), 0);
    expect(litCells(1, 96, 28), 1);
    expect(litCells(96, 96, 28), 28);
    expect(litCells(200, 96, 28), 28);
  });

  test('meter_segments_cap_at_forty', () {
    expect(meterSegments(0, 0), (laptop: 0, phone: 0));
    expect(meterSegments(6120, 12240), (laptop: 4, phone: 9));
    expect(meterSegments(15 * 3600, 5 * 3600), (laptop: 38, phone: 2));
  });

  testWidgets('cellbar_lights_cells_over_time', (tester) async {
    await tester.pumpWidget(reduced(const CellBar(lit: 5, bright: true), off: false));
    await tester.pump(const Duration(seconds: 1));
    final lit = tester.widgetList<ColoredBox>(find.byType(ColoredBox)).where((b) => b.color == Mono.white);
    expect(lit.length, 5);
  });

  testWidgets('twitch_scope_motion_off_starts_no_timer', (tester) async {
    await tester.pumpWidget(reduced(const TwitchScope(
      child: Column(children: [Twitch(child: Text('a')), Twitch(child: Text('b')), BlinkCursor(), BrailleSpinner(label: 'x')]),
    )));
    await tester.pumpAndSettle();
    expect(find.text('⠿ x'), findsOneWidget);
  });

  testWidgets('blink_cursor_does_not_redraw_every_frame', (tester) async {
    await tester.pumpWidget(reduced(const BlinkCursor(), off: false));
    await tester.pump(const Duration(milliseconds: 16));
    expect(tester.binding.hasScheduledFrame, isFalse);         // idle between blinks
    await tester.pump(const Duration(milliseconds: 1100));
    expect(tester.widget<ColoredBox>(find.byType(ColoredBox)).color, Mono.black);
    await tester.pump(const Duration(milliseconds: 1050));
    expect(tester.widget<ColoredBox>(find.byType(ColoredBox)).color, Mono.white);
  });

  testWidgets('day_meter_segments_are_four_pixels_tall', (tester) async {
    await tester.pumpWidget(reduced(const Align(alignment: Alignment.topLeft, child: SizedBox(width: 300, child: DayMeter(laptopS: 8220, phoneS: 13020)))));
    final boxes = find.byType(ColoredBox);
    expect(boxes, findsNWidgets(40));
    expect(tester.getSize(boxes.first).height, 4);
    expect(tester.widget<ColoredBox>(boxes.first).color, Mono.mid);
  });

  testWidgets('day_meter_marks_a_line_at_its_seconds', (tester) async {
    await tester.pumpWidget(reduced(const Center(
        child: SizedBox(width: 400, child: DayMeter(laptopS: 3600, phoneS: 0, markS: 8 * 3600)))));
    final meter = tester.getTopLeft(find.byType(DayMeter)).dx;
    expect(tester.getTopLeft(find.byKey(const Key('limit-mark'))).dx - meter, 199);   // half of a 16 h day
    await tester.pumpWidget(reduced(const Center(child: SizedBox(width: 400, child: DayMeter(laptopS: 0, phoneS: 0)))));
    expect(find.byKey(const Key('limit-mark')), findsNothing);
  });
}
