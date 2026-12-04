#!/usr/bin/env bash
set -euo pipefail
export GH_REPO=AVA55LV/meshcore-rs
tag=ota-app-v1.4.0
rel=468743761
exe="${1:?expected verified standalone Legacy EXE}"
filename=ota-app-1.4.1-Windows-Legacy-x86-x64.exe
test "$(basename "$exe")" = "$filename"
sha=$(sha256sum "$exe" | cut -d' ' -f1)
base=$(mktemp -d)
fetch() { gh api "repos/$GH_REPO/releases/$rel" > "$1"; }
fetch "$base/before.json"
jq -e --arg tag "$tag" --arg name "$filename" '.tag_name==$tag and .draft==false and .immutable==false and (.assets|map(.name != $name)|all) and (.assets|map(select(.name=="ota-app-1.4.0-Windows-x86-x64.exe"))|length)==1' "$base/before.json" >/dev/null
jq -r '.assets[]|select(.name!="SHA256SUMS.txt")|[.id,.name,.digest]|@tsv' "$base/before.json" | sort > "$base/unchanged"
python - "$base/before.json" "$base/notes.md" "$filename" <<'PY'
import os,sys,json
from pathlib import Path
src,dst,name=sys.argv[1:]
notes=json.loads(Path(src).read_text())['body']
assert '## Важно для Android' in notes and '## Что нового' in notes
assert '### Windows Legacy' not in notes
notes=notes.replace("Windows 7 SP1, 8 и 8.1 не подтверждены. Legacy-сборка для USB и Wi-Fi
без Bluetooth LE в этот выпуск не входит.

","",1)
run=f"https://github.com/AVA55LV/meshcore-rs/actions/runs/{os.environ['GITHUB_RUN_ID']}"
link=f"https://github.com/AVA55LV/meshcore-rs/releases/download/ota-app-v1.4.0/{name}"
add=f"""### Windows Legacy: предварительная совместимость с Windows 7 SP1, 8 и 8.1

[{name}]({link}) — отдельный EXE для USB/COM, USB UF2, Wi‑Fi/TCP и локальных
прошивок. Bluetooth LE и прошивка по Bluetooth в Legacy недоступны. Обычный
Windows EXE с Bluetooth оставлен для Windows 10/11.

Сам EXE, окно, кэш и программные сценарии USB/COM, TCP и UF2 проверены
на Windows Server 2022 и 2025. На самих Windows 7/8/8.1 и на физических
платах Legacy не запускался. [Протокол CI]({run}).
Для старых систем могут понадобиться .NET Framework 4.5 или новее,
Windows PowerShell 3 или новее и обновление Universal CRT.

"""
assert notes.count('## Что нового')==1
Path(dst).write_text(notes.replace('## Что нового',add+'## Что нового',1),encoding='utf-8')
PY
gh release upload "$tag" "$exe"
fetch "$base/with-legacy.json"
jq -e --arg name "$filename" --arg d "sha256:$sha" '[.assets[]|select(.name==$name and .digest==$d and .state=="uploaded")]|length==1' "$base/with-legacy.json" >/dev/null
jq -er '.assets[]|select(.name!="SHA256SUMS.txt")|select(.digest|startswith("sha256:"))|[(.digest|sub("^sha256:";"")),.name]|join("  ")' "$base/with-legacy.json" | sort -k2 > "$base/SHA256SUMS.txt"
test "$(wc -l < "$base/SHA256SUMS.txt")" -eq "$(jq '[.assets[]|select(.name!="SHA256SUMS.txt")]|length' "$base/with-legacy.json")"
checks=$(sha256sum "$base/SHA256SUMS.txt" | cut -d' ' -f1)
gh release upload "$tag" "$base/SHA256SUMS.txt" --clobber
gh release edit "$tag" --notes-file "$base/notes.md"
fetch "$base/final.json"
jq -e --arg name "$filename" --arg d "sha256:$sha" --arg manifest "sha256:$checks" '.draft==false and (.body|contains("### Windows Legacy") and contains("## Важно для Android")) and ([.assets[]|select(.name==$name and .digest==$d)]|length)==1 and ([.assets[]|select(.name=="SHA256SUMS.txt" and .digest==$manifest)]|length)==1' "$base/final.json" >/dev/null
jq -r --arg name "$filename" '.assets[]|select(.name!="SHA256SUMS.txt" and .name!=$name)|[.id,.name,.digest]|@tsv' "$base/final.json" | sort > "$base/current"
cmp "$base/unchanged" "$base/current"
printf 'Legacy published: %s sha256:%s\n' "$filename" "$sha"
