import 'package:flutter/material.dart';

import '../format.dart';
import '../snapshot.dart';
import 'bits.dart';
import 'decrypt_text.dart';
import 'motion.dart';
import 'theme.dart';

/// One app on Today: name, device and time, a bar of squares, and details when [open].
class AppRow extends StatefulWidget {
  const AppRow({
    super.key,
    required this.item,
    required this.max,
    required this.totalS,
    this.lead = false,
    this.delay = Duration.zero,
    this.open = false,
    this.onTap,
  });

  final TopItem item;
  final int max, totalS;
  final bool lead, open;
  final Duration delay;
  final VoidCallback? onTap;

  @override
  State<AppRow> createState() => _AppRowState();
}

class _AppRowState extends State<AppRow> with SingleTickerProviderStateMixin {
  AnimationController? _in;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!motionOn(context)) {
      _in?.dispose();
      _in = null;
    } else {
      _in ??= AnimationController(vsync: this, duration: widget.delay + const Duration(milliseconds: 500))
        ..addListener(() => setState(() {}))
        ..forward();
    }
  }

  @override
  void dispose() {
    _in?.dispose();
    super.dispose();
  }

  double get _shown {
    final c = _in;
    if (c == null) return 1;
    final total = c.duration!.inMicroseconds;
    final start = widget.delay.inMicroseconds / total;
    if (c.value <= start) return 0;
    return kEase.transform(((c.value - start) / (1 - start)).clamp(0.0, 1.0));
  }

  @override
  Widget build(BuildContext context) {
    final it = widget.item;
    final pct = widget.totalS <= 0 ? 0 : (it.seconds * 100 / widget.totalS).round();
    final shown = _shown;
    final motion = motionOn(context);
    return Opacity(
      opacity: shown,
      child: Transform.translate(
        offset: Offset(0, 6 * (1 - shown)),
        child: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTap: widget.onTap,
          child: Container(
            padding: const EdgeInsets.symmetric(vertical: 9),
            decoration: const BoxDecoration(border: Border(bottom: BorderSide(color: Mono.line))),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                AnimatedRotation(
                  turns: widget.open ? 0.25 : 0,
                  duration: motion ? const Duration(milliseconds: 300) : Duration.zero,
                  curve: kEase,
                  child: Text('›', style: TextStyle(color: widget.open ? Mono.white : Mono.dim)),
                ),
                const SizedBox(width: 6),
                Expanded(
                  child: Row(children: [
                    Flexible(child: Twitch(child: DecryptText(it.label, delay: widget.delay, duration: const Duration(milliseconds: 380)))),
                    const SizedBox(width: 6),
                    Text(it.device, style: const TextStyle(color: Mono.dim, fontSize: 11)),
                  ]),
                ),
                const SizedBox(width: 8),
                Twitch(
                  child: DecryptText(duration(it.seconds),
                      delay: widget.delay + const Duration(milliseconds: 80),
                      duration: const Duration(milliseconds: 420),
                      style: const TextStyle(color: Mono.mid, fontFeatures: [FontFeature.tabularFigures()])),
                ),
              ]),
              const SizedBox(height: 6),
              CellBar(
                lit: litCells(it.seconds, widget.max, 28),
                bright: widget.lead,
                delay: widget.delay + const Duration(milliseconds: 120),
              ),
              if (motion)
                AnimatedSize(
                  duration: const Duration(milliseconds: 450),
                  curve: kEase,
                  alignment: Alignment.topLeft,
                  child: widget.open ? _details(it, pct) : const SizedBox(width: double.infinity),
                )
              else if (widget.open)
                _details(it, pct),
            ]),
          ),
        ),
      ),
    );
  }

  static const _small = TextStyle(fontSize: 11, color: Mono.mid, height: 1.75);

  Widget _details(TopItem it, int pct) => Padding(
        padding: const EdgeInsets.only(top: 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          DecryptText(it.category, style: _small, delay: const Duration(milliseconds: 120)),
          if (it.opens != null)
            DecryptText('opened ${it.opens}× · longest ${duration(it.longestS ?? 0)}',
                style: _small, delay: const Duration(milliseconds: 160)),
          DecryptText('$pct% of today', style: _small, delay: const Duration(milliseconds: 200)),
        ]),
      );
}
