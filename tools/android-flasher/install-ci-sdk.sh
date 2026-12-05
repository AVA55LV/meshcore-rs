#!/usr/bin/env bash
# Install only the pinned Android SDK components needed on the CI runner.
set -euo pipefail
sdk=${1:?Pass a fresh SDK directory}
mode=${2:?Pass build or sign}
[[ "$mode" == build || "$mode" == sign ]]
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
fetch() {
    curl -fsSL --retry 3 "https://dl.google.com/android/repository/$1" -o "$1"
    printf '%s  %s\n' "$2" "$1" | sha256sum --check -
}
fetch build-tools_r35_linux.zip bd3a4966912eb8b30ed0d00b0cda6b6543b949d5ffe00bea54c04c81e1561d88
mkdir -p "$sdk/build-tools"
unzip -q build-tools_r35_linux.zip
mv android-15 "$sdk/build-tools/35.0.0"
if [[ "$mode" == build ]]; then
    fetch platform-35_r02.zip 0988cacad01b38a18a47bac14a0695f246bc76c1b06c0eeb8eb0dc825ab0c8e0
    mkdir -p "$sdk/platforms"
    unzip -q platform-35_r02.zip -d platform
    mapfile -t roots < <(find platform -mindepth 1 -maxdepth 1 -type d)
    [[ "${#roots[@]}" == 1 && -s "${roots[0]}/android.jar" ]]
    mv "${roots[0]}" "$sdk/platforms/android-35"
fi
