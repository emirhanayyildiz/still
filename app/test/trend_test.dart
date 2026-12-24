import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/snapshot.dart';
import 'package:timetrack/trend.dart';

List<DayStat> days(DateTime last, int n, DayStat Function(int i, String date) f) => [
      for (var i = n - 1; i >= 0; i--)
        f(i, DateTime(last.year, last.month, last.day - i).toIso8601String().substring(0, 10)),
    ];

void main() {
  final today = DateTime(2026, 12, 14);

  test('this_week_against_the_seven_days_before', () {
    // last week 1 h distracting a day, this week 30 min; opens 10 → 12; unlocks equal
    final d = days(today, 14, (i, date) => i < 7
        ? DayStat(date, totalS: 7200, distractingS: 1800, opens: 12, unlocks: 20)
        : DayStat(date, totalS: 7200, distractingS: 3600, opens: 10, unlocks: 20));
    final t = weekTrend(d, today);
    expect((t.distracting.now, t.distracting.before), (7 * 1800, 7 * 3600));
    expect(t.distracting.delta, '↓ 50%');
    expect(t.opens.delta, '↑ 20%');
    expect(t.unlocks.delta, '= 0%');
    expect(t.total.delta, '= 0%');
    expect(t.missingDays, 0);
  });

  test('zero_baselines_never_divide', () {
    final d = days(today, 14, (i, date) => DayStat(date, totalS: i < 7 ? 60 : 0));
    final t = weekTrend(d, today);
    expect(t.total.delta, 'new');
    expect(t.distracting.delta, '—');
  });

  test('missing_days_count_as_zero_and_today_can_be_replaced', () {
    // the laptop's data stops two days ago; today comes from the phone
    final d = days(DateTime(2026, 12, 12), 14, (i, date) => DayStat(date, distractingS: 100, opens: 1));
    final t = weekTrend(d, today, todayStat: const DayStat('2026-12-14', distractingS: 900, opens: 5));
    expect(t.missingDays, 1);                               // the 13th
    expect(t.distracting.now, 5 * 100 + 900);
    expect(t.distracting.before, 7 * 100);
    expect(t.opens.now, 5 + 5);
  });

  test('month_boundaries', () {
    final d = days(DateTime(2026, 3, 2), 14, (i, date) => DayStat(date, opens: 1));
    expect(weekTrend(d, DateTime(2026, 3, 2)).missingDays, 0);
  });
}
