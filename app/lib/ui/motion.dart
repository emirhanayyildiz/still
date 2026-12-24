import 'package:flutter/widgets.dart';

/// False when Android's "Remove animations" is on: show final states, start no timers.
bool motionOn(BuildContext c) => !MediaQuery.disableAnimationsOf(c);

/// The one easing curve: fast out, soft landing.
const Curve kEase = Cubic(0.2, 0.8, 0.2, 1);
