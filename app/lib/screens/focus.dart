import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../engine.dart';
import '../ui/bits.dart';
import '../ui/decrypt_text.dart';
import '../ui/theme.dart';
import 'block_feel.dart';
import 'chill.dart';
import 'session.dart';
import 'stress.dart';
import 'urges.dart';

/// The one-time adb command that lets grey hours change colour correction.
const greyGrantCommand = 'adb shell pm grant dev.timetrack.app android.permission.WRITE_SECURE_SETTINGS';

/// The way out when the screen stays grey and still can't fix it (permission gone, app data cleared).
const greyUndoHint = 'Screen stuck grey? Settings → Accessibility → Colour correction → off.';

/// The scroll counter's animals are Microsoft's Fluent animated emoji (MIT).
const animalCredit = 'Animals: Microsoft Fluent Emoji (animated), MIT license';

/// The reel/swipe counter is parked (it counted every touch); the code stays until it is done properly.
const bool kScrollParked = true;

/// Which animal for [swipes]: owl 0-49, cat face 50-99, panda 100+. Mirrors ScrollPill.LADDER in Kotlin.
const animalLadder = <(int, String)>[
  (0, 'assets/animals/owl.gif'),
  (50, 'assets/animals/cat_face.gif'),
  (100, 'assets/animals/panda.gif'),
];

String animalAsset(int swipes) => animalLadder.lastWhere((r) => swipes >= r.$1).$2;

/// "21:05" for 21 * 60 + 5.
String hhmm(int minutes) => '${(minutes ~/ 60).toString().padLeft(2, '0')}:${(minutes % 60).toString().padLeft(2, '0')}';

/// Status's one-line pointer to Focus: "focus: idle · 2 urges today ›".
class FocusLine extends StatefulWidget {
  const FocusLine({super.key, required this.engine, required this.onTap});
  final Engine engine;
  final VoidCallback onTap;

  @override
  State<FocusLine> createState() => _FocusLineState();
}

class _FocusLineState extends State<FocusLine> {
  String _text = 'focus ›';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final s = await widget.engine.session();
      final u = await widget.engine.urges();
      final state = switch (s.phase) {
        SessionPhase.idle => 'idle',
        SessionPhase.focus => 'focusing',
        SessionPhase.paused => 'paused',
        SessionPhase.rest => 'break',
      };
      final n = u.today;
      if (mounted) setState(() => _text = 'focus: $state · $n ${n == 1 ? 'urge' : 'urges'} today ›');
    } catch (_) {
      // keep the plain link
    }
  }

  @override
  Widget build(BuildContext context) => InkWell(
        key: const Key('status-focus'),
        onTap: widget.onTap,
        child: Padding(
          padding: const EdgeInsets.only(top: 22),
          child: Text(_text, style: const TextStyle(color: Mono.mid, fontSize: 12.5)),
        ),
      );
}

/// Focus sessions, then pause screen and grey hours: one switch each, easy to turn off and just as
/// easy to turn back on.
class FocusScreen extends StatefulWidget {
  const FocusScreen({super.key, required this.engine, this.onOpenDesk, this.clock = DateTime.now, this.settingsOnly = false});

  /// The settings page: the same switches, away from the timer.
  final bool settingsOnly;
  final Engine engine;
  final DateTime Function() clock;
  final VoidCallback? onOpenDesk;

  @override
  State<FocusScreen> createState() => _FocusScreenState();
}

class _FocusScreenState extends State<FocusScreen> with WidgetsBindingObserver {
  bool _blockRunning = false;
  FocusState? _s;
  String? _error;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _run(widget.engine.focus);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _run(widget.engine.focus); // back from Android's settings
  }

  Future<void> _run(Future<FocusState> Function() call) async {
    FocusState? s;
    String? error;
    try {
      s = await call();
    } catch (e) {
      error = '$e';
    }
    if (!mounted) return;
    setState(() {
      _s = s ?? _s ?? const FocusState();
      _error = error;
    });
  }

  Future<void> _pickTime(bool start) async {
    final s = _s!;
    final m = start ? s.greyStart : s.greyEnd;
    final t = await showTimePicker(
      context: context,
      initialTime: TimeOfDay(hour: m ~/ 60, minute: m % 60),
      builder: (ctx, child) => MediaQuery(data: MediaQuery.of(ctx).copyWith(alwaysUse24HourFormat: true), child: child!),
    );
    if (t == null) return;
    final v = t.hour * 60 + t.minute;
    await _run(() => widget.engine.setGrey(
          on: s.greyOn,
          start: start ? v : s.greyStart,
          end: start ? s.greyEnd : v,
        ));
  }

  static const _dim = TextStyle(fontSize: 11, color: Mono.dim, letterSpacing: 0.4);
  static const _body = TextStyle(color: Mono.mid, fontSize: 11.5, height: 1.6);

  Widget _section(String title) => Padding(
        padding: const EdgeInsets.only(top: 26, bottom: 10),
        child: Text(title, style: const TextStyle(fontSize: 10.5, color: Mono.dim, letterSpacing: 1.5)),
      );

  /// A title with an ON/OFF square button; ON is the inverted, filled one.
  Widget _switch(String key, String title, bool on, ValueChanged<bool> onChanged) => Container(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Row(children: [
          Expanded(child: DecryptText(title, maxLines: 2, style: const TextStyle(color: Mono.text))),
          const SizedBox(width: 12),
          SizedBox(
            width: 76,
            child: on
                ? FilledButton(key: Key(key), onPressed: () => onChanged(false), child: const Text('ON'))
                : OutlinedButton(key: Key(key), onPressed: () => onChanged(true), child: const Text('OFF')),
          ),
        ]),
      );

  Widget _note(String key, List<Widget> children) => Container(
        key: Key(key),
        margin: const EdgeInsets.only(top: 12),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(border: Border.all(color: Mono.border)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: children),
      );

  List<Widget> _pause(FocusState s) => [
        _section('PAUSE SCREEN'),
        _switch('focus-pause', 'pause before distracting apps', s.pauseOn,
            (on) => _run(() => widget.engine.setPause(on))),
        if (s.pauseOn) ...[
          const SizedBox(height: 8),
          _switch('focus-weekend', 'skip it on weekends', s.weekendBypass,
              (on) => _run(() => widget.engine.setWeekendBypass(on))),
        ],
        const SizedBox(height: 8),
        Text(
          s.pauseOn
              ? 'Opening one of these first shows a 10 s black screen with a big "close it".'
              : 'Paused. Nothing stops you until you turn it back on; one tap does that.',
          style: _body,
        ),
        if (s.pauseOn && !s.serviceOn)
          _note('focus-service-off', [
            const Text('Allow "display over other apps"', style: TextStyle(color: Mono.white)),
            const SizedBox(height: 4),
            const Text(
                'Android lets still open the pause screen over an app only with this. It reads which app '
                'is in front from usage access, never what is on screen, and uses no accessibility service, '
                'so UPI and banking apps keep working.',
                style: _body),
            const SizedBox(height: 10),
            FilledButton(
              key: const Key('focus-overlay'),
              onPressed: () => widget.engine.openSetting('overlay'),
              child: const Text('Allow display over other apps'),
            ),
          ]),
        const SizedBox(height: 14),
        if (s.apps.isEmpty)
          const Text(
            'No apps to pause yet: the laptop has not marked any phone app as distracting. '
            'They appear here after the next sync that lists them.',
            key: Key('focus-no-apps'),
            style: _body,
          )
        else ...[
          Text(s.pausing ? 'pauses before' : 'would pause before', style: _dim),
          const SizedBox(height: 6),
          Wrap(spacing: 14, runSpacing: 6, children: [
            for (final a in s.apps) Text(a.label, key: Key('focus-app-${a.package}'), style: const TextStyle(color: Mono.text)),
          ]),
        ],
      ];

  List<Widget> _scroll(FocusState s) => [
        _section('SCROLL COUNTER'),
        _switch('focus-scroll', 'swipe counter over distracting apps', s.scrollOn, (on) => _run(() => widget.engine.setScroll(on))),
        const SizedBox(height: 8),
        Text(
          s.scrollOn
              ? 'A small pill at the top shows an emoji, your swipes this visit and the time. It counts touches, so it is an estimate of reels, not an exact number. Needs "display over other apps".'
              : 'Off. Nothing is drawn over your apps and no swipes are counted.',
          key: const Key('focus-scroll-state'),
          style: _body,
        ),
      ];

  List<Widget> _grey(FocusState s) => [
        _section('GREY HOURS'),
        _switch('focus-grey', 'black and white at night', s.greyOn,
            (on) => _run(() => widget.engine.setGrey(on: on, start: s.greyStart, end: s.greyEnd))),
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Row(children: [
            const Text('from', style: _body),
            TextButton(
                key: const Key('focus-grey-start'), onPressed: () => _pickTime(true), child: Text(hhmm(s.greyStart))),
            const Text('to', style: _body),
            TextButton(key: const Key('focus-grey-end'), onPressed: () => _pickTime(false), child: Text(hhmm(s.greyEnd))),
          ]),
        ),
        Text(
          s.greyActive && !s.greyPermission
              ? 'Stuck grey: the permission was taken away, so still cannot turn the colours back on.'
              : !s.greyOn
              ? 'Off. The screen keeps its colours.'
              : s.greyActive
                  ? 'Grey now, colour again at ${hhmm(s.greyEnd)}.'
                  : s.greyPermission
                      ? 'Colour now, grey from ${hhmm(s.greyStart)}.'
                      : 'Waiting for the permission below.',
          key: const Key('focus-grey-state'),
          style: _body,
        ),
        const Padding(
          padding: EdgeInsets.only(top: 6),
          child: Text(greyUndoHint, key: Key('focus-grey-undo'), style: TextStyle(color: Mono.dim, fontSize: 11)),
        ),
        if (!s.greyPermission)
          _note('focus-grey-permission', [
            const Text('One-time permission over USB', style: TextStyle(color: Mono.white)),
            const SizedBox(height: 4),
            const Text('Android lets only adb grant this. With USB debugging on, run on the laptop:', style: _body),
            const SizedBox(height: 8),
            const SelectableText(greyGrantCommand,
                key: Key('focus-adb'), style: TextStyle(color: Mono.text, fontSize: 11, height: 1.5)),
            const SizedBox(height: 8),
            OutlinedButton(
              key: const Key('focus-adb-copy'),
              onPressed: () async {
                await Clipboard.setData(const ClipboardData(text: greyGrantCommand));
                if (mounted) {
                  ScaffoldMessenger.maybeOf(context)?.showSnackBar(const SnackBar(content: Text('copied')));
                }
              },
              child: const Text('Copy'),
            ),
          ]),
      ];

  Future<void> _openSettings() async {
    await Navigator.of(context).push(MaterialPageRoute<void>(
      builder: (_) => Scaffold(
          backgroundColor: Mono.black,
          body: SafeArea(child: FocusScreen(engine: widget.engine, clock: widget.clock, settingsOnly: true))),
    ));
    if (mounted) await _run(widget.engine.focus);
  }

  Widget get _errorBox => Container(
        margin: const EdgeInsets.only(top: 12),
        padding: const EdgeInsets.all(12),
        color: Mono.white,
        child: Text('Could not ask the phone: $_error', style: const TextStyle(color: Mono.black)),
      );

  Widget _settingsPage(FocusState s) => ListView(
        padding: const EdgeInsets.fromLTRB(24, 8, 24, 32),
        children: [
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton(
                key: const Key('focus-settings-back'),
                onPressed: () => Navigator.of(context).maybePop(),
                child: const Text('\u2039 back')),
          ),
          if (_error != null) _errorBox,
          ..._pause(s),
          if (!kScrollParked) ..._scroll(s),
          ..._grey(s),
          DndSetting(engine: widget.engine),
          const Padding(
            padding: EdgeInsets.only(top: 28),
            child: Text(animalCredit, key: Key('focus-credit'), style: TextStyle(color: Mono.dim, fontSize: 10.5)),
          ),
        ],
      );

  @override
  Widget build(BuildContext context) {
    final s = _s;
    if (s == null) {
      return const Center(child: BrailleSpinner(label: 'loading', style: TextStyle(color: Mono.mid)));
    }
    if (widget.settingsOnly) return TwitchScope(child: _settingsPage(s));
    return TwitchScope(
      child: ListView(
        padding: const EdgeInsets.fromLTRB(24, 20, 24, 32),
        children: [
          Row(children: [
            const Text('❯ focus', style: _dim),
            const Spacer(),
            // the way back to the timer after leaving it
            if (widget.onOpenDesk != null)
              OutlinedButton(key: const Key('open-desk'), onPressed: widget.onOpenDesk, child: const Text('desk \u203a')),
          ]),
          const SizedBox(height: 14),
          if (_error != null) _errorBox,
          SessionPanel(
              engine: widget.engine,
              onOpenDesk: widget.onOpenDesk,
              clock: widget.clock,
              onPhase: (p) {
                final running = p == SessionPhase.focus || p == SessionPhase.paused;
                if (running != _blockRunning) setState(() => _blockRunning = running);
              }),
          ChillPanel(engine: widget.engine, clock: widget.clock, hidden: _blockRunning),
          const SizedBox(height: 18),
          UrgesPanel(engine: widget.engine, collapsed: true),
          BlocksFeltRow(engine: widget.engine, clock: widget.clock),
          if (!kStressParked) StressPanel(engine: widget.engine),
          if (!kScrollParked && s.scrollOn && s.scrollToday > 0)
            Row(children: [
              Image.asset(animalAsset(s.scrollToday), key: const Key('focus-animal'), width: 28, height: 28, errorBuilder: (_, _, _) => const SizedBox.shrink()),
              const SizedBox(width: 8),
              Text('scrolled today: ${s.scrollToday} ${s.scrollToday == 1 ? 'swipe' : 'swipes'}', key: const Key('focus-scrolled'), style: _body),
            ]),
          InkWell(
            key: const Key('focus-settings'),
            onTap: _openSettings,
            child: const Padding(
              padding: EdgeInsets.symmetric(vertical: 16),
              child: Row(children: [
                Text('SETTINGS', style: TextStyle(fontSize: 10.5, color: Mono.dim, letterSpacing: 1.5)),
                Spacer(),
                Text('\u203a', style: TextStyle(color: Mono.mid)),
              ]),
            ),
          ),
        ],
      ),
    );
  }
}
