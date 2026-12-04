#!/usr/bin/env bash
# Task-specific publisher: run only with authorization and the Actions lock.
set -Eeuo pipefail
export GH_REPO=AVA55LV/meshcore-rs
tag=ota-app-v1.4.0
rel=468743761
source_run=47384539838
source_sha=72bc1a646d227f807c637fd7c842e547bd1cc920
run_id="${GITHUB_RUN_ID:?requires the serialized release workflow}"
attempt="${GITHUB_RUN_ATTEMPT:?}"
[[ $run_id =~ ^[0-9]+$ && $attempt =~ ^[0-9]+$ ]]
[[ ${GITHUB_REPOSITORY:-} == "$GH_REPO" && ${GITHUB_REF:-} == refs/heads/ota-windows-paired-ble-candidate ]]
nonce="win-ble-$run_id-$attempt"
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
ci_url="https://github.com/$GH_REPO/actions/runs/$source_run"
gh api "$api/actions/runs/$source_run" | jq -e --arg sha "$source_sha" '
  .head_sha==$sha and .head_branch=="ota-windows-paired-ble-candidate" and
  .path==".github/workflows/ota-windows-paired-ble-candidate.yml" and .event=="push" and
  .status=="completed" and .conclusion=="success"
' >/dev/null
gh api "$api/actions/runs/$source_run/jobs?per_page=100" | jq -e '
  .total_count==2 and ([.jobs[].name]|sort)==["build","verify"] and
  all(.jobs[]; .status=="completed" and .conclusion=="success")
' >/dev/null
gh api "$api/actions/runs/$source_run/artifacts" | jq -e '
  [.artifacts[]|select(.name=="ota-windows-paired-ble-TEST" and (.digest|test("^sha256:[0-9a-f]{64}$")) and .expired==false)]|length==1
' >/dev/null
gh run download "$source_run" --name ota-windows-paired-ble-TEST --dir "$work/candidate"
final[0]=ota-app-1.4.0-Windows-x86-x64.exe
staged[0]="staged-$nonce-${final[0]}"
backup[0]="backup-$nonce-${final[0]}"
oldids[0]=833086888
old_sha=33add602eed45d32e7aab03da15e173bc0fc8052d40b6315b8038fa694325c96
printf '%s\t%s\t%s\n' "${oldids[0]}" "${final[0]}" "$old_sha" > "$work/old-unix.tsv"
[[ -f "$work/candidate/${final[0]}" && ! -L "$work/candidate/${final[0]}" ]]
hashes[0]=$(sha256sum "$work/candidate/${final[0]}"|cut -d' ' -f1)
[[ "${hashes[0]}" == "$(tr -d '\r\n' < "$work/candidate/verified.sha256")" && "${hashes[0]}" != "$old_sha" ]]
mv "$work/candidate/${final[0]}" "$work/${staged[0]}"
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
while IFS=$'\t' read -r id name digest; do asset "$name" "$digest" "$id" >/dev/null; done < "$work/old-unix.tsv"
oldids[sums_i]=$(jq -er '[.assets[]|select(.name=="SHA256SUMS.txt")]|select(length==1)|.[0].id' "$live")
prior_sums=$(jq -er --argjson id "${oldids[sums_i]}" '.assets[]|select(.id==$id)|.digest|sub("^sha256:";"")' "$live")
cp "$live" "$work/prior.json"
snapshot_untouched > "$work/other"
jq -r '.body' "$live" > "$work/old.md"
python3 - "$work/old.md" "$work/new.md" "$ci_url" <<'NOTE'
import re,sys
from pathlib import Path
src,dst=map(Path,sys.argv[1:3])
old=src.read_bytes()
needle="## Windows: один EXE с автоматическим выбором режима".encode()
assert old.count(needle)==1 and old.count("## Важно для Android".encode())==1
start=old.index(needle)
boundary=re.search(br"^## ",old[start+len(needle):],re.M)
assert boundary
end=start+len(needle)+boundary.start()
note=(f"""## Windows: один EXE с автоматическим выбором BLE

Основной Windows EXE обновлён. Ссылка и интерфейс прежние.

**BLE работает, если адаптер или донгл поддерживает Bluetooth LE и его драйвер предоставляет BLE приложениям через Windows.** Если драйвер не предоставляет этот интерфейс, программа покажет ошибку. Доступ через фирменную утилиту донгла сам по себе недостаточен.

В режиме совместимости сначала выполните сопряжение в настройках Windows. Если загрузчик nRF появляется как отдельное устройство, переведите плату в DFU вручную и сопрягите сам загрузчик. USB и Wi-Fi остаются доступны. [Проверки сборки]({sys.argv[3]})

""").encode()
if b"\r\n" in old:
    note=note.replace(b"\n",b"\r\n")
dst.write_bytes(old[:start]+note+old[end:])
NOTE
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
