/// The laptop's snapshot, schema 1 (protocol/README.md). Phone-side numbers are never merged
/// into these: they describe what the laptop has seen.
library;

class UnsupportedSnapshot implements Exception {
  UnsupportedSnapshot(this.schema);
  final Object? schema;
  @override
  String toString() => 'UnsupportedSnapshot(schema: $schema)';
}

int _int(Object? v) => v is num ? v.toInt() : 0;
String _str(Object? v) => v is String ? v : '';
int? _intOrNull(Object? v) => v is num ? v.toInt() : null;
DateTime? _ms(Object? v) => v is num ? DateTime.fromMillisecondsSinceEpoch(v.toInt()) : null;
List<Map<String, dynamic>> _maps(Object? v) =>
    v is List ? v.whereType<Map>().map((m) => m.cast<String, dynamic>()).toList() : const [];

class TopItem {
  TopItem(this.label, this.device, this.category, this.seconds, {this.opens, this.longestS});
  final String label, device, category;
  final int seconds;

  /// Times opened today and the longest stretch; null from a laptop that does not send them.
  final int? opens, longestS;
}

/// An install or uninstall of a watched app.
class InstallEvent {
  InstallEvent(this.label, this.kind, this.at);
  final String label, kind;
  final DateTime at;
}

class CategoryTotal {
  CategoryTotal(this.category, this.seconds);
  final String category;
  final int seconds;
}

class InsightCard {
  InsightCard(this.kind, this.title, this.text);
  final String kind, title, text;
}

class AppLabel {
  AppLabel(this.label, this.category);
  final String label, category;
}

/// A phone app seen in the snapshot window and its category score (-2..2; uncategorized 0).
class PhoneApp {
  const PhoneApp(this.package, this.label, this.score);
  final String package, label;
  final int score;
}

/// Daily lines from the laptop's config; a null value is a line turned off.
class Limits {
  const Limits({this.distractingS});
  final int? distractingS;
}

class NowActivity {
  NowActivity(this.label, this.category, this.since);
  final String label, category;
  final DateTime? since;
}

class DayTotal {
  DayTotal(this.date, this.device, this.category, this.seconds);
  final String date, device, category;
  final int seconds;
}

/// One logical day's totals (snapshot `daily`): for the week-over-week trend.
class DayStat {
  const DayStat(this.date, {this.totalS = 0, this.distractingS = 0, this.unlocks = 0, this.opens = 0});
  final String date;
  final int totalS, distractingS, unlocks, opens;
}

class Today {
  Today(this.date, this.totalS, this.byDevice, this.shortFormS, this.top, this.categories,
      {this.productiveS, this.distractingS, this.unlocks});
  final String date;
  final int totalS, shortFormS;

  /// Score > 0 / < 0 time and phone unlocks; null from a laptop that does not send them.
  final int? productiveS, distractingS, unlocks;
  final Map<String, int> byDevice;
  final List<TopItem> top;
  final List<CategoryTotal> categories;

  factory Today.fromJson(Map<String, dynamic> j) {
    final by = j['by_device'];
    return Today(
      _str(j['date']),
      _int(j['total_s']),
      by is Map ? {for (final e in by.entries) '${e.key}': _int(e.value)} : const {},
      _int(j['short_form_s']),
      [
        for (final t in _maps(j['top']))
          TopItem(_str(t['label']), _str(t['device']), _str(t['category']), _int(t['seconds']),
              opens: _intOrNull(t['opens']), longestS: _intOrNull(t['longest_s'])),
      ],
      [for (final c in _maps(j['categories'])) CategoryTotal(_str(c['category']), _int(c['seconds']))],
      productiveS: _intOrNull(j['productive_s']),
      distractingS: _intOrNull(j['distracting_s']),
      unlocks: _intOrNull(j['unlocks']),
    );
  }
}

/// What the laptop reports about itself (snapshot `laptop`); every part may be missing.
class LaptopStatus {
  const LaptopStatus({this.battery, this.charging, this.awakeSince, this.screen, this.lockedAt, this.media,
      this.clipboard, this.lastCmd});
  final int? battery;
  final bool? charging;
  final DateTime? awakeSince, lockedAt;

  /// 'on' / 'off' as last asked from the phone, not read back from the laptop.
  final String? screen;
  final LaptopMedia? media;
  final LaptopClipboard? clipboard;
  final LaptopCommand? lastCmd;

  factory LaptopStatus.fromJson(Map<String, dynamic> j) {
    final m = j['media'], c = j['clipboard'], l = j['last_cmd'];
    final charging = j['charging'];
    return LaptopStatus(
      battery: _intOrNull(j['battery']),
      charging: charging is bool ? charging : null,
      awakeSince: _ms(j['awake_since']),
      screen: j['screen'] is String ? j['screen'] as String : null,
      lockedAt: _ms(j['locked_at']),
      media: m is Map ? LaptopMedia(_str(m['title']), _str(m['artist']), m['playing'] == true) : null,
      clipboard: c is Map && c['text'] is String ? LaptopClipboard(c['text'] as String, _ms(c['at'])) : null,
      lastCmd: l is Map ? LaptopCommand(_str(l['cmd']), l['ok'] == true, _ms(l['at'])) : null,
    );
  }
}

class LaptopMedia {
  const LaptopMedia(this.title, this.artist, this.playing);
  final String title, artist;
  final bool playing;
}

class LaptopClipboard {
  const LaptopClipboard(this.text, this.at);
  final String text;
  final DateTime? at;
}

class LaptopCommand {
  const LaptopCommand(this.cmd, this.ok, this.at);
  final String cmd;
  final bool ok;
  final DateTime? at;
}

/// Snapshot `focus`: the laptop's running session, or its last one if it ended < 12 h ago.
class FocusInfo {
  const FocusInfo(this.started, this.until,
      {this.active = false, this.productiveS = 0, this.distractedS = 0, this.slips = 0});
  final DateTime started, until;
  final bool active;
  final int productiveS, distractedS, slips;

  static FocusInfo? fromJson(Object? v) {
    if (v is! Map) return null;
    final started = _ms(v['started']), until = _ms(v['until']);
    if (started == null || until == null) return null;
    return FocusInfo(started, until,
        active: v['active'] == true,
        productiveS: _int(v['productive_s']),
        distractedS: _int(v['distracted_s']),
        slips: _int(v['slips']));
  }
}

/// Snapshot `work`: the last productive laptop app, the current streak and today's productive time.
class WorkInfo {
  const WorkInfo({this.lastLabel, this.lastAt, this.streakS = 0, this.productiveTodayS = 0});
  final String? lastLabel;
  final DateTime? lastAt;
  final int streakS, productiveTodayS;

  static WorkInfo? fromJson(Object? v) {
    if (v is! Map) return null;
    final last = v['last_productive'];
    final label = last is Map && last['label'] is String && (last['label'] as String).isNotEmpty ? last['label'] as String : null;
    return WorkInfo(
      lastLabel: label,
      lastAt: label == null ? null : _ms((last as Map)['at']),
      streakS: _int(v['streak_s']),
      productiveTodayS: _int(v['productive_today_s']),
    );
  }
}

/// One saved-for-later text or link on the laptop.
class LaterItem {
  const LaterItem(this.id, this.text, this.added);
  final int id;
  final String text;
  final DateTime? added;
}

/// Snapshot `later`: how many are waiting, and the newest 20 of them.
class LaterInfo {
  const LaterInfo(this.waiting, this.items);
  final int waiting;
  final List<LaterItem> items;

  static LaterInfo? fromJson(Object? v) {
    if (v is! Map) return null;
    return LaterInfo(_int(v['waiting']), [
      for (final i in _maps(v['items']))
        if (i['id'] is num && i['text'] is String) LaterItem(_int(i['id']), i['text'] as String, _ms(i['added'])),
    ]);
  }
}

class Snapshot {
  Snapshot({
    required this.generatedAt,
    required this.laptopLastActive,
    required this.phoneLastSync,
    required this.phoneCoveredUntil,
    required this.today,
    required this.days,
    required this.labels,
    required this.cards,
    required this.now,
    this.installs = const [],
    this.laptop,
    this.phoneApps,
    this.dayStartHour,
    this.limits,
    this.daily,
    this.focus,
    this.work,
    this.later,
  });

  final DateTime generatedAt;
  final DateTime? laptopLastActive, phoneLastSync, phoneCoveredUntil;
  final Today today;
  final List<DayTotal> days;
  final Map<String, AppLabel> labels;
  final List<InsightCard> cards;
  final NowActivity? now;
  final List<InstallEvent> installs;
  final LaptopStatus? laptop;

  /// Every phone package in the window with its score; null from a laptop that does not send it.
  final List<PhoneApp>? phoneApps;

  /// Hour the laptop's logical day starts at (`today.date` is that day); null when not sent.
  final int? dayStartHour;

  /// The laptop's daily lines; null from a laptop that does not send them (then the defaults apply).
  final Limits? limits;

  /// The last 14 logical days, oldest first; null from a laptop that does not send them.
  final List<DayStat>? daily;

  /// The laptop's focus session, the work it saw last and the saved-for-later list; each null from
  /// a laptop that does not send it.
  final FocusInfo? focus;
  final WorkInfo? work;
  final LaterInfo? later;

  /// package → score from [phoneApps], or null.
  Map<String, int>? get phoneScores => phoneApps == null ? null : {for (final a in phoneApps!) a.package: a.score};

  /// Throws [UnsupportedSnapshot] unless `schema == 1`.
  factory Snapshot.fromJson(Map<String, dynamic> j) {
    final schema = j['schema'];
    if (schema != 1) throw UnsupportedSnapshot(schema);
    final labels = j['labels'];
    final now = j['now'];
    final today = j['today'];
    final laptop = j['laptop'];
    final phoneApps = j['phone_apps'];
    return Snapshot(
      generatedAt: _ms(j['generated_at']) ?? DateTime.fromMillisecondsSinceEpoch(0),
      laptopLastActive: _ms(j['laptop_last_active']),
      phoneLastSync: _ms(j['phone_last_sync']),
      phoneCoveredUntil: _ms(j['phone_covered_until']),
      today: Today.fromJson(today is Map ? today.cast<String, dynamic>() : const {}),
      days: [for (final d in _maps(j['days'])) DayTotal(_str(d['date']), _str(d['device']), _str(d['category']), _int(d['seconds']))],
      labels: labels is Map
          ? {
              for (final e in labels.entries)
                if (e.value is Map) '${e.key}': AppLabel(_str(e.value['label']), _str(e.value['category'])),
            }
          : const {},
      cards: [for (final c in _maps(j['cards'])) InsightCard(_str(c['kind']), _str(c['title']), _str(c['text']))],
      now: now is Map ? NowActivity(_str(now['label']), _str(now['category']), _ms(now['since'])) : null,
      installs: [
        for (final i in _maps(j['installs']))
          if (_ms(i['at']) != null) InstallEvent(_str(i['label']), _str(i['kind']), _ms(i['at'])!),
      ],
      laptop: laptop is Map ? LaptopStatus.fromJson(laptop.cast<String, dynamic>()) : null,
      phoneApps: phoneApps is List
          ? [
              for (final a in _maps(phoneApps))
                if (a['package'] is String) PhoneApp(a['package'] as String, _str(a['label']), _int(a['score'])),
            ]
          : null,
      dayStartHour: _intOrNull(j['day_start_hour']),
      daily: j['daily'] is List
          ? [
              for (final d in _maps(j['daily']))
                if (d['date'] is String)
                  DayStat(d['date'] as String,
                      totalS: _int(d['total_s']),
                      distractingS: _int(d['distracting_s']),
                      unlocks: _int(d['unlocks']),
                      opens: _int(d['opens'])),
            ]
          : null,
      limits: j['limits'] is Map ? Limits(distractingS: _intOrNull((j['limits'] as Map)['distracting_s'])) : null,
      focus: FocusInfo.fromJson(j['focus']),
      work: WorkInfo.fromJson(j['work']),
      later: LaterInfo.fromJson(j['later']),
    );
  }
}
