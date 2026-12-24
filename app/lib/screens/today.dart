import 'package:flutter/material.dart';

import '../day.dart';
import '../engine.dart';
import '../format.dart';
import '../snapshot.dart';
import '../trend.dart';
import '../ui/app_row.dart';
import '../ui/bits.dart';
import '../ui/decrypt_text.dart';
import '../ui/theme.dart';

/// Today from the laptop's snapshot, then the phone's own numbers since the laptop last saw it.
/// The two are never added together. When the laptop has nothing for today (off, unused, no
/// snapshot, or one it cannot read) Today is the phone's own day, with the laptop at zero.
class TodayScreen extends StatefulWidget {
  const TodayScreen({super.key, required this.engine, this.clock = DateTime.now, this.onOpenDesk});
  final Engine engine;

  /// Opens the full-screen DESK timer.
  final VoidCallback? onOpenDesk;
  final DateTime Function() clock;

  @override
  State<TodayScreen> createState() => _TodayScreenState();
}

class _TodayScreenState extends State<TodayScreen> with WidgetsBindingObserver {
  Snapshot? _snap;

  /// The snapshot is from the phone's current logical day; otherwise Today is phone-only.
  bool _fresh = false;

  /// Why the laptop's data is not shown (newer schema, unreadable); calm, not an error screen.
  String? _note;
  bool _loaded = false;
  DateTime? _phoneFrom;
  List<AppUsage> _phone = const [];
  PhoneDay _day = PhoneDay.empty;
  bool _refreshing = false;
  int? _open;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _load().then((_) => _refresh());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _refresh();
  }

  Future<void> _refresh() async {
    if (mounted) setState(() => _refreshing = true);
    try {
      await widget.engine.refresh(); // upload now, ask the laptop for a fresh snapshot, wait ≤ 10 s
    } catch (_) {
      // Status shows sync problems; Today still shows what it has
    }
    await _load();
    if (mounted) setState(() => _refreshing = false);
  }

  Future<void> _load() async {
    Snapshot? snap;
    String? note;
    try {
      snap = await widget.engine.snapshot();
    } on UnsupportedSnapshot {
      note = "Update the app to read the laptop's newer data.";
    } catch (e) {
      note = 'laptop data unreadable: $e';
    }
    final now = widget.clock();
    final start = dayStart(now, startHourOf(snap));
    final fresh = snap != null && isFromToday(snap, now);
    // never before today's start: a laptop that last saw the phone yesterday must not pull yesterday in
    final covered = fresh ? snap.phoneCoveredUntil : null;
    final from = covered != null && covered.isAfter(start) ? covered : start;
    var phone = const <AppUsage>[];
    var day = PhoneDay.empty;
    try {
      if (fresh) {
        phone = await widget.engine.phoneSince(from);
      } else {
        day = await widget.engine.phoneDay(from);
      }
    } catch (e) {
      note ??= 'could not read this phone: $e';
    }
    if (!mounted) return;
    setState(() {
      _snap = snap;
      _fresh = fresh;
      _note = note;
      _phoneFrom = from;
      _phone = phone;
      _day = day;
      _loaded = true;
    });
  }

  String? _openDay;
  bool _allDays = false;

  static const _weekdays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  static const _months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  /// "yesterday", else "Tue 15 Dec"; both dates are `yyyy-mm-dd`.
  String _dayName(String date, String today) {
    DateTime utc(String d) => DateTime.parse('${d}T00:00:00Z');
    final day = utc(date);
    if (utc(today).difference(day).inDays == 1) return 'yesterday';
    return '${_weekdays[day.weekday - 1]} ${day.day} ${_months[day.month - 1]}';
  }

  /// Earlier days one by one, newest first: the laptop's daily lines, laptop and phone together.
  List<Widget> _days(Snapshot? s) {
    final daily = s?.daily;
    if (daily == null) return const [];
    final today = isoDate(logicalDate(widget.clock(), startHourOf(s)));
    final past = [for (final d in daily) if (d.date.compareTo(today) < 0) d]..sort((a, b) => b.date.compareTo(a.date));
    if (past.isEmpty) return const [];
    return [
      _section('EARLIER DAYS', 'total · distracting'),
      for (final d in _allDays ? past : past.take(7)) _dayRow(d, today),
      if (past.length > 7)
        GestureDetector(
          key: const Key('days-more'),
          behavior: HitTestBehavior.opaque,
          onTap: () => setState(() => _allDays = !_allDays),
          child: Padding(padding: const EdgeInsets.symmetric(vertical: 10), child: Text(_allDays ? 'fewer ‹' : 'older ›', style: _dim)),
        ),
    ];
  }

  /// Date, total and distracting over the same 16 h meter as the top of the page; tap for the counts.
  Widget _dayRow(DayStat d, String today) => InkWell(
        key: Key('day-${d.date}'),
        onTap: () => setState(() => _openDay = _openDay == d.date ? null : d.date),
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 8),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(child: Text(_dayName(d.date, today))),
              Text(duration(d.totalS)),
              SizedBox(width: 84, child: Text(duration(d.distractingS), textAlign: TextAlign.right, style: const TextStyle(color: Mono.mid))),
            ]),
            const SizedBox(height: 7),
            DayMeter(
                laptopS: d.distractingS,
                phoneS: d.totalS > d.distractingS ? d.totalS - d.distractingS : 0,
                aColor: Mono.white,
                bColor: Mono.dim),
            if (_openDay == d.date)
              Padding(padding: const EdgeInsets.only(top: 7), child: Text('${d.unlocks} unlocks · ${d.opens} app opens', style: _dim)),
          ]),
        ),
      );

  static const _pad = EdgeInsets.symmetric(horizontal: 24);
  static const _dim = TextStyle(fontSize: 11, color: Mono.dim, letterSpacing: 0.4);
  static const _label = TextStyle(fontSize: 10.5, color: Mono.dim, letterSpacing: 1.5);

  @override
  Widget build(BuildContext context) {
    return RefreshIndicator(
      onRefresh: _refresh,
      color: Mono.white,
      backgroundColor: Mono.black,
      child: TwitchScope(child: _body(context)),
    );
  }

  Widget _header(String right) => Row(children: [
        const Text('❯ today', style: _dim),
        if (widget.onOpenDesk != null)
          GestureDetector(
            key: const Key('today-desk'),
            behavior: HitTestBehavior.opaque,
            onTap: widget.onOpenDesk,
            child: const Padding(padding: EdgeInsets.symmetric(horizontal: 12, vertical: 4), child: Text('· desk ›', style: _dim)),
          ),
        const Spacer(),
        _refreshing ? const BrailleSpinner(label: 'fetching', style: _dim) : Text(right, style: _dim),
      ]);

  Widget _section(String left, [String right = '']) => Padding(
        padding: const EdgeInsets.only(top: 26, bottom: 10),
        child: Row(children: [
          Text(left, style: _label),
          const Spacer(),
          if (right.isNotEmpty) DecryptText(right, style: _label),
        ]),
      );

  Widget _body(BuildContext context) {
    if (!_loaded) {
      return ListView(physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.only(top: 120), children: const [
        Center(child: BrailleSpinner(label: 'loading', style: TextStyle(color: Mono.mid))),
      ]);
    }
    final s = _snap;
    if (!_fresh || s == null) return _phoneOnly(context);
    final by = s.today.byDevice;
    final top = s.today.top;
    final max = top.isEmpty ? 0 : top.map((t) => t.seconds).reduce((a, b) => a > b ? a : b);
    final split = 'laptop ${duration(by['laptop'] ?? 0)} · phone ${duration(by['phone'] ?? 0)}'
        '${s.today.shortFormS > 0 ? ' · short-form ${duration(s.today.shortFormS)}' : ''}';
    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: _pad.copyWith(top: 20, bottom: 32),
      children: [
        _header('as of ${hhmm(s.generatedAt)}'),
        const SizedBox(height: 26),
        Twitch(
          child: DecryptText(duration(s.today.totalS),
              duration: const Duration(milliseconds: 900),
              style: const TextStyle(fontSize: 60, fontWeight: FontWeight.w500, color: Mono.white, letterSpacing: -2.7, height: 1.1)),
        ),
        const SizedBox(height: 2),
        Twitch(child: DecryptText(split, delay: const Duration(milliseconds: 120), duration: const Duration(milliseconds: 600), style: const TextStyle(color: Mono.mid))),
        const SizedBox(height: 16),
        DayMeter(laptopS: by['laptop'] ?? 0, phoneS: by['phone'] ?? 0),
        if (s.today.productiveS != null && s.today.distractingS != null) ...[
          const SizedBox(height: 18),
          Twitch(
            child: DecryptText(
                'productive ${duration(s.today.productiveS!)} · distracting ${duration(s.today.distractingS!)}',
                delay: const Duration(milliseconds: 250),
                duration: const Duration(milliseconds: 600),
                style: const TextStyle(color: Mono.mid)),
          ),
          const SizedBox(height: 10),
          DayMeter(
              laptopS: s.today.distractingS!,
              phoneS: s.today.productiveS!,
              aColor: Mono.mid,
              bColor: Mono.white,
              markS: distractingLimitS(s)),
          // the line counts what the laptop saw plus this phone's distracting time since, as the notification does
          ..._limit(s.today.distractingS! + (distractingOf(_phone, s.phoneScores) ?? 0), distractingLimitS(s)),
        ],
        if (s.today.unlocks != null) ...[
          const SizedBox(height: 10),
          DecryptText('unlocked ${s.today.unlocks}×', delay: const Duration(milliseconds: 350), style: _dim),
        ],
        if (s.now != null) ...[
          const SizedBox(height: 16),
          DecryptText('● now  ${s.now!.label}', delay: const Duration(milliseconds: 200), style: const TextStyle(color: Mono.text)),
        ],
        _section('APPS', '${top.length} tracked'),
        if (top.isEmpty) const Text('nothing yet', style: TextStyle(color: Mono.dim)),
        for (var i = 0; i < top.length; i++)
          AppRow(
            item: top[i],
            max: max,
            totalS: s.today.totalS,
            lead: i == 0,
            delay: Duration(milliseconds: 350 + i * 110),
            open: _open == i,
            onTap: () => setState(() => _open = _open == i ? null : i),
          ),
        if (s.installs.isNotEmpty) _section('INSTALLS'),
        for (final i in s.installs)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 5),
            child: Row(children: [
              Expanded(child: DecryptText(i.label)),
              DecryptText(i.kind == 'uninstall' ? 'uninstalled' : 'installed',
                  style: TextStyle(color: i.kind == 'uninstall' ? Mono.white : Mono.mid)),
              const SizedBox(width: 12),
              SizedBox(width: 96, child: DecryptText(ago(i.at), textAlign: TextAlign.right, style: const TextStyle(color: Mono.dim))),
            ]),
          ),
        _section('Phone since ${hhmm(_phoneFrom!)}'),
        const Text('Straight from this phone; not yet in the laptop total above.', style: TextStyle(color: Mono.dim, fontSize: 11)),
        const SizedBox(height: 8),
        if (_phone.isEmpty) const Text('nothing yet', style: TextStyle(color: Mono.dim)),
        for (final a in _phone)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 5),
            child: Row(children: [
              Expanded(child: DecryptText(s.labels[a.package]?.label ?? a.package)),
              DecryptText(duration(a.seconds), style: const TextStyle(color: Mono.mid)),
            ]),
          ),
        ..._days(s),
        ..._week(s, null),
        const SizedBox(height: 28),
        Row(children: [
          DecryptText('● synced ${ago(s.generatedAt)}', delay: const Duration(milliseconds: 900), style: _dim),
          const Spacer(),
          const BlinkCursor(),
        ]),
      ],
    );
  }

  /// Where today's distracting time stands against the daily line; nothing when the line is off.
  List<Widget> _limit(int distractingS, int? limitS) => [
        if (limitS != null && limitS > 0) ...[
          const SizedBox(height: 8),
          DecryptText(limitNote(distractingS, limitS),
              key: const Key('limit-note'),
              delay: const Duration(milliseconds: 300),
              style: distractingS >= limitS ? const TextStyle(color: Mono.text, fontSize: 11) : _dim),
        ],
      ];

  /// This week against last, from the snapshot's 14 days; [todayStat] is the phone-only day.
  List<Widget> _week(Snapshot? s, DayStat? todayStat) {
    final daily = s?.daily;
    if (daily == null || daily.isEmpty) return const [];
    final t = weekTrend(daily, logicalDate(widget.clock(), startHourOf(s)), todayStat: todayStat);
    Widget row(int i, String name, Change c, {bool seconds = false}) => Padding(
          key: Key('week-$name'),
          padding: const EdgeInsets.symmetric(vertical: 5),
          child: Row(children: [
            Expanded(child: DecryptText(name, delay: Duration(milliseconds: 300 + i * 90))),
            DecryptText(trendValue(c.now, seconds: seconds), delay: Duration(milliseconds: 350 + i * 90)),
            SizedBox(
              width: 92,
              child: DecryptText('vs ${trendValue(c.before, seconds: seconds)}',
                  textAlign: TextAlign.right, delay: Duration(milliseconds: 400 + i * 90), style: const TextStyle(color: Mono.dim)),
            ),
            SizedBox(
              width: 64,
              child: DecryptText(c.delta,
                  textAlign: TextAlign.right, delay: Duration(milliseconds: 450 + i * 90), style: const TextStyle(color: Mono.mid)),
            ),
          ]),
        );
    return [
      _section('WEEK', 'last 7 days vs the 7 before'),
      row(0, 'distracting', t.distracting, seconds: true),
      row(1, 'opens', t.opens),
      row(2, 'unlocks', t.unlocks),
      row(3, 'total', t.total, seconds: true),
      if (t.missingDays > 0)
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: DecryptText('no laptop data for ${t.missingDays} of the 14 days; they count as zero', maxLines: 2, style: _dim),
        ),
    ];
  }

  /// Today from this phone alone: the laptop sent nothing for today, so it counts as zero.
  Widget _phoneOnly(BuildContext context) {
    final s = _snap;
    final day = _day;
    final scores = s?.phoneScores;
    final total = day.totalS;
    final distracting = distractingOf(day.apps, scores);
    final productive = productiveOf(day.apps, scores);
    final top = [
      for (final a in day.apps)
        TopItem(s?.labels[a.package]?.label ?? _labelOf(a.package), 'phone', s?.labels[a.package]?.category ?? '',
            a.seconds, opens: a.opens),
    ];
    final max = top.isEmpty ? 0 : top.map((t) => t.seconds).reduce((a, b) => a > b ? a : b);
    final laptopNote = s == null ? 'laptop: nothing today' : 'laptop: nothing today · last synced ${ago(s.generatedAt, widget.clock())}';
    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: _pad.copyWith(top: 20, bottom: 32),
      children: [
        _header('phone only'),
        const SizedBox(height: 26),
        Twitch(
          child: DecryptText(duration(total),
              duration: const Duration(milliseconds: 900),
              style: const TextStyle(fontSize: 60, fontWeight: FontWeight.w500, color: Mono.white, letterSpacing: -2.7, height: 1.1)),
        ),
        const SizedBox(height: 2),
        Twitch(
            child: DecryptText('laptop 0m · phone ${duration(total)}',
                delay: const Duration(milliseconds: 120), duration: const Duration(milliseconds: 600), style: const TextStyle(color: Mono.mid))),
        const SizedBox(height: 16),
        DayMeter(laptopS: 0, phoneS: total),
        if (distracting != null && productive != null) ...[
          const SizedBox(height: 18),
          Twitch(
            child: DecryptText('productive ${duration(productive)} · distracting ${duration(distracting)}',
                delay: const Duration(milliseconds: 250),
                duration: const Duration(milliseconds: 600),
                style: const TextStyle(color: Mono.mid)),
          ),
          const SizedBox(height: 10),
          DayMeter(laptopS: distracting, phoneS: productive, aColor: Mono.mid, bColor: Mono.white, markS: distractingLimitS(s)),
          ..._limit(distracting, distractingLimitS(s)),
        ],
        const SizedBox(height: 10),
        DecryptText('unlocked ${day.unlocks}× · opened ${day.opens}×', delay: const Duration(milliseconds: 350), style: _dim),
        const SizedBox(height: 10),
        DecryptText(laptopNote, key: const Key('laptop-note'), delay: const Duration(milliseconds: 400), style: _dim),
        if (_note != null) ...[
          const SizedBox(height: 4),
          DecryptText(_note!, maxLines: 3, delay: const Duration(milliseconds: 450), style: _dim),
        ],
        _section('APPS', '${top.length} on this phone'),
        if (top.isEmpty) const Text('nothing yet', style: TextStyle(color: Mono.dim)),
        for (var i = 0; i < top.length; i++)
          AppRow(
            item: top[i],
            max: max,
            totalS: total,
            lead: i == 0,
            delay: Duration(milliseconds: 350 + i * 110),
            open: _open == i,
            onTap: () => setState(() => _open = _open == i ? null : i),
          ),
        ..._days(s),
        ..._week(s, DayStat(isoDate(logicalDate(widget.clock(), startHourOf(s))),
            totalS: total, distractingS: distracting ?? 0, unlocks: day.unlocks, opens: day.opens)),
        const SizedBox(height: 28),
        Row(children: [
          DecryptText('● this phone, ${hhmm(_phoneFrom!)}–now', delay: const Duration(milliseconds: 900), style: _dim),
          const Spacer(),
          const BlinkCursor(),
        ]),
      ],
    );
  }

  /// A name for a package the laptop has not labelled: the snapshot's phone_apps, else the package.
  String _labelOf(String package) {
    for (final a in _snap?.phoneApps ?? const <PhoneApp>[]) {
      if (a.package == package && a.label.isNotEmpty) return a.label;
    }
    return package;
  }
}
