/// Chill mode on the Focus tab: for when the phone is meant to be fun. A set time with no pause
/// screen and no nudges on the phone or the laptop. One quiet row.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../engine.dart';
import '../ui/theme.dart';

/// "43 min left", "1 h 12 min left", "done"; rounded up so it never shows 0 while time remains.
String chillLeft(Duration d) {
  if (d <= Duration.zero) return 'done';
  final m = (d.inSeconds + 59) ~/ 60;
  if (m < 60) return '$m min left';
  final h = m ~/ 60, r = m % 60;
  return r == 0 ? '$h h left' : '$h h $r min left';
}

class ChillPanel extends StatefulWidget {
  const ChillPanel({
    super.key,
    required this.engine,
    this.clock = DateTime.now,
    this.hidden = false,
  });
  final Engine engine;
  final DateTime Function() clock;

  /// A focus block is running: chill is not offered.
  final bool hidden;

  @override
  State<ChillPanel> createState() => _ChillPanelState();
}

class _ChillPanelState extends State<ChillPanel> {
  DateTime? _until;
  String? _msg;
  Timer? _tick;

  static const _label = TextStyle(
    fontSize: 10.5,
    color: Mono.dim,
    letterSpacing: 1.5,
  );
  static const _lengths = [(30, '30m'), (60, '1h'), (120, '2h')];

  @override
  void initState() {
    super.initState();
    _load();
    _tick = Timer.periodic(const Duration(seconds: 15), (_) {
      if (mounted) setState(() {});
    });
  }

  @override
  void didUpdateWidget(ChillPanel old) {
    super.didUpdateWidget(old);
    if (old.hidden && !widget.hidden) {
      _load(); // a block ended: the phone may have changed under us
    }
  }

  @override
  void dispose() {
    _tick?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final u = await widget.engine.chill();
      if (mounted) {
        setState(() => _until = u);
      }
    } catch (_) {
      // no chill row state rather than an error on the Focus page
    }
  }

  bool get _on {
    final u = _until;
    return u != null && u.isAfter(widget.clock());
  }

  Future<void> _start(int minutes) async {
    try {
      final u = await widget.engine.chillStart(minutes);
      if (mounted) {
        setState(() {
          _until = u;
          _msg = null;
        });
      }
      unawaited(_tell('chill_start', {'minutes': minutes}));
    } catch (e) {
      if (mounted) {
        setState(() => _msg = 'could not start: $e');
      }
    }
  }

  Future<void> _end() async {
    try {
      final u = await widget.engine.chillStop();
      if (mounted) {
        setState(() {
          _until = u;
          _msg = null;
        });
      }
      unawaited(_tell('chill_stop', const {}));
    } catch (e) {
      if (mounted) {
        setState(() => _msg = 'could not end: $e');
      }
    }
  }

  /// The laptop goes quiet too; if it cannot be told, the phone is still chilling.
  Future<void> _tell(String name, Map<String, Object?> args) async {
    String? msg;
    try {
      final r = await widget.engine.command(name, args);
      if (r.error != null) {
        msg = 'laptop not told (${r.error}): phone only';
      } else if (r.offline) {
        msg = 'laptop offline: phone only';
      }
    } catch (e) {
      msg = 'laptop not told ($e): phone only';
    }
    if (mounted && msg != null) setState(() => _msg = msg);
  }

  @override
  Widget build(BuildContext context) {
    if (widget.hidden) return const SizedBox.shrink();
    final on = _on;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 8),
          child: Row(
            children: [
              const Text('CHILL', style: _label),
              const Spacer(),
              if (on) ...[
                Text(
                  chillLeft(_until!.difference(widget.clock())),
                  key: const Key('chill-left'),
                  style: const TextStyle(color: Mono.mid, fontSize: 12),
                ),
                const SizedBox(width: 12),
                OutlinedButton(
                  key: const Key('chill-end'),
                  onPressed: _end,
                  child: const Text('end'),
                ),
              ] else
                for (final (m, text) in _lengths) ...[
                  if (m != _lengths.first.$1) const SizedBox(width: 8),
                  OutlinedButton(
                    key: Key('chill-$m'),
                    onPressed: () => _start(m),
                    child: Text(text),
                  ),
                ],
            ],
          ),
        ),
        if (on || _msg != null)
          Text(
            _msg ?? 'no pause screen, no nudges',
            key: const Key('chill-note'),
            style: const TextStyle(
              color: Mono.dim,
              fontSize: 11.5,
              height: 1.5,
            ),
          ),
      ],
    );
  }
}
