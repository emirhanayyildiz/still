/// The focus modes (mirror of FocusMode.kt on the phone side): defaults and wording only.
library;

class FocusMode {
  const FocusMode(this.id, this.minutes, this.strict, this.goalHint);
  final String id;
  final int minutes;
  final bool strict;
  final String goalHint;
}

const focusModes = [
  FocusMode('SHIP', 50, false, 'what are you shipping?'),
  FocusMode('LEETCODE', 45, false, 'which problem or pattern?'),
  FocusMode('EXAM', 90, true, 'which paper or topic?'),
  FocusMode('STUDY', 50, false, 'what are you learning?'),
  FocusMode('CUSTOM', 50, false, 'what is this block for?'),
];

/// Where a fresh phone starts: SHIP (50 min, strict off).
const defaultModeId = 'SHIP';

/// Unknown or missing ids are CUSTOM, as on the phone side.
FocusMode focusModeById(String? id) => focusModes.firstWhere((m) => m.id == id, orElse: () => focusModes.last);

/// The block lengths offered for [mode]: 25 / 50 / 90 plus the mode's own default when it is not one of them.
List<int> lengthsFor(FocusMode mode, List<int> base) => ({...base, mode.minutes}.toList()..sort());

/// "SHIP · goal", or just "SHIP".
String modeTag(String mode, String? goal) {
  final g = (goal ?? '').trim();
  return g.isEmpty ? mode : '$mode · $g';
}

/// "this week: SHIP 3h 20m · EXAM 1h 30m", most minutes first; null when nothing was finished.
String? weekLine(Map<String, int> byMode) {
  final e = byMode.entries.where((e) => e.value > 0).toList()..sort((a, b) => b.value.compareTo(a.value));
  if (e.isEmpty) return null;
  String t(int m) => m < 60 ? '$m min' : '${m ~/ 60}h ${(m % 60).toString().padLeft(2, '0')}m';
  return 'this week: ${e.map((x) => '${x.key} ${t(x.value)}').join(' · ')}';
}
