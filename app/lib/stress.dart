/// Stress taps and urge records with their auto-attached context, as read over the engine channel.
/// Kept on the phone only; a later weekly view reads these lists.
library;

/// The three one-tap levels, in order.
const stressLevels = ['calm', 'ok', 'stressed'];

/// The optional causes offered after a tap.
const stressCauses = ['sleep', 'deadline', 'stuck', 'tired', 'hungry', "don't know"];

/// What was going on when the record was logged; null means unknown.
class LogContext {
  const LogContext({
    this.inSession = false,
    this.mode,
    this.minutesIn,
    this.app,
    this.scrolls,
    this.screenMin,
    this.blockMode,
    this.blockMin,
    this.blockStartedAt,
    this.quietMin,
  });

  final bool inSession;

  /// Focus mode id of the running block (SHIP, ...), null when none was running.
  final String? mode;
  final int? minutesIn;

  /// Package name of the app in front.
  final String? app;
  final int? scrolls;
  final int? screenMin;

  /// The block that had just finished, when the record is about how it felt.
  final String? blockMode;
  final int? blockMin;
  final DateTime? blockStartedAt;

  /// Minutes of the night's longest stretch with no app in front.
  final int? quietMin;

  factory LogContext.fromMap(Object? m) {
    if (m is! Map) return const LogContext();
    int? n(String k) => (m[k] as num?)?.toInt();
    return LogContext(
      inSession: m['inSession'] == true,
      mode: m['mode'] as String?,
      minutesIn: n('minutesIn'),
      app: m['app'] as String?,
      scrolls: n('scrolls'),
      screenMin: n('screenMin'),
      blockMode: m['blockMode'] as String?,
      blockMin: n('blockMin'),
      blockStartedAt: n('blockStartMs') == null ? null : DateTime.fromMillisecondsSinceEpoch(n('blockStartMs')!),
      quietMin: n('quietMin'),
    );
  }
}

class StressEntry {
  const StressEntry({required this.id, required this.at, required this.level, this.cause, this.context = const LogContext()});
  final int id;
  final DateTime at;
  final String level;
  final String? cause;
  final LogContext context;

  StressEntry withCause(String? c) => StressEntry(id: id, at: at, level: level, cause: c, context: context);

  factory StressEntry.fromMap(Map<Object?, Object?> m) => StressEntry(
        id: (m['id'] as num).toInt(),
        at: DateTime.fromMillisecondsSinceEpoch((m['timeMs'] as num).toInt()),
        level: m['level'] as String? ?? 'ok',
        cause: m['cause'] as String?,
        context: LogContext.fromMap(m['context']),
      );
}

/// One urge (a pause screen shown) with its context.
class UrgeRecord {
  const UrgeRecord({
    required this.id,
    required this.at,
    required this.pkg,
    required this.label,
    required this.outcome,
    this.seconds = 0,
    this.tag,
    this.context = const LogContext(),
  });
  final int id;
  final DateTime at;
  final String pkg, label;

  /// `closed`, `opened` or `left`.
  final String outcome;
  final int seconds;
  final String? tag;
  final LogContext context;

  factory UrgeRecord.fromMap(Map<Object?, Object?> m) => UrgeRecord(
        id: (m['id'] as num).toInt(),
        at: DateTime.fromMillisecondsSinceEpoch((m['timeMs'] as num).toInt()),
        pkg: m['pkg'] as String? ?? '',
        label: m['label'] as String? ?? '',
        outcome: m['outcome'] as String? ?? 'left',
        seconds: (m['seconds'] as num?)?.toInt() ?? 0,
        tag: m['tag'] as String?,
        context: LogContext.fromMap(m['context']),
      );
}
