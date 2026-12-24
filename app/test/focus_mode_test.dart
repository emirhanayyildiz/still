import 'package:flutter_test/flutter_test.dart';
import 'package:timetrack/focus_mode.dart';

void main() {
  test('table matches the phone side', () {
    expect(focusModes.map((m) => m.id), ['SHIP', 'LEETCODE', 'EXAM', 'STUDY', 'CUSTOM']);
    expect(focusModes.map((m) => m.minutes), [50, 45, 90, 50, 50]);
    expect(focusModes.where((m) => m.strict).map((m) => m.id), ['EXAM']);
    expect(focusModeById('nope').id, 'CUSTOM');
    expect(focusModeById(null).id, 'CUSTOM');
    expect(focusModeById('EXAM').strict, true);
  });

  test('lengths add the mode default once', () {
    expect(lengthsFor(focusModeById('SHIP'), [25, 50, 90]), [25, 50, 90]);
    expect(lengthsFor(focusModeById('LEETCODE'), [25, 50, 90]), [25, 45, 50, 90]);
  });

  test('tag and week line', () {
    expect(modeTag('SHIP', ''), 'SHIP');
    expect(modeTag('SHIP', ' fix sync '), 'SHIP · fix sync');
    expect(weekLine({}), isNull);
    expect(weekLine({'SHIP': 200, 'EXAM': 90, 'STUDY': 0, 'LEET': 30}), 'this week: SHIP 3h 20m · EXAM 1h 30m · LEET 30 min');
  });
}
