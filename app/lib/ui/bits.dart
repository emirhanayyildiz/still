import 'dart:async';
import 'dart:math';

import 'package:flutter/widgets.dart';

import 'motion.dart';
import 'theme.dart';

/// How many of [cells] squares to light for [value] out of [max]: at least one for any use.
int litCells(int value, int max, int cells) {
  if (value <= 0 || max <= 0) return 0;
  return (value / max * cells).round().clamp(1, cells);
}

/// Day meter segments: [segments] = a [dayS] waking day; laptop first, phone gets what is left.
/// What a full [DayMeter] stands for: a 16-hour waking day.
const meterDayS = 16 * 3600;

({int laptop, int phone}) meterSegments(int laptopS, int phoneS, {int segments = 40, int dayS = meterDayS}) {
  final laptop = (laptopS / dayS * segments).round().clamp(0, segments);
  final phone = (phoneS / dayS * segments).round().clamp(0, segments - laptop);
  return (laptop: laptop, phone: phone);
}

/// Shared "light things up one by one" clock: how many steps are on at the current frame.
mixin _Stepper<T extends StatefulWidget> on State<T>, SingleTickerProviderStateMixin<T> {
  AnimationController? _c;
  Duration get stepDelay;
  Duration get step;
  int get steps;

  int get on {
    final c = _c;
    if (c == null || c.isCompleted) return steps;
    final us = c.value * c.duration!.inMicroseconds - stepDelay.inMicroseconds;
    if (us < 0) return 0;
    return min(steps, us ~/ step.inMicroseconds + 1);
  }

  void restart() {
    final c = _c;
    if (c == null) return;
    c.duration = stepDelay + step * (steps + 1);
    c.forward(from: 0);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!motionOn(context)) {
      _c?.dispose();
      _c = null;
    } else if (_c == null) {
      _c = AnimationController(vsync: this, duration: stepDelay + step * (steps + 1))..addListener(() => setState(() {}));
      _c!.forward();
    }
  }

  @override
  void dispose() {
    _c?.dispose();
    super.dispose();
  }
}

Widget _square(double w, double h, Color c) => SizedBox(width: w, height: h, child: ColoredBox(color: c));

/// A row of small squares; [lit] of them turn on one by one, 22 ms apart.
class CellBar extends StatefulWidget {
  const CellBar({super.key, required this.lit, this.cells = 28, this.bright = false, this.delay = Duration.zero});
  final int lit, cells;
  final bool bright;
  final Duration delay;

  @override
  State<CellBar> createState() => _CellBarState();
}

class _CellBarState extends State<CellBar> with SingleTickerProviderStateMixin, _Stepper {
  @override
  Duration get stepDelay => widget.delay;
  @override
  Duration get step => const Duration(milliseconds: 22);
  @override
  int get steps => widget.lit;

  @override
  void didUpdateWidget(CellBar old) {
    super.didUpdateWidget(old);
    if (old.lit != widget.lit) restart();
  }

  @override
  Widget build(BuildContext context) {
    final n = on;
    final litColor = widget.bright ? Mono.white : const Color(0xFFCFCFD2);
    return Row(children: [
      for (var i = 0; i < widget.cells; i++) ...[
        if (i > 0) const SizedBox(width: 2),
        _square(6, 6, i < n ? litColor : Mono.cell),
      ],
    ]);
  }
}

/// 40 thin segments = a 16 h waking day: grey for laptop, white for phone, filling 18 ms apart.
class DayMeter extends StatefulWidget {
  const DayMeter({super.key, required this.laptopS, required this.phoneS, this.aColor = Mono.mid, this.bColor = Mono.white,
      this.markS});
  final int laptopS, phoneS;

  /// A line across the meter at this many seconds (the daily distracting line); first part fills up to it.
  final int? markS;

  /// Colours of the first (laptop) and second (phone) part; reused for distracting / productive.
  final Color aColor, bColor;

  @override
  State<DayMeter> createState() => _DayMeterState();
}

class _DayMeterState extends State<DayMeter> with SingleTickerProviderStateMixin, _Stepper {
  static const _segments = 40;
  @override
  Duration get stepDelay => const Duration(milliseconds: 200);
  @override
  Duration get step => const Duration(milliseconds: 18);
  @override
  int get steps => _segments;

  @override
  void didUpdateWidget(DayMeter old) {
    super.didUpdateWidget(old);
    if (old.laptopS != widget.laptopS || old.phoneS != widget.phoneS) restart();
  }

  @override
  Widget build(BuildContext context) {
    final s = meterSegments(widget.laptopS, widget.phoneS, segments: _segments);
    final n = on;
    final bar = SizedBox(
      height: 4,
      child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        for (var i = 0; i < _segments; i++) ...[
          if (i > 0) const SizedBox(width: 2),
          Expanded(
            child: ColoredBox(
              color: i >= n
                  ? Mono.cell
                  : i < s.laptop
                      ? widget.aColor
                      : i < s.laptop + s.phone
                          ? widget.bColor
                          : Mono.cell,
            ),
          ),
        ],
      ]),
    );
    final mark = widget.markS;
    if (mark == null) return bar;
    final at = (mark / meterDayS).clamp(0.0, 1.0);
    return LayoutBuilder(
      builder: (context, box) => Stack(clipBehavior: Clip.none, children: [
        bar,
        Positioned(
          key: const Key('limit-mark'),
          left: (box.maxWidth * at - 1).clamp(0.0, box.maxWidth - 2),
          top: -4,
          child: const SizedBox(width: 2, height: 12, child: ColoredBox(color: Mono.white)),
        ),
      ]),
    );
  }
}

/// `⠋⠙⠹…` turning every 80 ms, then the label; a still `⠿` with motion off.
/// A timer turns it, so the screen redraws 12 times a second instead of at the display's rate.
class BrailleSpinner extends StatefulWidget {
  const BrailleSpinner({super.key, this.label = '', this.style});
  final String label;
  final TextStyle? style;

  @override
  State<BrailleSpinner> createState() => _BrailleSpinnerState();
}

class _BrailleSpinnerState extends State<BrailleSpinner> {
  static const _frames = '⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏';
  Timer? _timer;
  int _i = 0;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!motionOn(context)) {
      _timer?.cancel();
      _timer = null;
    } else {
      _timer ??= Timer.periodic(const Duration(milliseconds: 80), (_) => setState(() => _i = (_i + 1) % _frames.length));
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final f = _timer == null ? '⠿' : _frames[_i];
    return Text(widget.label.isEmpty ? f : '$f ${widget.label}', style: widget.style);
  }
}

/// A white block cursor blinking every 1.05 s; always on with motion off.
/// A timer flips it, so the screen redraws twice a second instead of every frame.
class BlinkCursor extends StatefulWidget {
  const BlinkCursor({super.key});

  @override
  State<BlinkCursor> createState() => _BlinkCursorState();
}

class _BlinkCursorState extends State<BlinkCursor> {
  Timer? _timer;
  bool _visible = true;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!motionOn(context)) {
      _timer?.cancel();
      _timer = null;
      _visible = true;
    } else {
      _timer ??= Timer.periodic(const Duration(milliseconds: 1050), (_) => setState(() => _visible = !_visible));
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => _square(7, 12, _visible ? Mono.white : Mono.black);
}

/// Every 2.6 s one random [Twitch] below this scope jumps sideways for 120 ms.
class TwitchScope extends StatefulWidget {
  const TwitchScope({super.key, required this.child});
  final Widget child;

  @override
  State<TwitchScope> createState() => _TwitchScopeState();
}

class _TwitchScopeState extends State<TwitchScope> {
  final _members = <_TwitchState>{};
  final _rnd = Random();
  Timer? _timer;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!motionOn(context)) {
      _timer?.cancel();
      _timer = null;
    } else {
      _timer ??= Timer.periodic(const Duration(milliseconds: 2600), (_) {
        if (_members.isEmpty) return;
        _members.elementAt(_rnd.nextInt(_members.length)).kick();
      });
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => _TwitchRegistry(this, child: widget.child);
}

class _TwitchRegistry extends InheritedWidget {
  const _TwitchRegistry(this.scope, {required super.child});
  final _TwitchScopeState scope;

  @override
  bool updateShouldNotify(_TwitchRegistry old) => scope != old.scope;
}

class Twitch extends StatefulWidget {
  const Twitch({super.key, required this.child});
  final Widget child;

  @override
  State<Twitch> createState() => _TwitchState();
}

class _TwitchState extends State<Twitch> with SingleTickerProviderStateMixin {
  late final _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 120))
    ..addListener(() => setState(() {}));
  _TwitchScopeState? _scope;

  void kick() {
    if (mounted) _c.forward(from: 0);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final s = context.dependOnInheritedWidgetOfExactType<_TwitchRegistry>()?.scope;
    if (s != _scope) {
      _scope?._members.remove(this);
      _scope = s?.._members.add(this);
    }
  }

  @override
  void dispose() {
    _scope?._members.remove(this);
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    // The same widgets at rest and in motion: returning the bare child at rest changed the tree's
    // shape, which rebuilt the row from scratch and replayed its intro animation on every twitch.
    final moving = _c.isAnimating;
    final t = _c.value;
    final dx = !moving ? 0.0 : (t < 0.5 ? -4 + 14 * t : 3 - 6 * (t - 0.5));
    return Opacity(
      opacity: moving ? 0.5 + 0.5 * t : 1,
      child: Transform.translate(offset: Offset(dx, 0), child: widget.child),
    );
  }
}
