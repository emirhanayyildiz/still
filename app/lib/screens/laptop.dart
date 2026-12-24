import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../engine.dart';
import '../format.dart';
import '../snapshot.dart';
import '../ui/bits.dart';
import '../ui/decrypt_text.dart';
import '../ui/theme.dart';

/// The laptop from the phone: its status, and buttons that send commands over the relay.
class LaptopScreen extends StatefulWidget {
  const LaptopScreen({super.key, required this.engine, this.initialText});
  final Engine engine;

  /// Text shared to the app (Share → still), put in the send box.
  final String? initialText;

  @override
  State<LaptopScreen> createState() => _LaptopScreenState();
}

class _LaptopScreenState extends State<LaptopScreen> {
  Snapshot? _snap;
  bool _loaded = false;
  String? _busy;
  String? _msg;
  bool _copied = false;
  late final TextEditingController _text = TextEditingController(text: widget.initialText ?? '');

  static const _dim = TextStyle(fontSize: 11, color: Mono.dim, letterSpacing: 0.4);
  static const _mid = TextStyle(color: Mono.mid);
  static const _label = TextStyle(fontSize: 10.5, color: Mono.dim, letterSpacing: 1.6);

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    Snapshot? s;
    try {
      s = await widget.engine.snapshot();
    } catch (_) {
      s = null;
    }
    if (!mounted) return;
    setState(() {
      _snap = s ?? _snap;
      _loaded = true;
    });
  }

  Future<void> _send(String name, [Map<String, Object?> args = const {}, String? done]) async {
    setState(() {
      _busy = 'sending';
      _msg = null;
      _copied = false;
    });
    String msg;
    try {
      final r = await widget.engine.command(name, args);
      msg = r.error != null
          ? 'failed: ${r.error}'
          : r.offline
              ? 'laptop offline: it hears commands only while awake and online'
              : done ?? 'done';
    } catch (e) {
      msg = 'failed: $e';
    }
    await _load();
    if (!mounted) return;
    setState(() {
      _busy = null;
      _msg = msg;
    });
  }

  Future<void> _confirm(String name, String title, String text) async {
    final yes = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: Mono.black,
        shape: const RoundedRectangleBorder(side: BorderSide(color: Mono.border)),
        title: Text(title, style: const TextStyle(color: Mono.white, fontSize: 16)),
        content: Text(text, style: const TextStyle(color: Mono.mid, height: 1.5)),
        actions: [
          TextButton(onPressed: () => Navigator.of(ctx).pop(false), child: const Text('cancel')),
          FilledButton(key: const Key('confirm'), onPressed: () => Navigator.of(ctx).pop(true), child: Text(name)),
        ],
      ),
    );
    if (yes == true) await _send(name);
  }

  Widget _btn(String key, String label, VoidCallback onTap, {bool filled = false}) {
    final style = ButtonStyle(
      padding: const WidgetStatePropertyAll(EdgeInsets.symmetric(horizontal: 12, vertical: 14)),
      minimumSize: const WidgetStatePropertyAll(Size(0, 44)),
    );
    final child = Text(label, maxLines: 1);
    final on = _busy == null ? onTap : null;
    return Expanded(
      child: Padding(
        padding: const EdgeInsets.only(right: 8),
        child: filled
            ? FilledButton(key: Key(key), style: style, onPressed: on, child: child)
            : OutlinedButton(key: Key(key), style: style, onPressed: on, child: child),
      ),
    );
  }

  Widget _section(String title, List<Widget> children, {Widget? trailing}) => Padding(
        padding: const EdgeInsets.only(top: 22),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [Text(title, style: _label), const Spacer(), ?trailing]),
          const SizedBox(height: 10),
          ...children,
        ]),
      );

  /// What was saved for later on the laptop, newest first, each with a done button.
  Widget _later(LaterInfo later, DateTime now) => _section(
        'LATER',
        [
          if (later.items.isEmpty)
            const Text('nothing waiting', key: Key('later-empty'), style: TextStyle(color: Mono.dim)),
          for (final i in later.items)
            Container(
              key: Key('later-${i.id}'),
              padding: const EdgeInsets.symmetric(vertical: 6),
              decoration: const BoxDecoration(border: Border(bottom: BorderSide(color: Mono.line))),
              child: Row(children: [
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(i.text, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(color: Mono.text)),
                    if (i.added != null) Text(ago(i.added, now), style: const TextStyle(color: Mono.dim, fontSize: 10.5)),
                  ]),
                ),
                TextButton(
                  key: Key('later-done-${i.id}'),
                  onPressed: _busy == null ? () => _send('later_done', {'id': i.id}, 'done: off the list') : null,
                  child: const Text('done'),
                ),
              ]),
            ),
        ],
        trailing: Text('${later.waiting} waiting', key: const Key('later-waiting'), style: _label),
      );

  String _online(Snapshot? s, DateTime now) {
    final at = s?.generatedAt;
    if (at == null) return 'never seen';
    return now.difference(at) <= const Duration(minutes: 20) ? 'online' : 'seen ${ago(at, now)}';
  }

  @override
  Widget build(BuildContext context) {
    if (!_loaded) {
      return const Center(child: BrailleSpinner(label: 'loading', style: TextStyle(color: Mono.mid)));
    }
    final now = DateTime.now();
    final s = _snap;
    final l = s?.laptop;
    const bigStyle = TextStyle(fontSize: 34, fontWeight: FontWeight.w500, color: Mono.white, letterSpacing: -1.2, height: 1.2);

    final status = <Widget>[];
    if (l == null) {
      status.add(const Padding(
        padding: EdgeInsets.only(top: 10),
        child: DecryptText('no laptop status yet: update and run `timetrack relay` on the laptop', maxLines: 3, style: _mid),
      ));
    } else {
      final battery = l.battery == null
          ? 'no battery info'
          : '${l.battery}% · ${l.charging == true ? 'charging' : 'on battery'}';
      status.add(Twitch(child: DecryptText(battery, duration: const Duration(milliseconds: 700), style: bigStyle)));
      final lines = [
        if (l.awakeSince != null) 'awake ${duration(now.difference(l.awakeSince!).inSeconds)}',
        if (s?.now != null && s!.now!.label.isNotEmpty) 'now ${s.now!.label}',
        if (l.screen != null) 'screen ${l.screen}',
        if (l.lockedAt != null) 'locked at ${hhmm(l.lockedAt!)}',
      ];
      for (var i = 0; i < lines.length; i++) {
        status.add(Padding(
          padding: const EdgeInsets.only(top: 4),
          child: DecryptText(lines[i], delay: Duration(milliseconds: 150 + i * 80), style: _mid),
        ));
      }
    }

    final media = l?.media;
    final clip = l?.clipboard;
    return TwitchScope(
      child: ListView(
        padding: const EdgeInsets.fromLTRB(24, 20, 24, 32),
        children: [
          Row(children: [
            const Text('❯ laptop', style: _dim),
            const Spacer(),
            _busy != null
                ? BrailleSpinner(label: _busy!, style: _dim)
                : DecryptText(_online(s, now), style: _dim),
          ]),
          const SizedBox(height: 26),
          ...status,
          if (_msg != null)
            Padding(
              padding: const EdgeInsets.only(top: 14),
              child: DecryptText(_msg!, maxLines: 3, style: const TextStyle(color: Mono.white)),
            ),
          _section('SCREEN', [
            Row(children: [
              _btn('screen-off', 'off', () => _send('screen_off', const {}, 'screen off (any key or touch wakes it)')),
              _btn('screen-on', 'on', () => _send('screen_on')),
              _btn('lock', 'lock', () => _confirm('lock', 'Lock the laptop?', 'You will need its password to get back in.')),
            ]),
          ]),
          _section('MEDIA', [
            if (media != null && media.title.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: Row(children: [
                  Expanded(
                    child: DecryptText(media.artist.isEmpty ? media.title : '${media.title} — ${media.artist}',
                        maxLines: 1, style: const TextStyle(color: Mono.text)),
                  ),
                  Text(media.playing ? '▶' : '❚❚', style: _dim),
                ]),
              ),
            Row(children: [
              _btn('media-previous', '⏮', () => _send('media', const {'action': 'previous'})),
              _btn('media-play_pause', '⏯', () => _send('media', const {'action': 'play_pause'}), filled: true),
              _btn('media-next', '⏭', () => _send('media', const {'action': 'next'})),
            ]),
            const SizedBox(height: 8),
            Row(children: [
              _btn('volume-down', 'vol −', () => _send('volume', const {'action': 'down'})),
              _btn('volume-mute', 'mute', () => _send('volume', const {'action': 'mute'})),
              _btn('volume-up', 'vol +', () => _send('volume', const {'action': 'up'})),
            ]),
          ]),
          _section('SEND TO LAPTOP', [
            TextField(
              key: const Key('send-text'),
              controller: _text,
              minLines: 1,
              maxLines: 4,
              maxLength: 10000,
              style: const TextStyle(color: Mono.text, fontSize: 13),
              decoration: const InputDecoration(
                hintText: 'text or a link: copied there, links open',
                hintStyle: TextStyle(color: Mono.dim),
                counterText: '',
                enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.zero, borderSide: BorderSide(color: Mono.border)),
                focusedBorder: OutlineInputBorder(borderRadius: BorderRadius.zero, borderSide: BorderSide(color: Mono.white)),
              ),
            ),
            const SizedBox(height: 8),
            Row(children: [
              _btn('send', 'open on laptop', () {
                final t = _text.text.trim();
                if (t.isEmpty) return;
                _send('send', {'text': t}, 'sent: copied on the laptop');
              }, filled: true),
              _btn('save-later', 'save for later', () {
                final t = _text.text.trim();
                if (t.isEmpty) return;
                _send('later_add', {'text': t}, 'saved for later on the laptop');
              }),
            ]),
            const SizedBox(height: 8),
            Row(children: [
              _btn('clip-get', 'get laptop clipboard', () => _send('clip_get', const {}, 'clipboard fetched')),
            ]),
            if (clip != null) ...[
              const SizedBox(height: 10),
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(border: Border.all(color: Mono.cell)),
                child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Expanded(child: Text(clip.text, maxLines: 6, overflow: TextOverflow.ellipsis, style: _mid)),
                  TextButton(
                    key: const Key('clip-copy'),
                    onPressed: () async {
                      await Clipboard.setData(ClipboardData(text: clip.text));
                      if (mounted) setState(() => _copied = true);
                    },
                    child: Text(_copied ? 'copied' : 'copy'),
                  ),
                ]),
              ),
            ],
          ]),
          if (s?.later != null) _later(s!.later!, now),
          _section('POWER', [
            Row(children: [
              _btn('sleep', 'sleep laptop', () => _confirm('sleep', 'Put the laptop to sleep?',
                  "You can't wake it from the phone: someone has to open the lid or press a key.")),
            ]),
          ]),
          if (l?.lastCmd != null)
            Padding(
              padding: const EdgeInsets.only(top: 22),
              child: Text(
                'last: ${l!.lastCmd!.cmd} ${l.lastCmd!.ok ? 'ok' : 'failed'}'
                '${l.lastCmd!.at == null ? '' : ' · ${hhmm(l.lastCmd!.at!)}'}',
                style: _dim,
              ),
            ),
        ],
      ),
    );
  }
}
