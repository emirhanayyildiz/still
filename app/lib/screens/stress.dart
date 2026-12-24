/// STRESS on the Focus page: one tap logs how it feels, then an optional, skippable cause row that
/// goes away by itself. No score, no streak, no questions. Kept on the phone only.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../engine.dart';
import '../ui/theme.dart';

/// Parked: a tap logged something and showed nothing back, so it made no sense yet. The code and
/// anything already logged stay; the widget is switched off in AndroidManifest.xml.
const bool kStressParked = true;

class StressPanel extends StatefulWidget {
  const StressPanel({super.key, required this.engine});
  final Engine engine;

  @override
  State<StressPanel> createState() => _StressPanelState();
}

class _StressPanelState extends State<StressPanel> {
  static const _dim = TextStyle(fontSize: 11, color: Mono.dim, letterSpacing: 0.4);
  static const _chip = TextStyle(fontSize: 12, color: Mono.mid);

  int? _id;
  String? _level;
  Timer? _gone;

  @override
  void dispose() {
    _gone?.cancel();
    super.dispose();
  }

  void _close() {
    _gone?.cancel();
    if (mounted) setState(() => _id = null);
  }

  Future<void> _log(String level) async {
    try {
      final id = await widget.engine.logStress(level);
      if (!mounted) return;
      _gone?.cancel();
      _gone = Timer(const Duration(seconds: 45), _close);
      setState(() {
        _id = id;
        _level = level;
      });
    } catch (_) {
      // nothing logged; the next tap tries again
    }
  }

  Future<void> _cause(String cause) async {
    final id = _id;
    _close();
    if (id == null) return;
    try {
      await widget.engine.stressCause(id, cause);
    } catch (_) {
      // best effort
    }
  }

  Widget _button(String label, VoidCallback onTap, {Key? key}) => InkWell(
        key: key,
        onTap: onTap,
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
          decoration: BoxDecoration(border: Border.all(color: Mono.border)),
          child: Text(label, style: _chip),
        ),
      );

  @override
  Widget build(BuildContext context) {
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const Text('STRESS NOW?', style: _dim),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 8, children: [
        for (final l in stressLevels) _button(l, () => _log(l), key: Key('stress-$l')),
      ]),
      if (_id != null) ...[
        const SizedBox(height: 12),
        Text('logged: $_level', style: const TextStyle(fontSize: 11.5, color: Mono.mid)),
        const SizedBox(height: 8),
        Wrap(spacing: 8, runSpacing: 8, children: [
          for (final c in stressCauses) _button(c, () => _cause(c)),
          InkWell(
            onTap: _close,
            child: const Padding(padding: EdgeInsets.symmetric(horizontal: 6, vertical: 9), child: Text('skip', style: _dim)),
          ),
        ]),
      ],
    ]);
  }
}
