import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/engine.dart';
import 'package:timetrack/snapshot.dart';

/// Fixtures are real output of the laptop's timetrack.relay.snapshot.build_snapshot
/// (demo database and an empty one); their `daily` rows were added by hand.
Map<String, dynamic> fixture(String name) =>
    jsonDecode(File('test/fixtures/$name').readAsStringSync()) as Map<String, dynamic>;

void main() {
  test('snapshot_parses_schema_1', () {
    final s = Snapshot.fromJson(fixture('snapshot_demo.json'));
    expect(s.generatedAt, DateTime.fromMillisecondsSinceEpoch(1797102451303));
    expect(s.today.totalS, 30030);
    expect(s.today.byDevice, {'laptop': 13741, 'phone': 16289});
    expect(s.today.shortFormS, 3855);
    expect(s.today.top, hasLength(15));
    expect(s.today.top.first.label, 'Instagram');
    expect(s.today.top.first.device, 'phone');
    expect(s.today.top.first.seconds, 7983);
    expect(s.today.categories.first.category, 'Social/Distraction');
    expect(s.cards.first.kind, 'win');
    expect(s.cards.first.title, 'Deep work');
    expect(s.labels['com.android.chrome']!.label, 'Chrome');
    expect(s.phoneCoveredUntil, DateTime.fromMillisecondsSinceEpoch(1797101852677));
    expect(s.phoneLastSync, isNull);
    expect(s.days, hasLength(314));
    expect(s.now, isNull);
  });

  test('snapshot_focus_fields_are_optional', () {
    final s = Snapshot.fromJson(fixture('snapshot_demo.json'));
    expect((s.focus, s.work, s.later), (null, null, null));
    final j = fixture('snapshot_demo.json')
      ..['focus'] = {'started': 1000, 'until': 4000, 'active': true, 'productive_s': 60, 'distracted_s': 5, 'slips': 2}
      ..['work'] = {
        'last_productive': {'label': 'VS Code', 'at': 2000},
        'streak_s': 120,
        'productive_today_s': 900,
      }
      ..['later'] = {
        'waiting': 3,
        'items': [
          {'id': 7, 'text': 'https://example.com', 'added': 3000},
          {'id': 'bad', 'text': 'x'},
          {'id': 8, 'text': 'note'},
        ],
      };
    final f = Snapshot.fromJson(j);
    expect(f.focus!.active, isTrue);
    expect(f.focus!.until, DateTime.fromMillisecondsSinceEpoch(4000));
    expect((f.focus!.productiveS, f.focus!.distractedS, f.focus!.slips), (60, 5, 2));
    expect(f.work!.lastLabel, 'VS Code');
    expect(f.work!.lastAt, DateTime.fromMillisecondsSinceEpoch(2000));
    expect((f.work!.streakS, f.work!.productiveTodayS), (120, 900));
    expect(f.later!.waiting, 3);
    expect(f.later!.items.map((i) => i.id), [7, 8]);
    expect(f.later!.items.last.added, isNull);
    final odd = fixture('snapshot_demo.json')
      ..['focus'] = null
      ..['work'] = {'last_productive': null}
      ..['later'] = 'nope';
    final o = Snapshot.fromJson(odd);
    expect(o.focus, isNull);
    expect(o.work!.lastLabel, isNull);
    expect(o.later, isNull);
  });

  test('snapshot_empty_database', () {
    final s = Snapshot.fromJson(fixture('snapshot_empty.json'));
    expect(s.today.totalS, 0);
    expect(s.today.top, isEmpty);
    expect(s.phoneCoveredUntil, isNull);
    expect(s.labels, isEmpty);
    expect(s.cards.single.title, 'No data yet');
  });

  test('snapshot_null_now_ok', () {
    final j = fixture('snapshot_demo.json');
    expect(Snapshot.fromJson(j).now, isNull);
    j['now'] = {'label': 'VS Code', 'category': 'Work/Code', 'since': 1797102000000};
    final now = Snapshot.fromJson(j).now!;
    expect(now.label, 'VS Code');
    expect(now.since, DateTime.fromMillisecondsSinceEpoch(1797102000000));
  });

  test('snapshot_schema_2_is_refused', () {
    final j = fixture('snapshot_demo.json')..['schema'] = 2;
    expect(() => Snapshot.fromJson(j), throwsA(isA<UnsupportedSnapshot>()));
    expect(() => Snapshot.fromJson({'generated_at': 1}), throwsA(isA<UnsupportedSnapshot>()));
  });

  test('status_from_channel_map', () {
    // shape of SyncEngine.Status.toMap() on the Kotlin side
    final st = EngineStatus.fromMap({
      'paired': true, 'usageAccess': true, 'lastCollectedMs': 1000, 'lastUploadMs': null,
      'lastAckSeq': 3, 'lastAckMs': null, 'buffered': 12, 'snapshotMs': 2000,
      'lastSyncOkMs': 1500, 'pairedSinceMs': 900, 'relayOk': false, 'lastError': 'relay busy',
    });
    expect(st.lastCollected, DateTime.fromMillisecondsSinceEpoch(1000));
    expect(st.lastUpload, isNull);
    expect(st.buffered, 12);
    expect(st.relayOk, isFalse);
    expect(st.lastError, 'relay busy');
  });

  test('parses_extras', () {
    final s = Snapshot.fromJson(fixture('snapshot_demo.json'));
    expect(s.today.unlocks, 36);
    expect(s.today.productiveS, 13897);
    expect(s.today.distractingS, 12717);
    expect(s.today.top.first.opens, 14);
    expect(s.today.top.first.longestS, 3228);
    expect(s.installs, isEmpty);
    final j = fixture('snapshot_demo.json')
      ..['installs'] = [{'label': 'Instagram', 'kind': 'uninstall', 'at': 1797000000000}];
    final i = Snapshot.fromJson(j).installs.single;
    expect((i.label, i.kind, i.at), ('Instagram', 'uninstall', DateTime.fromMillisecondsSinceEpoch(1797000000000)));
  });

  test('old_snapshot_without_extras_parses', () {
    final j = fixture('snapshot_demo.json')..remove('installs');
    final t = j['today'] as Map<String, dynamic>;
    t..remove('unlocks')..remove('productive_s')..remove('distracting_s');
    for (final r in t['top'] as List) {
      (r as Map<String, dynamic>)..remove('opens')..remove('longest_s');
    }
    final s = Snapshot.fromJson(j);
    expect(s.today.unlocks, isNull);
    expect(s.today.productiveS, isNull);
    expect(s.today.top.first.opens, isNull);
    expect(s.installs, isEmpty);
  });

  test('parses_laptop_status', () {
    final j = fixture('snapshot_demo.json')
      ..['laptop'] = {
        'battery': 64, 'charging': true, 'awake_since': 1797000000000, 'screen': 'off', 'locked_at': null,
        'media': {'title': 'Around the World', 'artist': 'Daft Punk', 'playing': true},
        'clipboard': {'text': 'hi', 'at': 1797000001000},
        'last_cmd': {'cmd': 'screen_off', 'ok': true, 'at': 1797000002000},
      };
    final l = Snapshot.fromJson(j).laptop!;
    expect((l.battery, l.charging, l.screen, l.lockedAt), (64, true, 'off', null));
    expect(l.awakeSince, DateTime.fromMillisecondsSinceEpoch(1797000000000));
    expect((l.media!.title, l.media!.artist, l.media!.playing), ('Around the World', 'Daft Punk', true));
    expect(l.clipboard!.text, 'hi');
    expect((l.lastCmd!.cmd, l.lastCmd!.ok), ('screen_off', true));
  });

  test('laptop_status_is_optional_and_tolerant', () {
    expect(Snapshot.fromJson(fixture('snapshot_demo.json')).laptop, isNull);
    final l = Snapshot.fromJson(fixture('snapshot_demo.json')..['laptop'] = {'battery': 'x', 'media': 3}).laptop!;
    expect((l.battery, l.charging, l.media, l.clipboard, l.lastCmd), (null, null, null, null, null));
  });

  test('parses_phone_apps_and_day_start_hour', () {
    final s = Snapshot.fromJson(fixture('snapshot_demo.json'));
    expect(s.dayStartHour, 4);
    final ig = s.phoneApps!.firstWhere((a) => a.package == 'com.instagram.android');
    expect((ig.label, ig.score), ('Instagram', -2));
    expect(s.phoneScores!['com.anthropic.claude'], 2);
    expect(Snapshot.fromJson(fixture('snapshot_empty.json')).phoneApps, isEmpty);
  });

  test('phone_apps_and_day_start_hour_are_optional_and_tolerant', () {
    final old = Snapshot.fromJson(fixture('snapshot_demo.json')..remove('phone_apps')..remove('day_start_hour'));
    expect((old.phoneApps, old.phoneScores, old.dayStartHour), (null, null, null));
    final odd = Snapshot.fromJson(fixture('snapshot_demo.json')
      ..['phone_apps'] = [{'package': 'a.b', 'score': 'x'}, {'label': 'no package'}, 3, {'package': 'c.d', 'score': -1}]
      ..['day_start_hour'] = 'x');
    expect([for (final a in odd.phoneApps!) (a.package, a.label, a.score)], [('a.b', '', 0), ('c.d', '', -1)]);
    expect(odd.dayStartHour, isNull);
    expect(Snapshot.fromJson(fixture('snapshot_demo.json')..['phone_apps'] = 'nope').phoneApps, isNull);
  });

  test('parses_limits', () {
    expect(Snapshot.fromJson(fixture('snapshot_demo.json')).limits!.distractingS, 3600);
    final off = Snapshot.fromJson(fixture('snapshot_demo.json')..['limits'] = {'distracting_s': null});
    expect(off.limits, isNotNull);
    expect(off.limits!.distractingS, isNull);
    expect(Snapshot.fromJson(fixture('snapshot_demo.json')..remove('limits')).limits, isNull);
  });

  test('parses_daily', () {
    final d = Snapshot.fromJson(fixture('snapshot_demo.json')).daily!;
    expect(d, hasLength(14));
    expect((d.last.date, d.last.totalS, d.last.distractingS, d.last.unlocks, d.last.opens), ('2026-12-12', 30030, 12717, 36, 52));
    expect(Snapshot.fromJson(fixture('snapshot_demo.json')..remove('daily')).daily, isNull);
    final odd = Snapshot.fromJson(fixture('snapshot_demo.json')..['daily'] = [{'total_s': 3}, {'date': '2026-12-01', 'opens': 'x'}]);
    expect([for (final x in odd.daily!) (x.date, x.opens)], [('2026-12-01', 0)]);
  });
}
