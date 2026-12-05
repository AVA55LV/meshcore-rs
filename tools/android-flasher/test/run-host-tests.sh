#!/usr/bin/env bash
# Run firmware selection and verification logic on a regular JVM (no Android device).
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
serial=${1:?Pass the usb-serial-for-android checkout}
annotation=${2:?Pass the androidx.annotation jar}
json=${3:?Pass the runtime org.json jar}
android="${ANDROID_HOME:?ANDROID_HOME is required}/platforms/android-35/android.jar"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
find "$root/src" "$root/test" "$serial/usbSerialForAndroid/src/main/java" -type f -name '*.java' -print0 |
    sort -z | xargs -0 javac -encoding UTF-8 -source 8 -target 8 -cp "$json:$android:$annotation" -d "$work"
for file in "$root"/test/*Test.java; do
    test=$(basename "$file" .java)
    java -cp "$work:$json:$android:$annotation" "ru.ommesh.otg.$test"
done
