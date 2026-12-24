import 'dart:math';

import 'package:flutter/widgets.dart';

import 'motion.dart';

const _glyphs = r'!<>-_\/[]{}=+*^?#01x';

/// Text that arrives scrambled and locks into place left to right.
///
/// Spaces stay spaces, so the length never changes. A new [text] restarts towards the new
/// text. With motion off (Android "Remove animations") it shows the final text at once.
class DecryptText extends StatefulWidget {
  const DecryptText(
    this.text, {
    super.key,
    this.style,
    this.delay = Duration.zero,
    this.duration = const Duration(milliseconds: 520),
    this.maxLines = 1,
    this.overflow = TextOverflow.ellipsis,
    this.textAlign,
  });

  final String text;
  final TextStyle? style;
  final Duration delay, duration;
  final int maxLines;
  final TextOverflow overflow;
  final TextAlign? textAlign;

  @override
  State<DecryptText> createState() => _DecryptTextState();
}

class _DecryptTextState extends State<DecryptText> with SingleTickerProviderStateMixin {
  static final _rnd = Random();
  AnimationController? _c;

  Duration get _total => widget.delay + widget.duration;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!motionOn(context)) {
      _c?.dispose();
      _c = null;
    } else if (_c == null) {
      _c = AnimationController(vsync: this, duration: _total)..addListener(() => setState(() {}));
      _c!.forward();
    }
  }

  @override
  void didUpdateWidget(DecryptText old) {
    super.didUpdateWidget(old);
    final c = _c;
    if (c != null && (old.text != widget.text || old.delay != widget.delay || old.duration != widget.duration)) {
      c.duration = _total;
      c.forward(from: 0);
    }
  }

  @override
  void dispose() {
    _c?.dispose();
    super.dispose();
  }

  String _scramble(String s) {
    final b = StringBuffer();
    for (final ch in s.runes) {
      b.write(ch == 0x20 || ch == 0x0A ? String.fromCharCode(ch) : _glyphs[_rnd.nextInt(_glyphs.length)]);
    }
    return b.toString();
  }

  String _shown() {
    final c = _c;
    final t = widget.text;
    if (c == null || c.isCompleted) return t;
    final totalUs = _total.inMicroseconds;
    final elapsedUs = c.value * totalUs;
    final delayUs = widget.delay.inMicroseconds;
    if (elapsedUs < delayUs) return _scramble(t);
    final durUs = widget.duration.inMicroseconds;
    final p = durUs == 0 ? 1.0 : ((elapsedUs - delayUs) / durUs).clamp(0.0, 1.0);
    final chars = t.characters.toList();
    final k = (p * chars.length).floor();
    return chars.take(k).join() + _scramble(chars.skip(k).join());
  }

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: widget.text,
      excludeSemantics: true,
      child: Text(
        _shown(),
        style: widget.style,
        maxLines: widget.maxLines,
        overflow: widget.overflow,
        textAlign: widget.textAlign,
        softWrap: widget.maxLines > 1,
      ),
    );
  }
}
