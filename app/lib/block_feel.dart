/// "How did that block feel?": plain counts over the logged answers. No percentages, no scores, no
/// advice. Only taps about a finished block count; old one-tap entries are left out.
library;

import 'focus_mode.dart';
import 'stress.dart';

/// "Recent" means this many blocks.
const _recent = 5;

/// Fewer blocks of a mode than this say nothing yet; also the least each side of a comparison needs.
const _enough = 3;

/// A night with less phone quiet than this counts as short.
const _shortNightMin = 6 * 60;

/// The answers about blocks, oldest block first.
List<StressEntry> _blocks(List<StressEntry> all) {
  DateTime began(StressEntry e) => e.context.blockStartedAt ?? e.at;
  return all.where((e) => e.context.blockMode != null).toList()..sort((a, b) => began(a).compareTo(began(b)));
}

int _stressed(Iterable<StressEntry> list) => list.where((e) => e.level == 'stressed').length;

String _count(Iterable<StressEntry> list) => 'stressed ${_stressed(list)} of ${list.length}';

List<StressEntry> _last(List<StressEntry> list) => list.length <= _recent ? list : list.sublist(list.length - _recent);

/// The one line shown back after a tap on a [mode] block.
String feelLine(List<StressEntry> all, String mode) {
  final mine = _blocks(all).where((e) => e.context.blockMode == mode).toList();
  if (mine.length < _enough) return 'logged. patterns show after a few blocks';
  final last = _last(mine);
  return '$mode: stressed after ${_stressed(last)} of your last ${last.length} blocks';
}

/// The closed Focus row's numbers; null until a block is logged.
String? feltHeadline(List<StressEntry> all) {
  final blocks = _blocks(all);
  if (blocks.isEmpty) return null;
  final last = _last(blocks);
  return 'stressed ${_stressed(last)} of last ${last.length}';
}

List<String> feltByMode(List<StressEntry> all) {
  final blocks = _blocks(all);
  return [
    for (final m in focusModes)
      if (blocks.any((e) => e.context.blockMode == m.id))
        '${m.id}: ${_count(blocks.where((e) => e.context.blockMode == m.id))}',
  ];
}

/// By the hour the block started.
List<String> feltByTime(List<StressEntry> all) {
  const parts = [
    ('morning (05–12)', 5, 12),
    ('afternoon (12–17)', 12, 17),
    ('evening (17–22)', 17, 22),
    ('night (22–05)', 22, 5),
  ];
  final blocks = _blocks(all);
  final out = <String>[];
  for (final (name, from, to) in parts) {
    final there = blocks.where((e) {
      final h = (e.context.blockStartedAt ?? e.at).hour;
      return from < to ? h >= from && h < to : h >= from || h < to;
    });
    if (there.isNotEmpty) out.add('$name: ${_count(there)}');
  }
  return out;
}

/// After little phone quiet against the other nights; empty until both sides have enough.
List<String> feltByQuiet(List<StressEntry> all) {
  final known = _blocks(all).where((e) => e.context.quietMin != null);
  final short = known.where((e) => e.context.quietMin! < _shortNightMin);
  final other = known.where((e) => e.context.quietMin! >= _shortNightMin);
  if (short.length < _enough || other.length < _enough) return const [];
  return ['phone quiet under 6 h: ${_count(short)}', 'other nights: ${_count(other)}'];
}

/// Last night's phone quiet, as stored with the newest tap made today; null when there is none.
String? lastNightQuiet(List<StressEntry> all, DateTime now) {
  final today = all
      .where((e) => e.context.quietMin != null && e.at.year == now.year && e.at.month == now.month && e.at.day == now.day)
      .toList()
    ..sort((a, b) => a.at.compareTo(b.at));
  if (today.isEmpty) return null;
  final min = today.last.context.quietMin!;
  final text = min < 60 ? '$min min' : '${min ~/ 60} h ${(min % 60).toString().padLeft(2, '0')} min';
  return 'last night: phone quiet $text';
}
