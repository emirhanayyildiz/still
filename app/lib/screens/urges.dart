/// URGES on the Focus page: how often the pause screen came up (the urge to open a distracting
/// app), when, whether it was held, and why. Numbers only, no judgement; data stays on the phone.
library;

import 'package:flutter/material.dart';

import '../engine.dart';
import '../ui/theme.dart';

/// "+2" / "−3" / "0": this week against the one before.
String signed(int d) => d > 0 ? '+$d' : (d < 0 ? '\u2212${-d}' : '0');

/// "held 5 of 7": held means you did not open the app.
String heldOf(int held, int total) => 'held $held of $total';

/// "stress 5 · bored 2 · habit 1": the reasons given, zero entries and untagged left out.
String tagSplit(Map<String, int> tags) {
  final parts = [
    for (final k in urgeTags)
      if ((tags[k] ?? 0) > 0) '$k ${tags[k]}',
  ];
  return parts.join(' · ');
}

/// "urges this block: 2, held 2" for DESK and the end-of-session sheet.
String blockUrges(FocusSession s) => 'urges this block: ${s.urges}, held ${s.urgesHeld}';

class UrgesPanel extends StatefulWidget {
  const UrgesPanel({super.key, required this.engine, this.collapsed = false});
  final Engine engine;

  /// Start as one compact row ("urges today 3 · held 2 ›") that opens the detail when tapped.
  final bool collapsed;

  @override
  State<UrgesPanel> createState() => _UrgesPanelState();
}

class _UrgesPanelState extends State<UrgesPanel> with WidgetsBindingObserver {
  UrgeSummary? _u;
  String? _error;
  late bool _closed = widget.collapsed;

  static const _dim = TextStyle(fontSize: 11, color: Mono.dim, letterSpacing: 0.4);
  static const _body = TextStyle(color: Mono.mid, fontSize: 11.5, height: 1.6);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _load();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _load(); // urges happen while the app is away
  }

  Future<void> _load() async {
    try {
      final u = await widget.engine.urges();
      if (mounted) {
        setState(() {
          _u = u;
          _error = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    }
  }

  Future<void> _tag(LastUrge l, String tag) async {
    try {
      await widget.engine.tagUrge(l.id, tag);
    } catch (_) {
      // the next load shows what is stored
    }
    await _load();
  }

  String _hm(DateTime t) =>
      '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';

  Widget _strip(List<int> hours) {
    final peak = hours.fold<int>(0, (a, b) => a > b ? a : b);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      SizedBox(
        key: const Key('urges-strip'),
        height: 44,
        child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
          for (var h = 0; h < 24; h++)
            Expanded(
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 1),
                child: Container(
                  key: Key('urge-bar-$h'),
                  height: peak == 0 ? 2 : 2 + 42 * hours[h] / peak,
                  color: hours[h] == 0 ? Mono.line : (hours[h] == peak ? Mono.white : Mono.mid),
                ),
              ),
            ),
        ]),
      ),
      const SizedBox(height: 4),
      const Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
        Text('0h', style: _dim),
        Text('6', style: _dim),
        Text('12', style: _dim),
        Text('18', style: _dim),
        Text('23', style: _dim),
      ]),
    ]);
  }

  Widget _lastRow(LastUrge l) {
    final what = l.outcome == 'opened' ? 'opened anyway' : 'held';
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('${l.label} ${_hm(l.at)} · $what${l.tag == null ? '' : ' · ${l.tag}'}',
            key: const Key('urges-last'), style: _body),
        if (l.tag == null)
          Wrap(crossAxisAlignment: WrapCrossAlignment.center, children: [
            const Text('why now? ', style: _dim),
            for (final t in urgeTags)
              Padding(
                padding: const EdgeInsets.only(right: 6),
                child: OutlinedButton(
                  key: Key('urge-tag-$t'),
                  style: OutlinedButton.styleFrom(minimumSize: const Size(0, 32), padding: const EdgeInsets.symmetric(horizontal: 10)),
                  onPressed: () => _tag(l, t),
                  child: Text(t, style: const TextStyle(fontSize: 11.5)),
                ),
              ),
          ]),
    ]);
  }

  static const _label = TextStyle(fontSize: 10.5, color: Mono.dim, letterSpacing: 1.5);

  Widget _section(String left, [String right = '']) => Padding(
        padding: const EdgeInsets.only(top: 22, bottom: 10),
        child: Row(children: [
          Text(left, style: _label),
          const Spacer(),
          if (right.isNotEmpty) Text(right, style: _label),
        ]),
      );

  /// Held in white, opened in grey: one glance says how the day went.
  Widget _bar(int held, int total) => SizedBox(
        height: 4,
        child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (held > 0) Expanded(key: const Key('urges-bar-held'), flex: held, child: const ColoredBox(color: Mono.white)),
          if (held > 0 && total > held) const SizedBox(width: 2),
          if (total > held) Expanded(flex: total - held, child: const ColoredBox(color: Mono.dim)),
          if (total == 0) const Expanded(child: ColoredBox(color: Mono.cell)),
        ]),
      );

  Widget _headline(UrgeSummary u) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(crossAxisAlignment: CrossAxisAlignment.baseline, textBaseline: TextBaseline.alphabetic, children: [
          Text('${u.today}',
              key: const Key('urges-today'),
              style: const TextStyle(fontSize: 44, fontWeight: FontWeight.w500, color: Mono.white, letterSpacing: -1.5, height: 1.1)),
          const SizedBox(width: 12),
          Expanded(
            child: Text(u.today == 0 ? 'none yet today' : heldOf(u.todayHeld, u.today),
                key: const Key('urges-held-today'), style: const TextStyle(color: Mono.mid)),
          ),
        ]),
        const SizedBox(height: 10),
        _bar(u.todayHeld, u.today),
      ]);

  /// One line of the week block: name, value, what it is compared with.
  Widget _weekRow(Key key, String name, String value, [String before = '', Key? deltaKey, String delta = '']) => Padding(
        key: key,
        padding: const EdgeInsets.symmetric(vertical: 5),
        child: Row(children: [
          Expanded(child: Text(name)),
          Text(value),
          SizedBox(width: 72, child: Text(before, textAlign: TextAlign.right, style: const TextStyle(color: Mono.dim))),
          SizedBox(width: 52, child: Text(delta, key: deltaKey, textAlign: TextAlign.right, style: const TextStyle(color: Mono.mid))),
        ]),
      );

  /// Closed: one line, so the Focus tab stays short; tapping it opens the numbers.
  Widget _row(UrgeSummary? u) => InkWell(
        key: const Key('urges-row'),
        onTap: () => setState(() => _closed = false),
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 16),
          child: Row(children: [
            const Text('URGES TODAY', style: _label),
            const Spacer(),
            Text(u == null || u.today == 0 ? 'none \u203a' : '${u.today} \u00b7 ${heldOf(u.todayHeld, u.today)} \u203a',
                style: const TextStyle(color: Mono.mid, fontSize: 12)),
          ]),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final u = _u;
    if (_closed) return _row(u);
    final children = <Widget>[_section('URGES TODAY')];
    if (u == null) {
      children.add(Text(_error == null ? 'loading' : 'could not read urges: $_error', key: const Key('urges-state'), style: _body));
    } else if (u.week == 0 && u.today == 0) {
      children.add(const Text(
        'No urges yet. Each time the pause screen comes up for a distracting app is one, '
        'and it is counted here: how often, when, and whether you held.',
        key: Key('urges-empty'),
        style: _body,
      ));
    } else {
      final split = tagSplit(u.tags);
      final hours = u.byHour.length == 24 ? u.byHour : List.filled(24, 0);
      var peak = 0;
      for (var h = 1; h < 24; h++) {
        if (hours[h] > hours[peak]) peak = h;
      }
      children.add(_headline(u));
      if (u.inSession) {
        children.add(Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text('this block: ${u.session} · ${heldOf(u.sessionHeld, u.session)}',
              key: const Key('urges-session'), style: const TextStyle(color: Mono.text, fontSize: 11.5)),
        ));
      }
      children
        ..add(_section('BY HOUR', hours[peak] == 0 ? '' : 'most at ${peak.toString().padLeft(2, '0')}:00'))
        ..add(_strip(hours))
        ..add(_section('THIS WEEK', 'vs the 7 before'))
        ..add(_weekRow(const Key('urges-week'), 'urges', '${u.week}', 'vs ${u.prevWeek}', const Key('urges-trend'), signed(u.week - u.prevWeek)))
        ..add(_weekRow(const Key('urges-week-held'), 'held', '${u.weekHeld} of ${u.week}'));
      if (split.isNotEmpty) {
        children.add(Padding(
          padding: const EdgeInsets.symmetric(vertical: 5),
          child: Row(children: [
            const Expanded(child: Text('why')),
            Text(split, key: const Key('urges-tags'), style: const TextStyle(color: Mono.mid)),
          ]),
        ));
      }
      if (u.insight.isNotEmpty) {
        children.add(Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(u.insight, key: const Key('urges-insight'), style: const TextStyle(color: Mono.text, fontSize: 12, height: 1.5)),
        ));
      }
      if (u.last != null) {
        children
          ..add(_section('LAST'))
          ..add(_lastRow(u.last!));
      }
    }
    if (widget.collapsed) {
      children.add(TextButton(key: const Key('urges-hide'), onPressed: () => setState(() => _closed = true), child: const Text('hide')));
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: children);
  }
}
