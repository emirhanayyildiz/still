/// This week against last: the last 7 logical days (today included) against the 7 before them.
library;

import 'day.dart';
import 'format.dart';
import 'snapshot.dart';

class Change {
  const Change(this.now, this.before);
  final int now, before;

  /// "↓ 14%", "↑ 3%", "= 0%", "new" (nothing before), "—" (nothing either week).
  String get delta {
    if (before == 0) return now == 0 ? '—' : 'new';
    final pct = ((now - before) * 100 / before).round();
    if (pct == 0) return '= 0%';
    return pct > 0 ? '↑ $pct%' : '↓ ${-pct}%';
  }
}

class WeekTrend {
  const WeekTrend({required this.total, required this.distracting, required this.opens, required this.unlocks,
      required this.missingDays});
  final Change total, distracting, opens, unlocks;

  /// Days of the 14 the laptop had nothing for; they count as zero.
  final int missingDays;
}

/// The trend ending on [today]; [todayStat] replaces the laptop's row for today (the phone-only day).
WeekTrend weekTrend(List<DayStat> daily, DateTime today, {DayStat? todayStat}) {
  final byDate = {for (final d in daily) d.date: d};
  if (todayStat != null) byDate[isoDate(today)] = todayStat;
  var missing = 0;
  final sums = List.generate(2, (_) => [0, 0, 0, 0]);
  for (var i = 0; i < 14; i++) {
    final d = byDate[isoDate(DateTime(today.year, today.month, today.day - i))];
    if (d == null) {
      missing++;
      continue;
    }
    final s = sums[i < 7 ? 0 : 1];
    s[0] += d.totalS;
    s[1] += d.distractingS;
    s[2] += d.opens;
    s[3] += d.unlocks;
  }
  Change c(int k) => Change(sums[0][k], sums[1][k]);
  return WeekTrend(total: c(0), distracting: c(1), opens: c(2), unlocks: c(3), missingDays: missing);
}

/// A trend row's values as text: durations for time, counts otherwise.
String trendValue(int v, {required bool seconds}) => seconds ? duration(v) : '$v';
