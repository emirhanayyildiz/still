import 'dart:async';
import 'dart:math';

import 'package:flutter/material.dart';

import '../engine.dart';
import '../format.dart';
import '../snapshot.dart';
import '../ui/theme.dart';
import '../focus_mode.dart';
import 'session.dart';
import 'urges.dart';

/// DESK: a full-screen timer to stand beside the laptop. Keeps the screen on while open, refreshes
/// the snapshot every 2 minutes, and is dim and drifts a few pixels each minute against burn-in.
class DeskScreen extends StatefulWidget {
  const DeskScreen({super.key, required this.engine, this.clock = DateTime.now, this.seed});
  final Engine engine;
  final DateTime Function() clock;

  /// Fixes the drift in tests.
  final int? seed;

  static const refreshEvery = Duration(minutes: 2);
  static const driftEvery = Duration(minutes: 1);

  /// How often the running session is re-read, so the urge count stays current.
  static const sessionEvery = Duration(seconds: 20);
  static const maxDrift = 6.0;

  /// A black full-screen route for it.
  static Route<void> route(Engine engine) => MaterialPageRoute(
        builder: (_) => Scaffold(backgroundColor: Mono.black, body: SafeArea(child: DeskScreen(engine: engine))),
      );

  @override
  State<DeskScreen> createState() => _DeskScreenState();
}

class _DeskScreenState extends State<DeskScreen> {
  FocusSession? _s;
  Snapshot? _snap;
  String? _msg;
  bool _busy = false;
  bool _asking = false;
  bool _reloading = false;
  Offset _drift = Offset.zero;
  Timer? _undoTimer;
  Duration? _undoLeft;
  late final Random _rnd = Random(widget.seed);
  final List<Timer> _timers = [];

  static const _dim = TextStyle(fontSize: 11, color: Mono.dim, letterSpacing: 0.4);
  static const _mid = TextStyle(color: Mono.mid, fontSize: 14, height: 1.5);

  @override
  void initState() {
    super.initState();
    _screen(true);
    _loadSession();
    _loadSnapshot();
    _timers
      ..add(Timer.periodic(const Duration(milliseconds: 250), (_) => _onTick()))
      ..add(Timer.periodic(DeskScreen.refreshEvery, (_) => _refresh()))
      ..add(Timer.periodic(DeskScreen.sessionEvery, (_) {
        if (_s?.phase == SessionPhase.focus || _s?.phase == SessionPhase.paused) _loadSession();
      }))
      ..add(Timer.periodic(DeskScreen.driftEvery, (_) {
        if (!mounted) return;
        double d() => (_rnd.nextDouble() * 2 - 1) * DeskScreen.maxDrift;
        setState(() => _drift = Offset(d(), d()));
      }));
  }

  @override
  void dispose() {
    for (final t in _timers) {
      t.cancel();
    }
    _undoTimer?.cancel();
    _screen(false);
    super.dispose();
  }

  void _screen(bool on) {
    widget.engine.keepScreenOn(on).catchError((_) {});
  }

  Future<void> _loadSession() async {
    try {
      final s = await widget.engine.session();
      if (!mounted) return;
      setState(() => _s = s);
      if (s.needsNote && s.phase != SessionPhase.focus && s.phase != SessionPhase.paused) _ask();
    } catch (_) {
      // keep the last one
    }
  }

  Future<void> _loadSnapshot() async {
    try {
      final s = await widget.engine.snapshot();
      if (mounted) setState(() => _snap = s ?? _snap);
    } catch (_) {
      // an unreadable snapshot just leaves the laptop lines out
    }
  }

  Future<void> _refresh() async {
    try {
      await widget.engine.refresh();
    } catch (_) {
      // offline: the cached snapshot stays
    }
    await _loadSnapshot();
  }

  void _onTick() {
    if (!mounted) return;
    final s = _s;
    if (s != null && s.phase != SessionPhase.idle && s.phase != SessionPhase.paused && s.left(widget.clock()) == Duration.zero && !_reloading) {
      _reloading = true;
      _loadSession().whenComplete(() => _reloading = false);
    }
    setState(() {});
  }

  Future<void> _ask() async {
    if (_asking) return;
    _asking = true;
    await Future<void>.delayed(Duration.zero);
    if (!mounted) return;
    final s = await askNextStep(context, widget.engine, session: _s);
    _asking = false;
    if (s != null && mounted) setState(() => _s = s);
  }

  Future<void> _start(int minutes) async {
    setState(() => _busy = true);
    try {
      // DESK starts with the mode and goal last used on the phone
      final last = focusModeById(_s?.lastMode ?? defaultModeId);
      final s = await widget.engine.sessionStart(minutes,
          strict: last.strict, mode: last.id, goal: _s?.modeGoals[last.id] ?? '');
      if (mounted) setState(() => _s = s);
      unawaited(tellLaptop(widget.engine, 'focus_start', {'minutes': minutes}).then(_say));
    } catch (e) {
      if (mounted) setState(() => _msg = 'could not start: $e');
    }
    if (mounted) setState(() => _busy = false);
  }

  void _say(String? msg) {
    if (mounted && msg != null) setState(() => _msg = msg);
  }

  Future<void> _act(Future<FocusSession> Function() call, String failed) async {
    try {
      final s = await call();
      if (mounted) setState(() => _s = s);
    } catch (e) {
      if (mounted) setState(() => _msg = '$failed: $e');
    }
  }

  /// Ends the block on the phone at once; the laptop is told afterwards. Offers a 5 s undo.
  Future<void> _stop() async {
    final before = _s;
    if (before == null) return;
    final left = before.left(widget.clock());
    await _act(() => stopSession(widget.engine), 'could not stop');
    if (!mounted) return;
    if (endsABlock(before) && left > Duration.zero) {
      _undoTimer?.cancel();
      setState(() {
        _undoLeft = left;
        _msg = 'telling the laptop';
      });
      _undoTimer = Timer(undoFor, () {
        if (mounted) setState(() => _undoLeft = null);
      });
      unawaited(laptopAfterStop(widget.engine, before).then(_say));
    }
  }

  Future<void> _undo() async {
    final left = _undoLeft;
    if (left == null) return;
    _undoTimer?.cancel();
    setState(() => _undoLeft = null);
    try {
      final (s, msg) = await undoStop(widget.engine, left);
      if (mounted) {
        setState(() {
          _s = s;
          _msg = msg;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _msg = 'could not undo: $e');
    }
  }

  Future<void> _pause() async {
    await _act(widget.engine.sessionPause, 'could not pause');
    if (mounted) setState(() => _msg = 'laptop still focusing');
  }

  Future<void> _resume() async {
    await _act(widget.engine.sessionResume, 'could not resume');
    if (mounted) setState(() => _msg = null);
  }

  Widget _big(String key, String label, VoidCallback onTap, {bool filled = false}) {
    final size = const WidgetStatePropertyAll(Size(132, 64));
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 6),
      child: filled
          ? FilledButton(key: Key(key), style: ButtonStyle(minimumSize: size), onPressed: onTap, child: Text(label))
          : OutlinedButton(key: Key(key), style: ButtonStyle(minimumSize: size), onPressed: onTap, child: Text(label)),
    );
  }

  int? _productiveToday(Snapshot? s) => s?.work?.productiveTodayS ?? s?.today.productiveS;

  @override
  Widget build(BuildContext context) {
    final now = widget.clock();
    final s = _s;
    final snap = _snap;
    const huge = TextStyle(fontSize: 88, fontWeight: FontWeight.w500, color: Mono.mid, letterSpacing: -4, height: 1);
    final main = <Widget>[];
    if (s == null) {
      main.add(const Text('…', style: huge));
    } else if (s.phase == SessionPhase.idle) {
      if (snap?.focus != null && snap!.focus!.active && snap.focus!.until.isAfter(now)) {
        main.add(Text(clockText(snap.focus!.until.difference(now)), key: const Key('desk-laptop-left'), style: huge));
        main.add(const Text('laptop focus', style: _mid));
        main.add(const SizedBox(height: 20));
      }
      main.add(Row(mainAxisSize: MainAxisSize.min, children: [
        for (final m in sessionLengths)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 4),
            child: OutlinedButton(
              key: Key('desk-$m'),
              style: ButtonStyle(
                side: WidgetStatePropertyAll(BorderSide(color: m == defaultMinutes ? Mono.mid : Mono.border)),
                foregroundColor: WidgetStatePropertyAll(m == defaultMinutes ? Mono.text : Mono.mid),
                minimumSize: const WidgetStatePropertyAll(Size(84, 64)),
              ),
              onPressed: _busy ? null : () => _start(m),
              child: Text('$m'),
            ),
          ),
      ]));
      main.add(const SizedBox(height: 8));
      main.add(const Text('minutes of focus', style: _dim));
    } else {
      main.add(Text(clockText(s.left(now)), key: const Key('desk-left'), style: huge));
      main.add(SizedBox(width: 260, child: SessionProgress(s.progress(now), key: const Key('desk-progress'))));
      if (s.phase == SessionPhase.focus || s.phase == SessionPhase.paused) {
        main.add(Padding(
          padding: const EdgeInsets.symmetric(horizontal: 24),
          child: Text(modeTag(s.mode, s.goal), key: const Key('desk-mode'), maxLines: 2, textAlign: TextAlign.center, style: _mid),
        ));
      }
      main.add(Text(
        switch (s.phase) {
          SessionPhase.focus => 'focus',
          SessionPhase.paused => 'paused · laptop still focusing',
          _ => 'break · ${s.suggestion ?? 'away from the phone'}',
        },
        key: const Key('desk-phase'),
        textAlign: TextAlign.center,
        style: _mid,
      ));
      if (s.phase == SessionPhase.paused && s.pausedAt != null) {
        main.add(Text('ends in ${clockText(s.pausedAt!.add(pauseLimit).difference(now))} if paused',
            key: const Key('desk-pause-limit'), style: _dim));
      }
      if (s.phase != SessionPhase.idle) {
        main.add(const SizedBox(height: 18));
        main.add(Row(mainAxisSize: MainAxisSize.min, children: [
          if (s.phase == SessionPhase.focus) _big('desk-pause', 'pause', _pause),
          if (s.phase == SessionPhase.paused) _big('desk-resume', 'resume', _resume, filled: true),
          _big('desk-stop', s.phase == SessionPhase.rest ? 'end break' : 'stop', _stop),
        ]));
      }
    }
    if (_undoLeft != null) main.add(UndoRow(onUndo: _undo));
    final productive = _productiveToday(snap);
    final lines = <(String, String)>[
      if (productive != null) ('desk-productive', 'productive today ${duration(productive)}'),
      if (snap?.now != null && snap!.now!.label.isNotEmpty) ('desk-now', 'laptop: ${snap.now!.label}'),
      if (s != null && s.phase == SessionPhase.focus) ('desk-urges', blockUrges(s)),
      if (s?.nextStep != null) ('desk-next-step', 'next step: ${s!.nextStep}'),
      if (_msg != null) ('desk-msg', _msg!),
    ];
    return ColoredBox(
      color: Mono.black,
      child: Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(8, 8, 24, 0),
          child: Row(children: [
            TextButton(key: const Key('desk-back'), onPressed: () => Navigator.of(context).maybePop(), child: const Text('‹ back')),
            const Spacer(),
            const Text('❯ desk', style: _dim),
          ]),
        ),
        Expanded(
          child: Transform.translate(
            offset: _drift,
            child: Center(
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 24),
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                  ...main,
                  const SizedBox(height: 36),
                  for (final (key, text) in lines)
                    Padding(
                      padding: const EdgeInsets.only(top: 6),
                      child: Text(text, key: Key(key), maxLines: 2, textAlign: TextAlign.center,
                          overflow: TextOverflow.ellipsis, style: const TextStyle(color: Mono.dim, fontSize: 13)),
                    ),
                ]),
              ),
            ),
          ),
        ),
      ]),
    );
  }
}
