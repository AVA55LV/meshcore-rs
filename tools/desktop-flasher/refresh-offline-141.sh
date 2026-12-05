#!/usr/bin/env bash
# Refresh only the explicitly selected existing draft after all exact builds pass.
set -euo pipefail

[[ "$GITHUB_REPOSITORY" == 'AVA55LV/meshcore-rs' ]]
[[ "$GITHUB_REF" == 'refs/heads/ota-app-downloads-141' ]]
android_sha=$(<tools/desktop-flasher/ota-141-android-commit.txt)
[[ "$android_sha" =~ ^[0-9a-f]{40}$ ]]
tag=ota-app-v1.4.1
build="$(mktemp -d)"
trap 'rm -rf -- "$build"' EXIT
mkdir "$build/assets"

run=''
for _ in {1..48}; do
  result="$(gh api "repos/$GITHUB_REPOSITORY/actions/workflows/android-apk.yml/runs?head_sha=$android_sha&branch=ota-app&event=push&per_page=10")"
  match="$(jq -c --arg sha "$android_sha" '.workflow_runs | map(select(.head_sha == $sha and .head_branch == "ota-app" and .event == "push")) | first // empty' <<< "$result")"
  if [[ -n "$match" ]] && jq -e '.status == "completed"' <<< "$match" >/dev/null; then
    jq -e '.conclusion == "success"' <<< "$match" >/dev/null
    run="$(jq -r '.id' <<< "$match")"
    break
  fi
  sleep 30
done
[[ "$run" =~ ^[0-9]+$ ]]
gh run download "$run" --repo "$GITHUB_REPOSITORY" -n ota-app-1.4.1-Android-signed --dir "$build/android"
apk="$build/android/ota-app-1.4.1-Android.apk"
"$ANDROID_HOME/build-tools/35.0.0/apksigner" verify --print-certs "$apk"     | grep -Fx 'Signer #1 certificate SHA-256 digest: 57b53ec2a76a707a2b05da02efd2d90f859827b444035d9965b3191c1d02d018'
"$ANDROID_HOME/build-tools/35.0.0/aapt" dump badging "$apk"     | sed -n '1p' | grep -F "package: name='ru.ommesh.otg' versionCode='30' versionName='1.4.1'"
cp -- "$apk" "$build/assets/"
win=ota-app-1.4.1-Windows-x86-x64.exe
digest="$(tr -d '\r\n ' < validated/downloads-windows-unified/verified.sha256)"
[[ "$digest" =~ ^[0-9a-f]{64}$ ]]
echo "$digest  validated/downloads-windows-unified/$win" | sha256sum -c -
cp -- "validated/downloads-windows-unified/$win" "$build/assets/"
cp -- validated/downloads-desktop-universal2/MeshCore-macOS-Apple-Silicon.zip \
    "$build/assets/ota-app-1.4.1-macOS-Apple-Silicon.zip"
cp -- validated/downloads-desktop-x86_64/MeshCore-Linux-PC-x86_64.tar.gz \
    "$build/assets/ota-app-1.4.1-Linux-PC-x86_64.tar.gz"
cp -- validated/downloads-desktop-aarch64/MeshCore-Linux-Raspberry-Pi-ARM64.tar.gz \
    "$build/assets/ota-app-1.4.1-Linux-Raspberry-Pi-ARM64.tar.gz"
cp -- validated/downloads-desktop-armv7l/MeshCore-Linux-Raspberry-Pi-ARMv7-32bit.tar.gz \
    "$build/assets/ota-app-1.4.1-Linux-Raspberry-Pi-ARMv7-32bit.tar.gz"
(cd "$build/assets"; sha256sum ota-app-1.4.1-* > SHA256SUMS.txt; sha256sum -c SHA256SUMS.txt)
python3 tools/desktop-flasher/refresh_release_assets.py "$build/assets"
