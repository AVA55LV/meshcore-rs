#!/usr/bin/env bash
# Create a new GitHub draft only after the six exact tested artifacts exist.
set -euo pipefail

[[ "$GITHUB_REPOSITORY" == 'AVA55LV/meshcore-rs' ]]
[[ "$GITHUB_REF" == 'refs/heads/ota-app-downloads-141' ]]
android_sha=$(<tools/desktop-flasher/ota-141-android-commit.txt)
[[ "$android_sha" =~ ^[0-9a-f]{40}$ ]]
tag=ota-app-v1.4.1
build="$(mktemp -d)"
trap 'rm -rf -- "$build"' EXIT
mkdir "$build/assets"

# Refuse to alter an existing draft, published release, or tag with this name.
if [[ -n "$(gh api --paginate "repos/$GITHUB_REPOSITORY/releases?per_page=100" --jq ".[] | select(.tag_name == \"$tag\") | .id")" ]]; then
  echo "This release already exists; no change made." >&2
  exit 1
fi
if [[ -n "$(gh api "repos/$GITHUB_REPOSITORY/git/matching-refs/tags/$tag" --jq ".[] | select(.ref == \"refs/tags/$tag\") | .ref")" ]]; then
  echo "This tag already exists; no change made." >&2
  exit 1
fi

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
gh release create "$tag" "$build"/assets/* --repo "$GITHUB_REPOSITORY" --target "$GITHUB_SHA" \
    --draft --title 'ota-app 1.4.1' --notes-file tools/ota-app/RELEASE-1.4.1.md
receipt="$(gh api --paginate "repos/$GITHUB_REPOSITORY/releases?per_page=100" --jq ".[] | select(.tag_name == \"$tag\")")"
jq -e --arg sha "$GITHUB_SHA" '.draft == true and .target_commitish == $sha and (.assets | length) == 7' <<< "$receipt" >/dev/null
for path in "$build"/assets/*; do
    sum=$(sha256sum "$path" | cut -d' ' -f1)
    jq -e --arg name "$(basename "$path")" --arg digest "sha256:$sum" \
        '.assets | any(.name == $name and .digest == $digest and .state == "uploaded")' <<< "$receipt" >/dev/null
done
jq -r '.html_url' <<< "$receipt"
