import 'package:flutter/material.dart';

import 'engine.dart';
import 'screens/desk.dart';
import 'screens/focus.dart';
import 'screens/laptop.dart';
import 'screens/setup.dart';
import 'screens/status.dart';
import 'screens/today.dart';
import 'ui/motion.dart';
import 'ui/theme.dart';

void main() => runApp(TimetrackApp(engine: ChannelEngine()));

class TimetrackApp extends StatelessWidget {
  const TimetrackApp({super.key, required this.engine});
  final Engine engine;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'still',
      theme: monoTheme(),
      darkTheme: monoTheme(),
      themeMode: ThemeMode.dark,
      debugShowCheckedModeBanner: false,
      home: Home(engine: engine),
    );
  }
}

/// Setup until every check passes, then Today · Status.
class Home extends StatefulWidget {
  const Home({super.key, required this.engine});
  final Engine engine;

  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> with WidgetsBindingObserver {
  bool _setupDone = false;
  int _tab = 0;
  String? _shared;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _takeShared();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _takeShared();
  }

  /// Text shared from another app opens the LAPTOP tab with it ready to send.
  Future<void> _takeShared() async {
    String? text;
    try {
      text = await widget.engine.sharedText();
    } catch (_) {
      return;
    }
    if (text == null || !mounted) return;
    setState(() {
      _shared = text;
      _tab = 3;
    });
  }

  /// A full page over the tabs with a "‹ back" bar, for Setup.
  void _openPage(String label, Widget child) {
    Navigator.of(context).push(MaterialPageRoute(
      builder: (ctx) => Scaffold(
        body: SafeArea(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(8, 8, 24, 0),
              child: Row(children: [
                TextButton(onPressed: () => Navigator.of(ctx).pop(), child: const Text('‹ back')),
                const Spacer(),
                Text('❯ $label', style: const TextStyle(fontSize: 11, color: Mono.dim)),
              ]),
            ),
            Expanded(child: child),
          ]),
        ),
      ),
    ));
  }

  void _openSetup() => _openPage('setup', SetupScreen(engine: widget.engine, onAllOk: () {}));

  void _openFocus() => setState(() => _tab = 1);

  void _openDesk() => Navigator.of(context).push(DeskScreen.route(widget.engine));

  Widget _page(int index, Widget child, bool motion) {
    final active = _tab == index;
    final d = motion ? const Duration(milliseconds: 350) : Duration.zero;
    // The fade itself must keep ticking; only the hidden page's own animations are paused.
    return IgnorePointer(
      ignoring: !active,
      child: AnimatedOpacity(
        opacity: active ? 1 : 0,
        duration: d,
        curve: kEase,
        child: AnimatedSlide(
          offset: active ? Offset.zero : const Offset(0, 0.012),
          duration: d,
          curve: kEase,
          child: TickerMode(enabled: active, child: child),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (!_setupDone) {
      return Scaffold(
        body: SafeArea(child: SetupScreen(engine: widget.engine, onAllOk: () => setState(() => _setupDone = true))),
      );
    }
    final motion = motionOn(context);
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: Stack(children: [
          _page(0, TodayScreen(engine: widget.engine, onOpenDesk: _openDesk), motion),
          // Status is built fresh each time it is opened, so it always shows the latest state.
          // Focus is built fresh when opened, like Status, so it shows the session as it is now.
          _page(1, _tab == 1 ? FocusScreen(engine: widget.engine, onOpenDesk: _openDesk) : const SizedBox(), motion),
          _page(2, _tab == 2 ? StatusScreen(engine: widget.engine, onOpenSetup: _openSetup, onOpenFocus: _openFocus) : const SizedBox(), motion),
          _page(3, _tab == 3 ? LaptopScreen(key: ValueKey(_shared), engine: widget.engine, initialText: _shared) : const SizedBox(),
              motion),
        ]),
      ),
      bottomNavigationBar: _TabBar(index: _tab, motion: motion, onTap: (i) => setState(() => _tab = i)),
    );
  }
}

/// TODAY · FOCUS · STATUS · LAPTOP as text, with a 1 px line sliding under the selected one.
class _TabBar extends StatelessWidget {
  const _TabBar({required this.index, required this.motion, required this.onTap});
  final int index;
  final bool motion;
  final ValueChanged<int> onTap;

  static const _labels = ['TODAY', 'FOCUS', 'STATUS', 'LAPTOP'];

  @override
  Widget build(BuildContext context) {
    Widget tab(int i, String label) => Expanded(
          child: GestureDetector(
            key: Key('tab-${_labels[i].toLowerCase()}'),
            behavior: HitTestBehavior.opaque,
            onTap: () => onTap(i),
            child: Center(
              child: AnimatedDefaultTextStyle(
                duration: motion ? const Duration(milliseconds: 250) : Duration.zero,
                style: TextStyle(
                  fontFamily: 'JetBrainsMono',
                  fontSize: 11.5,
                  letterSpacing: 1.4,
                  color: index == i ? Mono.white : Mono.dim,
                ),
                child: Text(label),
              ),
            ),
          ),
        );
    return SafeArea(
      top: false,
      child: Container(
        height: 70,
        decoration: const BoxDecoration(color: Mono.black, border: Border(top: BorderSide(color: Color(0xFF141416)))),
        child: Stack(children: [
          AnimatedAlign(
            alignment: Alignment(-1 + 2 * index / (_labels.length - 1), -1),
            duration: motion ? const Duration(milliseconds: 400) : Duration.zero,
            curve: kEase,
            child: FractionallySizedBox(
                widthFactor: 1 / _labels.length, child: const SizedBox(height: 1, child: ColoredBox(color: Mono.white))),
          ),
          Row(children: [for (var i = 0; i < _labels.length; i++) tab(i, _labels[i])]),
        ]),
      ),
    );
  }
}
