import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../engine.dart';
import '../ui/bits.dart';
import '../ui/decrypt_text.dart';
import '../ui/theme.dart';

/// The four things sync needs, each with a live ✓/✗ and a way to fix it.
class SetupScreen extends StatefulWidget {
  const SetupScreen({super.key, required this.engine, required this.onAllOk});
  final Engine engine;
  final VoidCallback onAllOk;

  @override
  State<SetupScreen> createState() => _SetupScreenState();
}

class _SetupScreenState extends State<SetupScreen> with WidgetsBindingObserver {
  Checks? _checks;
  String? _pairError;
  String? _engineError;
  final _code = TextEditingController();
  bool _reportedOk = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _recheck();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _code.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _recheck(); // back from a settings page
  }

  Future<void> _recheck() async {
    final Checks c;
    try {
      c = await widget.engine.checks();
    } catch (e) {
      if (mounted) {
        setState(() {
          _engineError = '$e';
          _checks = const Checks(usageAccess: false, notifications: false, batteryUnrestricted: false, paired: false);
        });
      }
      return;
    }
    if (!mounted) return;
    setState(() {
      _checks = c;
      _engineError = null;
    });
    if (c.allOk && !_reportedOk) {
      _reportedOk = true;
      widget.onAllOk();
    }
  }

  Future<void> _pair(String code) async {
    try {
      await widget.engine.pair(code);
      _code.clear();
      setState(() => _pairError = null);
    } on BadPairingCode catch (e) {
      setState(() => _pairError = e.message);
    }
    await _recheck();
  }

  Future<void> _scan() async {
    final code = await Navigator.of(context).push<String>(MaterialPageRoute(builder: (_) => const ScanPage()));
    if (code != null) await _pair(code);
  }

  int _rowIndex = 0;

  Widget _row(String key, String title, bool? ok, String text, {String? action, VoidCallback? onAction}) {
    final i = _rowIndex++;
    const mark = TextStyle(color: Mono.white, fontSize: 13);
    return Container(
      key: Key(key),
      padding: const EdgeInsets.symmetric(vertical: 14),
      decoration: const BoxDecoration(border: Border(bottom: BorderSide(color: Mono.line))),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        SizedBox(
          width: 22,
          child: ok == null
              ? const BrailleSpinner(style: mark)
              : Text(ok ? '●' : '○', style: mark.copyWith(color: ok ? Mono.white : Mono.mid)),
        ),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            DecryptText(title, delay: Duration(milliseconds: 150 + i * 90), style: const TextStyle(color: Mono.text)),
            const SizedBox(height: 4),
            Text(text, style: const TextStyle(color: Mono.mid, fontSize: 11, height: 1.6)),
          ]),
        ),
        if (action != null && ok != true) ...[
          const SizedBox(width: 10),
          FilledButton(onPressed: onAction, child: Text(action)),
        ],
      ]),
    );
  }

  @override
  Widget build(BuildContext context) {
    _rowIndex = 0;
    final c = _checks;
    final e = widget.engine;
    return TwitchScope(
      child: ListView(
        padding: const EdgeInsets.fromLTRB(24, 20, 24, 32),
        children: [
          const Text('❯ setup', style: TextStyle(fontSize: 11, color: Mono.dim)),
          const SizedBox(height: 26),
          const Twitch(
            child: DecryptText('set up still',
                duration: Duration(milliseconds: 700),
                style: TextStyle(fontSize: 30, fontWeight: FontWeight.w500, color: Mono.white, letterSpacing: -1)),
          ),
          const SizedBox(height: 18),
          if (_engineError != null)
            Container(
              margin: const EdgeInsets.only(bottom: 12),
              padding: const EdgeInsets.all(12),
              color: Mono.white,
              child: Text('Could not ask the phone: $_engineError', style: const TextStyle(color: Mono.black)),
            ),
          _row('setup-usage', 'Usage access', c?.usageAccess, 'Lets still read which apps you used.',
              action: 'Open settings', onAction: () => e.openSetting('usage')),
          _row('setup-notifications', 'Notifications', c?.notifications, 'So still can tell you when sync stops.',
              action: 'Allow', onAction: () => e.openSetting('notifications')),
          _row('setup-battery', 'Battery "Unrestricted"', c?.batteryUnrestricted,
              'Samsung puts apps to sleep; set still to Unrestricted so syncing keeps running.',
              action: 'Open settings', onAction: () => e.openSetting('battery')),
          _row('setup-paired', 'Paired with the laptop', c?.paired,
              'Run `timetrack pair` on the laptop and scan the code it shows.',
              action: 'Scan', onAction: _scan),
          if (c != null && !c.paired)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
                Expanded(
                  child: TextField(
                    controller: _code,
                    style: const TextStyle(color: Mono.text, fontSize: 12),
                    decoration: InputDecoration(labelText: 'Or paste the code (tt1:…)', errorText: _pairError),
                  ),
                ),
                const SizedBox(width: 10),
                OutlinedButton(onPressed: () => _pair(_code.text), child: const Text('Pair')),
              ]),
            ),
          if (c != null && !c.allOk && c.paired)
            Padding(
              padding: const EdgeInsets.only(top: 16),
              child: Align(
                alignment: Alignment.centerLeft,
                child: TextButton(onPressed: widget.onAllOk, child: const Text('Continue anyway ›')),
              ),
            ),
        ],
      ),
    );
  }
}

/// Full-screen QR scanner; pops with the first `tt1:` code it sees.
class ScanPage extends StatefulWidget {
  const ScanPage({super.key});

  @override
  State<ScanPage> createState() => _ScanPageState();
}

class _ScanPageState extends State<ScanPage> {
  bool _done = false;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        backgroundColor: Mono.black,
        foregroundColor: Mono.text,
        title: const Text('scan the pairing code', style: TextStyle(fontSize: 13)),
      ),
      body: MobileScanner(
        onDetect: (capture) {
          if (_done) return;
          for (final b in capture.barcodes) {
            final v = b.rawValue;
            if (v != null && v.startsWith('tt1:')) {
              _done = true;
              Navigator.of(context).pop(v);
              return;
            }
          }
        },
      ),
    );
  }
}
