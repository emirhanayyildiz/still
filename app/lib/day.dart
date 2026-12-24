/// The logical day on the phone, so Today can tell a snapshot from today from one the laptop
/// left behind, and the phone's own numbers for a day the laptop has not seen.
library;

import 'engine.dart';
import 'format.dart';
import 'snapshot.dart';

/// yyyy-mm-dd of a local date.
String isoDate(DateTime d) => '${d.year}-${two(d.month)}-${two(d.day)}';

/// The logical day `now` falls in: days start at [startHour] local time (the laptop's
/// `day_start_hour`; 0 = midnight).
DateTime logicalDate(DateTime now, int startHour) {
  final shifted = now.subtract(Duration(hours: startHour));
  return DateTime(shifted.year, shifted.month, shifted.day);
}

/// When the logical day holding `now` started.
DateTime dayStart(DateTime now, int startHour) {
  final d = logicalDate(now, startHour);
  return DateTime(d.year, d.month, d.day, startHour);
}

/// The day rule a snapshot uses, midnight when it does not say.
int startHourOf(Snapshot? s) => s?.dayStartHour ?? 0;

/// True when the snapshot's `today` is the phone's current logical day.
bool isFromToday(Snapshot s, DateTime now) => s.today.date == isoDate(logicalDate(now, startHourOf(s)));

/// Seconds of [apps] whose score passes [pick]; null without scores (unknown, not zero).
int? scoredSeconds(List<AppUsage> apps, Map<String, int>? scores, bool Function(int score) pick) {
  if (scores == null) return null;
  var s = 0;
  for (final a in apps) {
    if (pick(scores[a.package] ?? 0)) s += a.seconds;
  }
  return s;
}

int? distractingOf(List<AppUsage> apps, Map<String, int>? scores) => scoredSeconds(apps, scores, (s) => s < 0);
int? productiveOf(List<AppUsage> apps, Map<String, int>? scores) => scoredSeconds(apps, scores, (s) => s > 0);

/// The default distracting line when the laptop has not sent one: an hour.
const defaultDistractingLimitS = 3600;

/// Today's distracting line in seconds, or null when the laptop turned it off.
int? distractingLimitS(Snapshot? s) => s?.limits == null ? defaultDistractingLimitS : s!.limits!.distractingS;

/// "1h line · 23m left" or "past your 1h line" (the line itself in whole minutes or hours).
String limitNote(int distractingS, int limitS) {
  final line = limitS % 3600 == 0 ? '${limitS ~/ 3600}h' : duration(limitS);
  return distractingS >= limitS ? 'past your $line line' : '$line line · ${duration(limitS - distractingS)} left';
}
