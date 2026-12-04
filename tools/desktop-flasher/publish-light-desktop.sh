#!/usr/bin/env bash
# Task-specific publisher: run only with authorization and the Actions lock.
set -Eeuo pipefail
export GH_REPO=AVA55LV/meshcore-rs
tag=ota-app-v1.4.0
rel=468743761
source_run=47375355783
source_sha=ee9fd2f12ec83a5abd69a51773e3275554f76756
run_id="${GITHUB_RUN_ID:?requires the serialized release workflow}"
attempt="${GITHUB_RUN_ATTEMPT:?}"
[[ $run_id =~ ^[0-9]+$ && $attempt =~ ^[0-9]+$ ]]
[[ ${GITHUB_REPOSITORY:-} == "$GH_REPO" && ${GITHUB_REF:-} == refs/heads/ota-app-android-draft-140 ]]
nonce="light-$run_id-$attempt"
work=$(mktemp -d)
api="repos/$GH_REPO"
live="$work/live.json"
fetch() { gh api "$api/releases/$rel" > "$live"; }
relabel() { gh api --method PATCH "$api/releases/assets/$1" -f "name=$2" >/dev/null; }
declare -a oldids=() stageids=() staged=() final=() backup=() hashes=()
notes_started=0
verified=0
cleanup() {
  local rc=$? i asset
  trap - EXIT
  if (( rc != 0 && verified == 0 )); then
    echo "Publication failed; restoring exact prior public filenames and notes." >&2
    for ((i=${#final[@]}-1;i>=0;i--)); do
      if [[ -n ${stageids[i]:-} && -n ${oldids[i]:-} ]]; then
        # Determine actual remote state even if the previous PATCH failed locally.
        if fetch; then
          asset=$(jq -r --argjson id "${stageids[i]}" '.assets[]|select(.id==$id)|.name' "$live")
          if [[ $asset == "${final[i]}" ]]; then
            relabel "${stageids[i]}" "${staged[i]}" || echo "Manual recovery: stage ${stageids[i]}" >&2
          fi
          asset=$(jq -r --argjson id "${oldids[i]}" '.assets[]|select(.id==$id)|.name' "$live")
          if [[ $asset == "${backup[i]}" ]]; then
            relabel "${oldids[i]}" "${final[i]}" || echo "Manual recovery: backup ${oldids[i]}" >&2
          fi
        fi
      fi
    done
    if (( notes_started )); then
      gh release edit "$tag" --notes-file "$work/old.md" || echo "Manual recovery: original notes" >&2
    fi
    echo "Staged uploads, if any, were left for inspection; no backup deletions occurred." >&2
  fi
  rm -rf "$work"
  exit "$rc"
}
trap cleanup EXIT
check_release() {
  jq -e --arg tag "$tag" --argjson id "$rel" '
    .tag_name==$tag and .id==$id and .draft==false and .prerelease==false and .immutable==false
  ' "$live" >/dev/null
}
asset() {
  local n="$1" d="$2" i="${3:-0}"
  jq -er --arg n "$n" --arg d "sha256:$d" --argjson i "$i" '
    [.assets[] | select(.state=="uploaded" and .name==$n and .digest==$d and ($i==0 or .id==$i))] |
    select(length==1) | .[0].id
  ' "$live"
}
snapshot_untouched() {
  jq -r --argjson names "$names_json" --arg nonce "$nonce" '
    .assets[] | .name as $name | select(($names | index($name)) == null)
    | select((.name | startswith("staged-"+$nonce+"-") or startswith("backup-"+$nonce+"-")) | not)
    | [.id,.name,.digest,.state] | @tsv
  ' "$live" | sort
}
linux_only="${PUBLISH_LINUX_ONLY:-0}"
[[ $linux_only == 0 || $linux_only == 1 ]]
alternate_run="${MAC_ALT_RUN:-}"
alternate_sha="${MAC_ALT_SHA:-}"
ci_url="https://github.com/$GH_REPO/actions/runs/$source_run"
gh api "$api/actions/runs/$source_run" > "$work/source.json"
jq -e --arg sha "$source_sha" '
  .head_sha==$sha and .head_branch=="ota-app-android-draft-140" and
  .path==".github/workflows/ota-light-desktop-candidates.yml" and .run_attempt==1 and .event=="push"
' "$work/source.json" >/dev/null
gh api "$api/actions/runs/$source_run/jobs?per_page=100" > "$work/source-jobs.json"
jq -e '
  .total_count==5 and ([.jobs[]|select(.name=="verify_mac_arm")]|length)==1 and
  ([.jobs[] | select(.name | startswith("candidates (")) |
    select(.status=="completed" and .conclusion=="success") | .name] | sort) == ([
      "candidates (macos-15-intel, universal2, macOS-Apple-Silicon.zip)",
      "candidates (ubuntu-22.04, x86_64, Linux-PC-x86_64.tar.gz)",
      "candidates (ubuntu-22.04-arm, aarch64, Linux-Raspberry-Pi-ARM64.tar.gz)",
      "candidates (ubuntu-24.04-arm, armv7l, Linux-Raspberry-Pi-ARMv7-32bit.tar.gz)"
  ] | sort)
' "$work/source-jobs.json" >/dev/null
if [[ $linux_only == 0 ]]; then
  if jq -e '.status=="completed" and .conclusion=="success"' "$work/source.json" >/dev/null &&
     jq -e 'all(.jobs[]; .status=="completed" and .conclusion=="success")' "$work/source-jobs.json" >/dev/null; then
    :
  else
    # The only authorized alternate explicitly reuses the same universal archive.
    jq -e 'any(.jobs[]; .name=="verify_mac_arm" and
      (.status=="queued" or .status=="in_progress" or .status=="waiting" or .status=="pending") and
      .conclusion==null)' "$work/source-jobs.json" >/dev/null
    [[ $alternate_run == 47378904256 && $alternate_sha == 51a080a9828d698d8b097f7a029f024c4d517138 ]]
    alternate_path=.github/workflows/ota-light-desktop-mac-arm-verify.yml
    gh api "$api/actions/runs/$alternate_run" | jq -e --arg sha "$alternate_sha" --arg path "$alternate_path" '
      .head_sha==$sha and .head_branch=="ota-app-android-draft-140" and .path==$path and
      .run_attempt==1 and .event=="push" and .status=="completed" and .conclusion=="success"
    ' >/dev/null
    gh api "$api/actions/runs/$alternate_run/jobs?per_page=100" |
      jq -e '.total_count==1 and (.jobs|length)==1 and
        all(.jobs[]; .name=="verify_mac_arm" and .status=="completed" and .conclusion=="success")' >/dev/null
    gh api -H 'Accept: application/vnd.github.raw+json' "$api/contents/$alternate_path?ref=$alternate_sha" > "$work/mac-alt.yml"
    grep -Eq '^ +run-id: 47375355783$' "$work/mac-alt.yml"
    grep -Eq '^ +name: light-desktop-universal2$' "$work/mac-alt.yml"
    grep -Fq 'arch -arm64 unpacked/MeshCore.app/Contents/MacOS/MeshCore --smoke-test' "$work/mac-alt.yml"
    ci_url="https://github.com/$GH_REPO/actions/runs/$alternate_run"
  fi
fi
gh api "$api/actions/runs/$source_run/artifacts?per_page=100" > "$work/artifacts.json"
jq -e '.total_count==4' "$work/artifacts.json" >/dev/null
# Artifact name, build package suffix, pinned artifact ID/digest, old live asset ID/digest.
while read -r arch suffix aid adigest oid odigest; do
  [[ $linux_only != 1 || $arch != universal2 ]] || continue
  i=${#final[@]}
  source="MeshCore-$suffix"
  final[i]="ota-app-1.4.0-$suffix"
  staged[i]="staged-$nonce-${final[i]}"
  backup[i]="backup-$nonce-${final[i]}"
  oldids[i]="$oid"
  printf '%s\t%s\t%s\n' "$oid" "${final[i]}" "$odigest" >> "$work/old-unix.tsv"
  jq -e --arg a "light-desktop-$arch" --arg d "sha256:$adigest" --argjson aid "$aid" '
    [.artifacts[] | select(.name==$a and .id==$aid and .digest==$d and .expired==false)]|length==1
  ' "$work/artifacts.json" >/dev/null
  dest="$work/download-$arch"
  gh run download "$source_run" --name "light-desktop-$arch" --dir "$dest"
  [[ -f "$dest/$source" && ! -L "$dest/$source" ]]
  [[ $(find "$dest" -mindepth 1 | wc -l) -eq 1 ]]
  python3 - "$dest/$source" "$arch" <<'PY'
import os, struct, sys, tarfile, zipfile
name, arch = sys.argv[1:]
def check(names):
    assert len(names)==len(set(names)), "duplicate archive names"
    for item in names:
        assert not item.startswith("/") and ".." not in item.split("/"), item
if arch == "universal2":
    with zipfile.ZipFile(name) as z:
        check(z.namelist())
        assert z.testzip() is None
        assert "MeshCore.app/Contents/Info.plist" in z.namelist()
        exe = z.getinfo("MeshCore.app/Contents/MacOS/MeshCore")
        assert (exe.external_attr >> 16) & 0o111
        data = z.read(exe)[:128]
        magic, count = struct.unpack_from(">II", data)
        assert magic in (0xcafebabe,0xcafebabf) and 2 <= count <= 4
        stride = 20 if magic == 0xcafebabe else 32
        cpu = {struct.unpack_from(">I",data,8+i*stride)[0] for i in range(count)}
        assert {0x1000007,0x100000c} <= cpu  # x86_64, arm64
        assert any(p.startswith("MeshCore.app/Contents/Frameworks/") for p in z.namelist())
else:
    with tarfile.open(name,"r:gz") as t:
        all_names=t.getnames()
        check(all_names)
        assert any(p.startswith("_internal/") for p in all_names)
        exe=t.getmember("MeshCore")
        assert exe.isfile() and exe.mode & 0o111
        header=t.extractfile(exe).read(20)
        assert header[:4] == b"\x7fELF" and header[5] == 1
        assert int.from_bytes(header[18:20],"little")=={"x86_64":62,"aarch64":183,"armv7l":40}[arch]
        assert header[4] == (1 if arch=="armv7l" else 2)
PY
  mv "$dest/$source" "$work/${staged[i]}"
  hashes[i]=$(sha256sum "$work/${staged[i]}" | cut -d' ' -f1)
done <<'PINNED'
universal2 macOS-Apple-Silicon.zip 15861216871 6d25618afe1f27d780794b94e93ae6e2dc5517fb4d984274e01cc1fd068398c2 831804115 1ff6a708ef6cebb90000d64880e320a87cfe3f7ae01960de9e0999775f39d894
x86_64 Linux-PC-x86_64.tar.gz 15861436249 ed0fc76922e02922b0e984a86950e392bebaba351022310a61fca93100a519b5 831803590 a12cf3c2ec54e6ae6027d905e9431fe77af84b4e5c9c4224544e475982ca2694
aarch64 Linux-Raspberry-Pi-ARM64.tar.gz 15861111538 16fcc285ed183f1c3982939d98d8c56fd2266ac8ac19d74893692cd852d68012 831803705 d93ac9abc5e5eda275b54edd0f4be02f291c659ffc3c412ff53d8892a7be4bb1
armv7l Linux-Raspberry-Pi-ARMv7-32bit.tar.gz 15862297945 5cbec784f284f7a1d73735018a8e6709df4ef2a8b8be3b9560f76bcef2bfd2ba 831803869 afd3181956abda77b87bf69f1f8cbee477b26e5dc69f0ba5fd91f464d5b9e071
PINNED
sums_i=${#final[@]}
final[sums_i]=SHA256SUMS.txt
staged[sums_i]="staged-$nonce-${final[sums_i]}"
backup[sums_i]="backup-$nonce-${final[sums_i]}"
names_json=$(printf '%s\n' "${final[@]}" | jq -Rn '[inputs]')
fetch
check_release
jq -e --arg nonce "$nonce" '
  all(.assets[]; .state=="uploaded" and (.digest|test("^sha256:[0-9a-f]{64}$")) and
      (.name|test("^[A-Za-z0-9_.-]+$")) and
      (.name | startswith("staged-") or startswith("backup-") | not))
' "$live" >/dev/null
asset ota-app-1.4.0-Android.apk 0a97570ad2689da55d108cc39eca844f7b4bc7085c1cde44e625d62e2f0a75ee 831685308 >/dev/null
jq -e '[.assets[] | select(.name=="ota-app-1.4.0-Windows-x86-x64.exe" and .state=="uploaded" and
 (.digest|test("^sha256:[0-9a-f]{64}$")))] | length==1' "$live" >/dev/null
if [[ $linux_only == 1 ]]; then
  asset ota-app-1.4.0-macOS-Apple-Silicon.zip 1ff6a708ef6cebb90000d64880e320a87cfe3f7ae01960de9e0999775f39d894 831804115 >/dev/null
fi
while IFS=$'\t' read -r id name digest; do asset "$name" "$digest" "$id" >/dev/null; done < "$work/old-unix.tsv"
oldids[sums_i]=$(jq -er '[.assets[]|select(.name=="SHA256SUMS.txt")]|select(length==1)|.[0].id' "$live")
prior_sums=$(jq -er --argjson id "${oldids[sums_i]}" '.assets[]|select(.id==$id)|.digest|sub("^sha256:";"")' "$live")
cp "$live" "$work/prior.json"
snapshot_untouched > "$work/other"
jq -r '.body' "$live" > "$work/old.md"
python3 - "$work/old.md" "$work/new.md" "$linux_only" "$ci_url" <<'PY'
import sys
from pathlib import Path
src,dst=map(Path,sys.argv[1:3])
linux_only=sys.argv[3]=="1"
ci=sys.argv[4]
old=src.read_bytes()
needle="## Что нового".encode()
android="## Важно для Android".encode()
assert old.count(needle)==1 and old.count(android)==1 and old.index(android)<old.index(needle)
assert "другим ключом".encode() in old and "подписанный APK".encode() in old
title=("## Linux и Raspberry Pi: облегчённый запуск" if linux_only else
       "## macOS, Linux и Raspberry Pi: облегчённый запуск")
assert title.encode() not in old
usage=("Не отделяйте `MeshCore` от папки `_internal`." if linux_only else
       "На macOS сохраните пакет `MeshCore.app` целиком, на Linux не отделяйте\n"
       "`MeshCore` от папки `_internal`.")
validated=(
    "Эти сборки проверены в [GitHub Actions](https://github.com/AVA55LV/meshcore-rs/actions/runs/47375355783):\n"
    "Linux x86-64 и ARM64, Linux ARMv7 (эмуляция). Архив macOS в этом обновлении не менялся."
    if linux_only else
    "Сборки проверены в [GitHub Actions](https://github.com/AVA55LV/meshcore-rs/actions/runs/47375355783):\n"
    f"macOS Intel и [Apple Silicon]({ci}), Linux x86-64 и ARM64, Linux ARMv7 (эмуляция)."
)
note=f"""{title}

Распакуйте архив один раз и запускайте приложение из распакованной папки.
{usage} При каждом запуске приложение больше
не распаковывает движок во временную папку. Поиск USB-устройств
выполняется в фоне и не задерживает открытие окна.

{validated}
Испытания прошивки реальных плат и работы на физических Raspberry Pi
этот прогон не заменяет. Номер основного выпуска остаётся 1.4.0.
\n""".encode()
# Preserve the release's newline style and all existing text byte-for-byte.
if b"\r\n" in old:
    note=note.replace(b"\n",b"\r\n")
dst.write_bytes(old.replace(needle,note+needle,1))
PY
# Construct next manifest from live unchanged assets (including any Windows Legacy).
awk -F '\t' '{ sub(/^sha256:/,"",$3); print $3 "  " $2 }' "$work/other" > "$work/${staged[sums_i]}"
for ((i=0;i<sums_i;i++)); do
  printf '%s  %s\n' "${hashes[i]}" "${final[i]}" >> "$work/${staged[sums_i]}"
done
LC_ALL=C sort -k2 -o "$work/${staged[sums_i]}" "$work/${staged[sums_i]}"
hashes[sums_i]=$(sha256sum "$work/${staged[sums_i]}" | cut -d' ' -f1)
for i in "${!final[@]}"; do gh release upload "$tag" "$work/${staged[i]}"; done
fetch
check_release
snapshot_untouched > "$work/other-current"
cmp "$work/other" "$work/other-current"
for i in "${!final[@]}"; do stageids[i]=$(asset "${staged[i]}" "${hashes[i]}"); done
# Recheck release body and old asset IDs after staging, before any rename.
jq -r '.body' "$live" | cmp "$work/old.md" -
while IFS=$'\t' read -r id name digest; do asset "$name" "$digest" "$id" >/dev/null; done < "$work/old-unix.tsv"
asset "${final[sums_i]}" "$prior_sums" "${oldids[sums_i]}" >/dev/null
for i in "${!final[@]}"; do
  relabel "${oldids[i]}" "${backup[i]}"
  relabel "${stageids[i]}" "${final[i]}"
done
notes_started=1
gh release edit "$tag" --notes-file "$work/new.md"
verify_new() {
  fetch
  check_release
  snapshot_untouched > "$work/other-current"
  cmp "$work/other" "$work/other-current"
  for i in "${!final[@]}"; do asset "${final[i]}" "${hashes[i]}" "${stageids[i]}" >/dev/null; done
  # API gives the whole body; tolerate only the CLI/API final-newline normalization.
  jq -r '.body' "$live" > "$work/live.md"
  python3 - "$work/new.md" "$work/live.md" <<'PY'
from pathlib import Path
import sys
a,b=map(Path,sys.argv[1:]); assert a.read_bytes().rstrip(b"\r\n")==b.read_bytes().rstrip(b"\r\n")
PY
}
verify_new
for i in "${!final[@]}"; do
  d=$(jq -er --argjson id "${oldids[i]}" '.assets[] | select(.id==$id) | .digest | sub("^sha256:";"")' "$work/prior.json")
  asset "${backup[i]}" "$d" "${oldids[i]}" >/dev/null
done
# Commit point: never attempt rollback during cleanup of superseded files.
verified=1
for i in "${!final[@]}"; do gh api --method DELETE "$api/releases/assets/${oldids[i]}" >/dev/null; done
verify_new
jq -e --arg nonce "$nonce" 'all(.assets[]; .name | (startswith("backup-"+$nonce+"-") or startswith("staged-"+$nonce+"-")) | not)' "$live" >/dev/null
for i in "${!final[@]}"; do printf '%s  %s\n' "${hashes[i]}" "${final[i]}"; done
