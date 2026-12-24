/// The phone's focus session: start buttons, the running block or break, and the end-of-session
/// "next step" question. Shared by the Focus page and DESK.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../engine.dart';
import '../focus_mode.dart';
import '../ui/theme.dart';
import 'block_feel.dart';
import 'urges.dart';

/// The block lengths offered; [defaultMinutes] is highlighted (design: "Evidence-based defaults").
const sessionLengths = [25, 50, 90];
const defaultMinutes = 50;

/// "23:41", or "1:05:00" from an hour up.
String clockText(Duration d) {
  // rounded up, so the last second shows 00:01 and the display never runs ahead of the clock
  final s = d.inMilliseconds <= 0 ? 0 : (d.inMilliseconds + 999) ~/ 1000;
  String two(int n) => n.toString().padLeft(2, '0');
  final h = s ~/ 3600, m = (s % 3600) ~/ 60, sec = s % 60;
  return h > 0 ? '$h:${two(m)}:${two(sec)}' : '${two(m)}:${two(sec)}';
}

/// Sends focus_start / focus_stop and says how it went. The session itself never waits for it.
Future<String> tellLaptop(Engine engine, String name, [Map<String, Object?> args = const {}]) async {
  try {
    final r = await engine.command(name, args);
    if (r.error != null) return 'laptop not told (${r.error}): phone only';
    if (r.offline) return 'laptop offline: phone only';
    return name == 'focus_start' ? 'laptop is focusing too' : 'laptop session stopped too';
  } catch (e) {
    return 'laptop not told ($e): phone only';
  }
}

/// A paused block ends by itself after this long (the phone side enforces it).
const pauseLimit = Duration(minutes: 15);

/// How long "undo" stays on screen after a stop.
const undoFor = Duration(seconds: 5);

/// Whether this stop ends a running block (so the laptop is told, and undo is offered).
bool endsABlock(FocusSession before) => before.phase == SessionPhase.focus || before.phase == SessionPhase.paused;

/// Stops the block or ends the break on the phone, at once. The laptop is told separately by
/// [laptopAfterStop], in the background, so a slow or absent laptop never holds the button.
Future<FocusSession> stopSession(Engine engine) => engine.sessionStop();

/// The laptop's side of a stop; null when there is nothing to tell (a break ended).
Future<String?> laptopAfterStop(Engine engine, FocusSession before) async =>
    endsABlock(before) ? tellLaptop(engine, 'focus_stop') : null;

/// Takes back a stop and restarts the laptop's block with the time that was left.
Future<(FocusSession, String)> undoStop(Engine engine, Duration left) async {
  final s = await engine.sessionUndo(left);
  final mins = ((left.inSeconds + 59) ~/ 60).clamp(1, 180);
  return (s, await tellLaptop(engine, 'focus_start', {'minutes': mins}));
}

/// A thin bar for how much of the block is behind you.
class SessionProgress extends StatelessWidget {
  const SessionProgress(this.value, {super.key});
  final double value;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: LinearProgressIndicator(
          value: value,
          minHeight: 2,
          backgroundColor: Mono.line,
          color: Mono.mid,
        ),
      );
}

/// "stopped · undo", shown for [undoFor] after a stop.
class UndoRow extends StatelessWidget {
  const UndoRow({super.key, required this.onUndo});
  final VoidCallback onUndo;

  @override
  Widget build(BuildContext context) => Row(mainAxisSize: MainAxisSize.min, children: [
        const Text('stopped', style: TextStyle(color: Mono.mid, fontSize: 12)),
        TextButton(key: const Key('session-undo'), onPressed: onUndo, child: const Text('undo')),
      ]);
}

/// The quick "block done" summary after a session (urges and held, and an optional one tap for how it
/// felt). No typing: closing it or "ok" both just close the open question.
Future<FocusSession?> askNextStep(BuildContext context, Engine engine, {FocusSession? session}) async {
  final text = await showModalBottomSheet<String>(
    context: context,
    isScrollControlled: true,
    backgroundColor: Mono.black,
    shape: const RoundedRectangleBorder(side: BorderSide(color: Mono.border)),
    builder: (ctx) => Padding(
      padding: EdgeInsets.fromLTRB(24, 22, 24, 24 + MediaQuery.viewInsetsOf(ctx).bottom),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('block done', style: TextStyle(color: Mono.white, fontSize: 18)),
        if (session != null && session.startedAt != null) ...[
          const SizedBox(height: 10),
          Text(blockUrges(session), key: const Key('sheet-urges'), style: const TextStyle(color: Mono.text, fontSize: 11.5, height: 1.5)),
        ],
        const SizedBox(height: 18),
        BlockFeelQuestion(engine: engine, session: session),
        const SizedBox(height: 14),
        Align(
          alignment: Alignment.centerRight,
          child: FilledButton(key: const Key('next-step-skip'), onPressed: () => Navigator.of(ctx).pop(''), child: const Text('done')),
        ),
      ]),
    ),
  );
  try {
    return await engine.sessionNote(text);
  } catch (_) {
    return null;
  }
}

/// The SESSION block at the top of the Focus page.
class SessionPanel extends StatefulWidget {
  const SessionPanel({super.key, required this.engine, this.onOpenDesk, this.clock = DateTime.now, this.onPhase});
  final Engine engine;

  /// Told the phase whenever the session is read (the Focus tab hides chill while a block runs).
  final ValueChanged<SessionPhase>? onPhase;
  final VoidCallback? onOpenDesk;
  final DateTime Function() clock;

  @override
  State<SessionPanel> createState() => _SessionPanelState();
}

class _SessionPanelState extends State<SessionPanel> with WidgetsBindingObserver {
  FocusSession? _s;
  bool _strict = false;
  bool _strictSeen = false;
  String _mode = defaultModeId;
  final _goal = TextEditingController();
  bool _busy = false;
  bool _asking = false;
  bool _reloading = false;
  String? _msg;
  Timer? _tick;
  Timer? _undoTimer;
  Duration? _undoLeft;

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
    _tick?.cancel();
    _undoTimer?.cancel();
    _goal.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _load(); // back from the DND settings, or the session moved on
  }

  Future<void> _load() async {
    FocusSession? s;
    try {
      s = await widget.engine.session();
    } catch (e) {
      if (mounted) setState(() => _msg = 'could not read the session: $e');
      return;
    }
    _show(s);
  }

  void _show(FocusSession? s) {
    if (!mounted || s == null) return;
    setState(() {
      _s = s;
      if (!_strictSeen) {
        _strictSeen = true;
        final last = s.lastMode;
        if (last != null) {
          _mode = focusModeById(last).id;
          _strict = focusModeById(last).strict;
          _goal.text = s.modeGoals[_mode] ?? '';
        } else {
          _strict = s.strictDefault; // the remembered toggle
        }
      }
    });
    final onPhase = widget.onPhase;
    if (onPhase != null) WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? onPhase(s.phase) : null);
    _tick?.cancel();
    _tick = s.phase == SessionPhase.idle ? null : Timer.periodic(const Duration(milliseconds: 250), (_) => _onTick());
    // while the full-screen timer covers this page, the question is its to ask
    if (_front && s.needsNote && s.phase != SessionPhase.focus && s.phase != SessionPhase.paused) _ask();
  }

  bool get _front => ModalRoute.of(context)?.isCurrent ?? true;
  bool _wasFront = true;

  void _onTick() {
    if (!mounted) return;
    final front = _front;
    // back from the full-screen timer: it may have paused or stopped the block
    if (front && !_wasFront) _load();
    _wasFront = front;
    final s = _s;
    if (s != null && s.phase != SessionPhase.paused && s.left(widget.clock()) == Duration.zero && !_reloading) {
      // past the edge: the engine moves the session on (break, notices)
      _reloading = true;
      _load().whenComplete(() => _reloading = false);
    }
    setState(() {});
  }

  Future<void> _ask() async {
    if (_asking) return;
    _asking = true;
    // after this frame, so the sheet opens over a built page
    await Future<void>.delayed(Duration.zero);
    if (!mounted) return;
    final s = await askNextStep(context, widget.engine, session: _s);
    _asking = false;
    if (s != null) _show(s);
  }

  Future<void> _start(int minutes) async {
    setState(() {
      _busy = true;
      _msg = null;
      _undoLeft = null;
    });
    try {
      final s = await widget.engine.sessionStart(minutes, strict: _strict, mode: _mode, goal: _goal.text.trim());
      _show(s);
      if (mounted) setState(() => _msg = 'telling the laptop');
      // straight to the full-screen timer
      if (mounted) widget.onOpenDesk?.call();
      // the block is already running; the laptop's answer shows up when it comes
      unawaited(tellLaptop(widget.engine, 'focus_start', {'minutes': minutes}).then(_say));
    } catch (e) {
      if (mounted) setState(() => _msg = 'could not start: $e');
    }
    if (mounted) setState(() => _busy = false);
  }

  void _say(String? msg) {
    if (mounted && msg != null) setState(() => _msg = msg);
  }

  /// Ends the block (or the break) on the phone right now; the laptop hears about it afterwards.
  Future<void> _stop() async {
    final before = _s!;
    final left = before.left(widget.clock());
    try {
      final s = await stopSession(widget.engine);
      if (endsABlock(before) && left > Duration.zero) {
        _undoLeft = left;
        _undoTimer?.cancel();
        _undoTimer = Timer(undoFor, () {
          if (mounted) setState(() => _undoLeft = null);
        });
      }
      if (mounted) setState(() => _msg = endsABlock(before) ? 'telling the laptop' : null);
      _show(s);
      unawaited(laptopAfterStop(widget.engine, before).then(_say));
    } catch (e) {
      if (mounted) setState(() => _msg = 'could not stop: $e');
    }
  }

  Future<void> _undo() async {
    final left = _undoLeft;
    if (left == null) return;
    _undoTimer?.cancel();
    setState(() => _undoLeft = null);
    try {
      final (s, msg) = await undoStop(widget.engine, left);
      _show(s);
      _say(msg);
    } catch (e) {
      if (mounted) setState(() => _msg = 'could not undo: $e');
    }
  }

  Future<void> _pause() async {
    try {
      _show(await widget.engine.sessionPause());
      if (mounted) setState(() => _msg = 'laptop still focusing');
    } catch (e) {
      if (mounted) setState(() => _msg = 'could not pause: $e');
    }
  }

  Future<void> _resume() async {
    try {
      _show(await widget.engine.sessionResume());
      if (mounted) setState(() => _msg = null);
    } catch (e) {
      if (mounted) setState(() => _msg = 'could not resume: $e');
    }
  }

  Future<void> _extend() async {
    try {
      _show(await widget.engine.sessionExtend());
    } catch (e) {
      setState(() => _msg = 'could not extend: $e');
    }
  }

  Future<void> _setStrict(bool on) async {
    final s = _s;
    if (s == null || s.phase != SessionPhase.focus) {
      setState(() => _strict = on);
      try {
        await widget.engine.sessionStrict(on); // remembered for the next start
      } catch (_) {
        // the toggle still applies to the next start from this screen
      }
      return;
    }
    try {
      _show(await widget.engine.sessionStrict(on));
    } catch (e) {
      setState(() => _msg = 'could not change strict: $e');
    }
  }

  /// A small "strict" switch: no "open anyway" on the pause screen for this block.
  Widget _strictToggle(bool on) => Row(children: [
        const Text('strict', style: TextStyle(color: Mono.mid, fontSize: 12)),
        const SizedBox(width: 10),
        SizedBox(
          width: 64,
          height: 36,
          child: on
              ? FilledButton(
                  key: const Key('session-strict'),
                  style: FilledButton.styleFrom(minimumSize: const Size(0, 36), padding: EdgeInsets.zero),
                  onPressed: () => _setStrict(false),
                  child: const Text('ON'))
              : OutlinedButton(
                  key: const Key('session-strict'),
                  style: OutlinedButton.styleFrom(minimumSize: const Size(0, 36), padding: EdgeInsets.zero),
                  onPressed: () => _setStrict(true),
                  child: const Text('OFF')),
        ),
      ]);

  void _pickMode(String id) {
    final m = focusModeById(id);
    setState(() {
      _mode = m.id;
      _strict = m.strict; // follows the mode, still changeable
      _goal.text = _s?.modeGoals[m.id] ?? '';
    });
  }

  /// SHIP / LEETCODE / EXAM / STUDY / CUSTOM: picking one only sets the defaults.
  Widget _modeChips() => Wrap(spacing: 6, runSpacing: 6, children: [
        for (final m in focusModes)
          ChoiceChip(
            key: Key('mode-${m.id}'),
            // square and tight like the length buttons, so all five sit on one line
            label: Text(m.id, style: TextStyle(fontSize: 11, color: m.id == _mode ? Mono.black : Mono.mid)),
            selected: m.id == _mode,
            showCheckmark: false,
            padding: EdgeInsets.zero,
            labelPadding: const EdgeInsets.symmetric(horizontal: 8),
            materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
            shape: const RoundedRectangleBorder(),
            side: BorderSide(color: m.id == _mode ? Mono.white : Mono.border),
            selectedColor: Mono.white,
            backgroundColor: Mono.black,
            onSelected: (_) => _pickMode(m.id),
          ),
      ]);

  /// One optional line: why this block. Never blocks starting.
  Widget _goalField() => TextField(
        key: const Key('session-goal'),
        controller: _goal,
        maxLength: 120,
        maxLines: 1,
        style: const TextStyle(color: Mono.text, fontSize: 13),
        decoration: InputDecoration(hintText: focusModeById(_mode).goalHint, counterText: ''),
      );

  /// 25 / 50 / 90 (and the mode's own default): one tap starts the block.
  Widget _lengths() {
    final mode = focusModeById(_mode);
    final lengths = lengthsFor(mode, sessionLengths);
    return Row(children: [
        for (final m in lengths)
          Expanded(
            child: Padding(
              padding: EdgeInsets.only(right: m == lengths.last ? 0 : 8),
              child: SizedBox(
                height: 76,
                child: m == mode.minutes
                    ? FilledButton(key: Key('session-$m'), onPressed: _busy ? null : () => _start(m), child: Text('$m', style: const TextStyle(fontSize: 22)))
                    : OutlinedButton(key: Key('session-$m'), onPressed: _busy ? null : () => _start(m), child: Text('$m', style: const TextStyle(fontSize: 22))),
              ),
            ),
          ),
      ]);
  }

  Widget _bigButtons(List<Widget> buttons) => Padding(
        padding: const EdgeInsets.only(top: 14),
        child: SizedBox(
          height: 64,
          child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            for (var i = 0; i < buttons.length; i++) ...[
              if (i > 0) const SizedBox(width: 8),
              Expanded(child: buttons[i]),
            ],
          ]),
        ),
      );

  bool _more = false;

  /// The lines that are good to have but not to read every time: shown after "more ›".
  List<Widget> _details(FocusSession s) {
    final week = weekLine(s.weekByMode);
    return switch (s.phase) {
      SessionPhase.idle => [
          if (s.startedAt != null && s.endsAt != null && s.minutes > 0)
            Text('last: ${s.minutes} min block · urges ${s.urges}, held ${s.urgesHeld}', key: const Key('session-last'), style: _body),
          if (week != null) Text(week, key: const Key('session-week'), style: _body),
        ],
      SessionPhase.focus => [
          Text('focus · ${s.minutes} min block', style: _body),
          Text(blockUrges(s), key: const Key('session-urges'), style: _body),
          Text(
            s.dndOn ? 'Do Not Disturb on until the block ends' : (s.dndAccess ? 'Do Not Disturb off' : 'Do Not Disturb not allowed (Settings)'),
            key: const Key('session-dnd-line'),
            style: _body,
          ),
        ],
      _ => const <Widget>[],
    };
  }

  @override
  Widget build(BuildContext context) {
    final s = _s;
    if (s == null) return const SizedBox(height: 40);
    final now = widget.clock();
    const big = TextStyle(fontSize: 64, fontWeight: FontWeight.w500, color: Mono.white, letterSpacing: -2.5, height: 1.1);
    final children = <Widget>[];
    switch (s.phase) {
      case SessionPhase.idle:
        children
          ..add(_modeChips())
          ..add(const SizedBox(height: 10))
          ..add(_goalField())
          ..add(const SizedBox(height: 10))
          ..add(_lengths())
          ..add(const SizedBox(height: 10))
          ..add(Align(alignment: Alignment.centerRight, child: _strictToggle(_strict)));
      case SessionPhase.focus:
        children
          ..add(Text(clockText(s.left(now)), key: const Key('session-left'), style: big))
          ..add(SessionProgress(s.progress(now), key: const Key('session-progress')))
          ..add(Text(modeTag(s.mode, s.goal), key: const Key('session-mode'), maxLines: 2, style: const TextStyle(color: Mono.white, fontSize: 13, height: 1.5)))
          ..add(_bigButtons([
            OutlinedButton(key: const Key('session-pause'), onPressed: _pause, child: const Text('pause')),
            OutlinedButton(key: const Key('session-stop'), onPressed: _stop, child: const Text('stop')),
          ]))
          ..add(const SizedBox(height: 6))
          ..add(Align(alignment: Alignment.centerRight, child: _strictToggle(s.strict)));
      case SessionPhase.paused:
        final end = s.pausedAt?.add(pauseLimit);
        final endsIn = end == null ? Duration.zero : end.difference(now);
        children
          ..add(Text(clockText(s.left(now)), key: const Key('session-left'), style: big.copyWith(color: Mono.mid)))
          ..add(SessionProgress(s.progress(now), key: const Key('session-progress')))
          ..add(Text(modeTag(s.mode, s.goal), key: const Key('session-mode'), maxLines: 2, style: const TextStyle(color: Mono.mid, fontSize: 13, height: 1.5)))
          ..add(const Text('paused · laptop still focusing', key: Key('session-paused'), style: _body))
          ..add(Text('ends in ${clockText(endsIn)} if paused', key: const Key('session-pause-limit'), style: _body))
          ..add(_bigButtons([
            FilledButton(key: const Key('session-resume'), onPressed: _resume, child: const Text('resume')),
            OutlinedButton(key: const Key('session-stop'), onPressed: _stop, child: const Text('stop')),
          ]));
      case SessionPhase.rest:
        children
          ..add(Text(clockText(s.left(now)), key: const Key('session-left'), style: big))
          ..add(SessionProgress(s.progress(now), key: const Key('session-progress')))
          ..add(Text('break · ${s.suggestion ?? 'away from the phone'}', maxLines: 2, style: _body))
          ..add(_bigButtons([
            if (!s.extended) OutlinedButton(key: const Key('session-extend'), onPressed: _extend, child: const Text('+5 min')),
            OutlinedButton(key: const Key('session-stop'), onPressed: _stop, child: const Text('end break')),
          ]));
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const SizedBox(height: 24),
      ...children,
      if (_details(s).isNotEmpty) ...[
        InkWell(
          key: const Key('session-more'),
          onTap: () => setState(() => _more = !_more),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 10),
            child: Text(_more ? 'less \u2039' : 'more \u203a', style: const TextStyle(color: Mono.dim, fontSize: 11.5)),
          ),
        ),
        if (_more) ..._details(s),
      ],
      if (_undoLeft != null) UndoRow(onUndo: _undo),
      if (_msg != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(_msg!, key: const Key('session-msg'), style: const TextStyle(color: Mono.white, fontSize: 11.5)),
        ),
    ]);
  }
}

/// The Do Not Disturb part of the Focus settings: whether sessions may switch it on, and the
/// button that opens Android's grant screen.
class DndSetting extends StatefulWidget {
  const DndSetting({super.key, required this.engine});
  final Engine engine;

  @override
  State<DndSetting> createState() => _DndSettingState();
}

class _DndSettingState extends State<DndSetting> with WidgetsBindingObserver {
  FocusSession? _s;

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
    if (state == AppLifecycleState.resumed) _load(); // back from the DND settings
  }

  Future<void> _load() async {
    try {
      final s = await widget.engine.session();
      if (mounted) setState(() => _s = s);
    } catch (_) {
      // leave it out
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = _s;
    if (s == null) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: 26, bottom: 6),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('DO NOT DISTURB', style: TextStyle(fontSize: 10.5, color: Mono.dim, letterSpacing: 1.5)),
        const SizedBox(height: 10),
        if (s.dndAccess)
          Text(
              s.dndOn ? 'Do Not Disturb: priority only until the block ends.' : 'The phone goes to priority-only Do Not Disturb while you focus.',
              key: const Key('session-dnd-state'),
              style: _body)
        else
          Container(
            key: const Key('session-dnd-note'),
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(border: Border.all(color: Mono.border)),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text('Hold notifications while you focus?', style: TextStyle(color: Mono.white)),
              const SizedBox(height: 4),
              const Text('Allow Do Not Disturb access and sessions switch the phone to priority-only '
                  '(starred contacts and alarms still ring), then back.', style: _body),
              const SizedBox(height: 10),
              OutlinedButton(
                key: const Key('session-dnd'),
                onPressed: () => widget.engine.openSetting('dnd'),
                child: const Text('Allow Do Not Disturb'),
              ),
            ]),
          ),
      ]),
    );
  }
}
