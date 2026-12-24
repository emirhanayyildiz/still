import 'package:flutter/material.dart';

import 'focus.dart' show FocusLine;

import '../engine.dart';
import '../format.dart';
import '../ui/bits.dart';
import '../ui/decrypt_text.dart';
import '../ui/theme.dart';

/// How a Status row reads: fine, a quiet laptop (off or unused; nothing for the phone to fix), or a problem.
enum RowState { ok, quiet, bad }

/// What the engine last did, each row fine or a problem. The laptop's own rows (confirmed, data)
/// are only quiet while this phone's uploads reach the relay: a laptop that is off is not an error.
class StatusScreen extends StatefulWidget {
  const StatusScreen({super.key, required this.engine, this.onOpenSetup, this.onOpenFocus});
  final Engine engine;
  final VoidCallback? onOpenSetup;

  /// Pause screen and grey hours settings.
  final VoidCallback? onOpenFocus;

  @override
  State<StatusScreen> createState() => _StatusScreenState();
}

class _StatusScreenState extends State<StatusScreen> {
  EngineStatus? _s;
  String? _engineError;
  bool _syncing = false;

  @override
  void initState() {
    super.initState();
    _run(widget.engine.status);
  }

  Future<void> _syncNow() async {
    setState(() => _syncing = true);
    await _run(widget.engine.syncNow);
  }

  /// A failing engine call is shown, never left spinning.
  Future<void> _run(Future<EngineStatus> Function() call) async {
    EngineStatus? s;
    String? error;
    try {
      s = await call();
    } catch (e) {
      error = '$e';
    }
    if (!mounted) return;
    setState(() {
      _s = s ?? _s ?? const EngineStatus();
      _engineError = error;
      _syncing = false;
    });
  }

  static bool _within(DateTime? t, Duration d, DateTime now) => t != null && now.difference(t) <= d;

  static const _dim = TextStyle(fontSize: 11, color: Mono.dim, letterSpacing: 0.4);

  Widget _row(int i, String key, String title, String value, RowState state) {
    final ok = state != RowState.bad;
    final quiet = state == RowState.quiet;
    final fg = quiet ? Mono.mid : ok ? Mono.text : Mono.black;
    return Container(
      key: Key(key),
      color: ok ? Mono.black : Mono.white,
      padding: EdgeInsets.symmetric(vertical: 11, horizontal: ok ? 0 : 8),
      child: Row(children: [
        Icon(quiet ? Icons.bedtime_outlined : ok ? Icons.check_circle : Icons.error,
            size: 12, color: quiet ? Mono.mid : ok ? Mono.white : Mono.black),
        const SizedBox(width: 10),
        Expanded(
          child: DecryptText(title,
              delay: Duration(milliseconds: 200 + i * 90), style: TextStyle(color: ok ? Mono.mid : Mono.black)),
        ),
        const SizedBox(width: 8),
        Flexible(
          child: DecryptText(value,
              delay: Duration(milliseconds: 300 + i * 90), textAlign: TextAlign.right, style: TextStyle(color: fg)),
        ),
      ]),
    );
  }

  Widget _note(String title, String text) => Container(
        margin: const EdgeInsets.only(top: 14),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(border: Border.all(color: Mono.cell)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(title, style: const TextStyle(color: Mono.white)),
          const SizedBox(height: 4),
          DecryptText(text, maxLines: 6, style: const TextStyle(color: Mono.mid, fontSize: 11.5, height: 1.6)),
        ]),
      );

  @override
  Widget build(BuildContext context) {
    final s = _s;
    if (s == null) {
      return const Center(child: BrailleSpinner(label: 'loading', style: TextStyle(color: Mono.mid)));
    }
    final now = DateTime.now();
    const day = Duration(hours: 24);
    final uploadOk = s.buffered == 0 || _within(s.lastUpload, day, now);
    // the phone's side works, so a silent laptop is just off or unused
    final laptopSide = s.relayOk && uploadOk ? RowState.quiet : RowState.bad;
    RowState phone(bool ok) => ok ? RowState.ok : RowState.bad;
    RowState laptop(bool ok) => ok ? RowState.ok : laptopSide;
    final rows = <(String, String, String, RowState)>[
      ('status-collected', 'last collected', ago(s.lastCollected, now), phone(s.usageAccess && _within(s.lastCollected, day, now))),
      ('status-upload', 'last upload', ago(s.lastUpload, now), phone(uploadOk)),
      ('status-ack', 'laptop confirmed', s.lastAck == null ? 'never' : 'up to #${s.lastAckSeq}, ${ago(s.lastAck, now)}',
          laptop(s.buffered == 0 || _within(s.lastAck, day, now))),
      ('status-buffered', 'waiting on phone', '${s.buffered} events', phone(s.buffered == 0 || s.relayOk)),
      ('status-snapshot', 'laptop data', ago(s.snapshotAt, now), laptop(_within(s.snapshotAt, const Duration(hours: 48), now))),
      ('status-relay', 'relay reachable', s.relayOk ? 'yes' : 'no', phone(s.relayOk)),
    ];
    final bad = rows.where((r) => r.$4 == RowState.bad).length;
    final quiet = rows.where((r) => r.$4 == RowState.quiet).length;
    const bigStyle = TextStyle(fontSize: 34, fontWeight: FontWeight.w500, color: Mono.white, letterSpacing: -1.2, height: 1.2);
    return TwitchScope(
      child: ListView(
        padding: const EdgeInsets.fromLTRB(24, 20, 24, 32),
        children: [
          const Row(children: [Text('❯ status', style: _dim)]),
          const SizedBox(height: 26),
          _syncing
              ? const BrailleSpinner(label: 'syncing', style: bigStyle)
              : Twitch(
                  child: DecryptText(
                      bad > 0 ? '$bad problem${bad == 1 ? '' : 's'}' : quiet > 0 ? 'phone synced' : 'all good',
                      duration: const Duration(milliseconds: 700), style: bigStyle),
                ),
          const SizedBox(height: 2),
          DecryptText(bad == 0 && quiet > 0 ? 'laptop quiet · it catches up when it is back' : 'phone ↔ relay ↔ laptop',
              delay: const Duration(milliseconds: 150), style: const TextStyle(color: Mono.mid)),
          const SizedBox(height: 22),
          for (var i = 0; i < rows.length; i++)
            DecoratedBox(
              decoration: const BoxDecoration(border: Border(bottom: BorderSide(color: Mono.line))),
              child: _row(i, rows[i].$1, rows[i].$2, rows[i].$3, rows[i].$4),
            ),
          if (_engineError != null) _note('The sync engine failed', _engineError!),
          if (s.lastError != null) _note('Last error', s.lastError!),
          if (widget.onOpenFocus != null) FocusLine(engine: widget.engine, onTap: widget.onOpenFocus!),
          const SizedBox(height: 22),
          Row(children: [
            Expanded(child: FilledButton(onPressed: _syncing ? null : _syncNow, child: const Text('Sync now'))),
            if (widget.onOpenSetup != null) ...[
              const SizedBox(width: 12),
              OutlinedButton(onPressed: widget.onOpenSetup, child: const Text('Setup')),
            ],
          ]),
        ],
      ),
    );
  }
}
