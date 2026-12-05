#!/usr/bin/env bash
# Build the unsigned, aligned APK. Signing is a separate job.
set -euo pipefail

src=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
sdk=${ANDROID_HOME:?ANDROID_HOME is required}
serial=${1:?Pass the usb-serial-for-android checkout}
annotation=${2:?Pass the androidx.annotation jar}
out=${3:?Pass the output APK path}
android="$sdk/platforms/android-35/android.jar"
bt="$sdk/build-tools/35.0.0"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$work/classes" "$(dirname "$out")"
find "$src/src" "$serial/usbSerialForAndroid/src/main/java" -type f -name '*.java' -print0 |
    sort -z | xargs -0 "${JAVAC:-javac}" -encoding UTF-8 -source 8 -target 8 \
        -cp "$android:$annotation" -d "$work/classes"
jar cf "$work/classes.jar" -C "$work/classes" .
"$bt/d8" --min-api 23 --lib "$android" --classpath "$annotation" --output "$work" "$work/classes.jar"
"$bt/aapt2" compile --dir "$src/res" -o "$work/res.zip"
"$bt/aapt2" link --manifest "$src/AndroidManifest.xml" -I "$android" -o "$work/raw.apk" "$work/res.zip"
jar uf "$work/raw.apk" -C "$work" classes.dex -C "$src" assets
"$bt/zipalign" -f -p 4 "$work/raw.apk" "$out"
"$bt/zipalign" -c -p 4 "$out"
unzip -tq "$out"
"$bt/aapt2" dump badging "$out" > "$work/package.txt"
grep -q "^package: name='ru.ommesh.otg' " "$work/package.txt"
