/// Small text helpers shared by the screens.
library;

String two(int n) => n.toString().padLeft(2, '0');

String hhmm(DateTime t) => '${two(t.hour)}:${two(t.minute)}';

/// 11400 → "3h 10m", 600 → "10m".
String duration(int seconds) {
  final m = (seconds / 60).round();
  if (m < 60) return '${m}m';
  return '${m ~/ 60}h ${m % 60}m';
}

/// "just now", "5 min ago", "3 h ago", "2 days ago", or "never".
String ago(DateTime? t, [DateTime? now]) {
  if (t == null) return 'never';
  final d = (now ?? DateTime.now()).difference(t);
  if (d.inMinutes < 1) return 'just now';
  if (d.inMinutes < 60) return '${d.inMinutes} min ago';
  if (d.inHours < 48) return '${d.inHours} h ago';
  return '${d.inDays} days ago';
}
