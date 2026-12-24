import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/day.dart';
import 'package:timetrack/engine.dart';

void main() {
  test('logical_day_starts_at_the_start_hour', () {
    expect(logicalDate(DateTime(2026, 12, 14, 3, 59), 4), DateTime(2026, 12, 13));
    expect(logicalDate(DateTime(2026, 12, 14, 4), 4), DateTime(2026, 12, 14));
    expect(logicalDate(DateTime(2026, 12, 14, 0, 1), 0), DateTime(2026, 12, 14));
    expect(dayStart(DateTime(2026, 12, 14, 2), 4), DateTime(2026, 12, 13, 4));
    expect(dayStart(DateTime(2026, 12, 14, 23), 4), DateTime(2026, 12, 14, 4));
    expect(isoDate(DateTime(2026, 3, 5)), '2026-03-05');
  });

  test('scored_seconds_need_scores', () {
    const apps = [AppUsage('ig', 600), AppUsage('claude', 300), AppUsage('new', 100)];
    final scores = {'ig': -2, 'claude': 2};
    expect(distractingOf(apps, scores), 600);
    expect(productiveOf(apps, scores), 300);               // unknown apps score 0
    expect(distractingOf(apps, null), isNull);
  });

  test('limit_note', () {
    expect(limitNote(1380, 3600), '1h line · 37m left');
    expect(limitNote(3600, 3600), 'past your 1h line');
    expect(limitNote(3720, 2700), 'past your 45m line');
    expect(limitNote(0, 5400), '1h 30m line · 1h 30m left');
  });
}
