import 'package:flutter/material.dart';

/// The only colours the app uses: black, white and greys.
abstract final class Mono {
  static const black = Color(0xFF000000);
  static const white = Color(0xFFFFFFFF);
  static const text = Color(0xFFE9E9EA);
  static const mid = Color(0xFF8B8B90);
  static const dim = Color(0xFF47474B);
  static const cell = Color(0xFF1A1A1C);
  static const line = Color(0xFF111113);
  static const border = Color(0xFF2A2A2E);
}

const _square = RoundedRectangleBorder(borderRadius: BorderRadius.zero);

/// Bare black theme in JetBrains Mono; buttons are square outlines, the filled one inverted.
ThemeData monoTheme() {
  final base = ThemeData(
    brightness: Brightness.dark,
    useMaterial3: true,
    fontFamily: 'JetBrainsMono',
    colorScheme: const ColorScheme.dark(
      surface: Mono.black,
      onSurface: Mono.text,
      primary: Mono.white,
      onPrimary: Mono.black,
      secondary: Mono.mid,
      onSecondary: Mono.black,
      error: Mono.white,
      onError: Mono.black,
      outline: Mono.border,
    ),
    scaffoldBackgroundColor: Mono.black,
    splashFactory: NoSplash.splashFactory,
    highlightColor: Colors.transparent,
  );
  final textStyle = WidgetStatePropertyAll(const TextStyle(fontFamily: 'JetBrainsMono', fontSize: 12, letterSpacing: 1.2));
  return base.copyWith(
    textTheme: base.textTheme.apply(fontFamily: 'JetBrainsMono', bodyColor: Mono.text, displayColor: Mono.white),
    filledButtonTheme: FilledButtonThemeData(
      style: ButtonStyle(
        shape: const WidgetStatePropertyAll(_square),
        backgroundColor: WidgetStateProperty.resolveWith((s) => s.contains(WidgetState.disabled) ? Mono.cell : Mono.white),
        foregroundColor: WidgetStateProperty.resolveWith((s) => s.contains(WidgetState.disabled) ? Mono.dim : Mono.black),
        textStyle: textStyle,
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: ButtonStyle(
        shape: const WidgetStatePropertyAll(_square),
        side: const WidgetStatePropertyAll(BorderSide(color: Mono.border)),
        foregroundColor: const WidgetStatePropertyAll(Mono.text),
        textStyle: textStyle,
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: ButtonStyle(foregroundColor: const WidgetStatePropertyAll(Mono.mid), textStyle: textStyle),
    ),
    inputDecorationTheme: const InputDecorationTheme(
      border: UnderlineInputBorder(borderSide: BorderSide(color: Mono.border)),
      enabledBorder: UnderlineInputBorder(borderSide: BorderSide(color: Mono.border)),
      focusedBorder: UnderlineInputBorder(borderSide: BorderSide(color: Mono.white)),
      labelStyle: TextStyle(color: Mono.dim),
      errorStyle: TextStyle(color: Mono.white),
    ),
    textSelectionTheme: const TextSelectionThemeData(cursorColor: Mono.white),
    dividerColor: Mono.line,
  );
}
