#!/usr/bin/env bash
# Build the timetrack phone app without Gradle or Android Studio.
# Needs: ANDROID_HOME with "platforms;android-35" and "build-tools;35.0.0", plus a JDK (javac).
# Output: phone-app/build/timetrack.apk   Install: adb install -r phone-app/build/timetrack.apk
set -euo pipefail
cd "$(dirname "$0")"

SDK="${ANDROID_HOME:-$HOME/Android/Sdk}"
TOOLS="$SDK/build-tools/35.0.0"
PLATFORM="$SDK/platforms/android-35/android.jar"
# Signing key lives outside the repo; generated on first build.
KEYSTORE="${XDG_CONFIG_HOME:-$HOME/.config}/timetrack/phone-app.keystore"

for f in "$TOOLS/aapt2" "$TOOLS/d8" "$TOOLS/zipalign" "$TOOLS/apksigner" "$PLATFORM"; do
  [[ -e "$f" ]] || { echo "missing $f — install with sdkmanager (see README)"; exit 1; }
done

rm -rf build && mkdir -p build/classes build/dex

"$TOOLS/aapt2" link -o build/base.apk -I "$PLATFORM" --manifest AndroidManifest.xml
javac -source 11 -target 11 -encoding UTF-8 -Xlint:-options \
  -classpath "$PLATFORM" -d build/classes $(find src -name '*.java')
"$TOOLS/d8" --release --min-api 29 --lib "$PLATFORM" --output build/dex $(find build/classes -name '*.class')

cp build/base.apk build/unsigned.apk
(cd build/dex && zip -q ../unsigned.apk classes.dex)
"$TOOLS/zipalign" -f 4 build/unsigned.apk build/aligned.apk

if [[ ! -f "$KEYSTORE" ]]; then
  mkdir -p "$(dirname "$KEYSTORE")"
  keytool -genkeypair -keystore "$KEYSTORE" -alias timetrack -keyalg RSA -keysize 2048 -validity 10000 \
    -storepass timetrack -keypass timetrack -dname "CN=timetrack" >/dev/null
  chmod 600 "$KEYSTORE"
fi
"$TOOLS/apksigner" sign --ks "$KEYSTORE" --ks-pass pass:timetrack --key-pass pass:timetrack \
  --out build/timetrack.apk build/aligned.apk

echo "built $(pwd)/build/timetrack.apk"
