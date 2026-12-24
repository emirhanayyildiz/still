import 'package:flutter/material.dart';
import 'package:flutter/scheduler.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/ui/bits.dart';
import 'package:timetrack/ui/theme.dart';

/// Counts how often it is created from scratch (initState).
class _Probe extends StatefulWidget {
  const _Probe(this.log);
  final List<String> log;

  @override
  State<_Probe> createState() => _ProbeState();
}

class _ProbeState extends State<_Probe> {
  @override
  void initState() {
    super.initState();
    widget.log.add('created');
  }

  @override
  Widget build(BuildContext context) => const Text('row');
}

void main() {
  spinnerTests();
  testWidgets('a_twitch_moves_the_row_but_never_rebuilds_it_from_scratch', (t) async {
    // otherwise the row's intro animation (bars lighting up, digits scrambling) replays on every twitch
    final log = <String>[];
    await t.pumpWidget(MaterialApp(theme: monoTheme(), home: Scaffold(body: TwitchScope(child: Twitch(child: _Probe(log))))));
    for (var i = 0; i < 12; i++) {
      await t.pump(const Duration(milliseconds: 700)); // several kicks (every 2.6 s) and their 120 ms moves
      await t.pump(const Duration(milliseconds: 60));
    }
    expect(log, ['created']);
  });
}

void spinnerTests() {
  testWidgets('the_spinner_turns_on_a_timer_not_on_every_frame', (t) async {
    // a ticker would redraw the whole screen at the display's rate (120 times a second)
    await t.pumpWidget(MaterialApp(theme: monoTheme(), home: const Scaffold(body: BrailleSpinner(label: 'fetching'))));
    final first = (t.widget(find.byType(Text)) as Text).data;
    await t.pump(const Duration(milliseconds: 100));
    final later = (t.widget(find.byType(Text)) as Text).data;
    expect(later, isNot(first)); // it turns
    expect(SchedulerBinding.instance.transientCallbackCount, 0); // without a running animation
  });
}
