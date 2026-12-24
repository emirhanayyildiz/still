/// "How did that block feel?": the one-tap question on the "block done" sheet, with one line of
/// counts back, and the BLOCKS FELT row on the Focus page. Kept on the phone only.
library;

import 'package:flutter/material.dart';

import '../block_feel.dart';
import '../engine.dart';
import '../ui/theme.dart';

/// Bumped after each answer, so the Focus row reloads (the sheet also opens over other screens).
final _answered = ValueNotifier<int>(0);

class BlockFeelQuestion extends StatefulWidget {
  const BlockFeelQuestion({super.key, required this.engine, this.session});
  final Engine engine;

  /// The block that just finished.
  final FocusSession? session;

  @override
  State<BlockFeelQuestion> createState() => _BlockFeelQuestionState();
}

class _BlockFeelQuestionState extends State<BlockFeelQuestion> {
  bool _sent = false;
  String? _line;

  /// The planned length, or less when the block was stopped early.
  int? _ran(FocusSession s) {
    final from = s.startedAt, to = s.endsAt;
    if (from == null || to == null) return null;
    final m = to.difference(from).inMinutes;
    return m < s.minutes ? m : s.minutes;
  }

  Future<void> _answer(String level) async {
    if (_sent) return;
    setState(() => _sent = true);
    final s = widget.session;
    final block = s?.startedAt == null ? null : s;
    try {
      await widget.engine.logStress(level,
          mode: block?.mode, minutes: block == null ? null : _ran(block), startedAt: block?.startedAt);
    } catch (_) {
      // nothing saved: offer the buttons again
      if (mounted) setState(() => _sent = false);
      return;
    }
    _answered.value++;
    var line = feelLine(const [], ''); // "logged": also what is said when the history cannot be read
    try {
      line = feelLine(await widget.engine.stressLog(), block?.mode ?? '');
    } catch (_) {
      // saved all the same
    }
    if (mounted) setState(() => _line = line);
  }

  @override
  Widget build(BuildContext context) => Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('how did that block feel?', style: TextStyle(color: Mono.mid, fontSize: 12.5)),
        const SizedBox(height: 10),
        if (!_sent)
          Row(children: [
            for (final l in stressLevels) ...[
              if (l != stressLevels.first) const SizedBox(width: 8),
              Expanded(
                child: OutlinedButton(
                  key: Key('feel-$l'),
                  onPressed: () => _answer(l),
                  style: const ButtonStyle(padding: WidgetStatePropertyAll(EdgeInsets.symmetric(horizontal: 4))),
                  // shrinks rather than breaking "stressed" in two
                  child: FittedBox(fit: BoxFit.scaleDown, child: Text(l, softWrap: false)),
                ),
              ),
            ],
          ])
        else
          SizedBox(
            height: 48,
            child: Align(
              alignment: Alignment.centerLeft,
              child: _line == null
                  ? const SizedBox.shrink()
                  : Text(_line!, key: const Key('feel-line'), style: const TextStyle(color: Mono.white, fontSize: 12.5)),
            ),
          ),
      ]);
}

/// One quiet row, hidden until a block has an answer; a tap opens the plain counts.
class BlocksFeltRow extends StatefulWidget {
  const BlocksFeltRow({super.key, required this.engine, this.clock = DateTime.now});
  final Engine engine;
  final DateTime Function() clock;

  @override
  State<BlocksFeltRow> createState() => _BlocksFeltRowState();
}

class _BlocksFeltRowState extends State<BlocksFeltRow> {
  List<StressEntry> _log = const [];
  bool _open = false;

  static const _label = TextStyle(fontSize: 10.5, color: Mono.dim, letterSpacing: 1.5);

  @override
  void initState() {
    super.initState();
    _answered.addListener(_load);
    _load();
  }

  @override
  void dispose() {
    _answered.removeListener(_load);
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final log = await widget.engine.stressLog();
      if (mounted) setState(() => _log = log);
    } catch (_) {
      // no row rather than an error on the Focus page
    }
  }

  @override
  Widget build(BuildContext context) {
    final headline = feltHeadline(_log);
    if (headline == null) return const SizedBox.shrink();
    if (!_open) {
      return InkWell(
        key: const Key('felt-row'),
        onTap: () => setState(() => _open = true),
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 16),
          child: Row(children: [
            const Text('BLOCKS FELT', style: _label),
            const SizedBox(width: 12),
            // takes the rest, so large system text wraps instead of overflowing
            Expanded(child: Text('$headline \u203a', textAlign: TextAlign.right, style: const TextStyle(color: Mono.mid, fontSize: 12))),
          ]),
        ),
      );
    }
    final night = lastNightQuiet(_log, widget.clock());
    final groups = [
      feltByMode(_log),
      feltByTime(_log),
      feltByQuiet(_log),
      [?night],
    ];
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const Padding(padding: EdgeInsets.only(top: 22), child: Text('BLOCKS FELT', style: _label)),
      for (final group in groups)
        if (group.isNotEmpty) ...[
          const SizedBox(height: 10),
          for (final line in group)
            Padding(padding: const EdgeInsets.symmetric(vertical: 3), child: Text(line, style: const TextStyle(color: Mono.mid, fontSize: 12))),
        ],
      TextButton(key: const Key('felt-hide'), onPressed: () => setState(() => _open = false), child: const Text('hide')),
    ]);
  }
}
