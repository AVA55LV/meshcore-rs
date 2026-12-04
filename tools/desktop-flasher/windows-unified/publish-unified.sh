#!/usr/bin/env bash
# Replace exactly the Windows asset of the previously authorized existing release.
set -euo pipefail
export GH_REPO=AVA55LV/meshcore-rs
tag=ota-app-v1.4.0
rel=468743761
oldid=832865457
oldsha=b3710884743996605d58e2b12697df2eed5c9bbd0fdc45bbc4f36f089aa3bbc6
name=ota-app-1.4.0-Windows-x86-x64.exe
candidate=ota-app-windows-fast-stage-$GITHUB_RUN_ID.exe
backup=ota-app-windows-original-backup-$GITHUB_RUN_ID.exe
exe="${1:?expected tested EXE}"
real_sha=$(sha256sum "$exe" | cut -d' ' -f1)
base=$(mktemp -d)
fetch() { gh api "repos/$GH_REPO/releases/$rel" > "$base/release.json"; }
fetch
jq -e --arg tag "$tag" '.tag_name==$tag and .draft==false and .prerelease==false and .immutable==false' "$base/release.json" >/dev/null
jq -e --arg name "$name" --arg digest "sha256:$oldsha" --argjson old "$oldid" '[.assets[]|select(.id==$old and .name==$name and .digest==$digest)]|length==1' "$base/release.json" >/dev/null
jq -e '[.assets[]|select(.name|contains("Windows-Legacy"))]|length==0' "$base/release.json" >/dev/null
asset_count=$(jq '.assets|length' "$base/release.json")
jq -r '.body' "$base/release.json" > "$base/old-notes.md"
jq -r --arg old "$name" '.assets[]|select(.name!="SHA256SUMS.txt" and .name!=$old)|[.id,.name,.digest]|@tsv' "$base/release.json" | sort > "$base/unchanged"
jq -r --arg old "$name" '.assets[]|select(.name!="SHA256SUMS.txt" and .name!=$old)|[(.digest|sub("^sha256:";"")),.name]|join("  ")' "$base/release.json" | sort > "$base/SHA256SUMS.txt"
printf '%s  %s\n' "$real_sha" "$name" >> "$base/SHA256SUMS.txt"
sort -k2 -o "$base/SHA256SUMS.txt" "$base/SHA256SUMS.txt"
sha_check=$(sha256sum "$base/SHA256SUMS.txt" | cut -d' ' -f1)
cp "$exe" "$base/$candidate"
gh release upload "$tag" "$base/$candidate"
fetch
stageid=$(jq -er --arg name "$candidate" --arg digest "sha256:$real_sha" '.assets[]|select(.name==$name and .digest==$digest and .state=="uploaded")|.id' "$base/release.json")
# Preserve the old download URL by keeping the public filename. The backup
# remains available until the new asset, notes, checksums and other assets verify.
relabel() { gh api --method PATCH "repos/$GH_REPO/releases/assets/$1" -f "name=$2" >/dev/null; }
relabel "$oldid" "$backup"
if ! relabel "$stageid" "$name"; then
  relabel "$oldid" "$name"
  exit 1
fi
python - "$base/old-notes.md" "$base/notes.md" <<'PYNOTE'
from pathlib import Path
import os,sys,re
a,b=map(Path,sys.argv[1:])
s=a.read_text()
needle="## Windows: ускоренный запуск"
assert s.count(needle)==1 and "## Важно для Android" in s
start=s.index(needle)
m=re.search(r"^## .+",s[start+len(needle):],re.M)
assert m
end=start+len(needle)+m.start()
run=f"https://github.com/AVA55LV/meshcore-rs/actions/runs/{os.environ['GITHUB_RUN_ID']}"
text=f"""## Windows: один EXE с автоматическим выбором режима

Файл Windows обновлён до 1.4.2; имя файла и ссылка не изменились.
На современной Windows программа использует полный режим. Для Windows 7 SP1,
8, 8.1 и ранних Windows 10 предусмотрен режим совместимости: USB/COM, UF2,
Wi-Fi/TCP, локальные файлы и каталоги. Bluetooth LE в режиме совместимости
недоступен. Если нужен системный компонент, при запуске появится уведомление.

Встроенный движок выбранного режима подготавливается один раз и используется
при следующих запусках. Отдельный Legacy EXE для установки не нужен.

**Статус проверки:** оба режима проверены на Windows Server 2022 и 2025
с программными стендами. Совместимость с клиентскими Windows 7 SP1, 8 и 8.1
предварительная: на них этот выпуск ещё не запускался. [Протокол CI]({run}).

"""
b.write_text(s[:start]+text+s[end:],encoding="utf-8")
PYNOTE
gh release edit "$tag" --notes-file "$base/notes.md"
gh release upload "$tag" "$base/SHA256SUMS.txt" --clobber
fetch
jq -e --arg name "$name" --arg digest "sha256:$real_sha" --argjson id "$stageid" '[.assets[]|select(.name==$name and .digest==$digest and .id==$id)]|length==1' "$base/release.json" >/dev/null
jq -e --arg digest "sha256:$sha_check" '[.assets[]|select(.name=="SHA256SUMS.txt" and .digest==$digest)]|length==1' "$base/release.json" >/dev/null
jq -e '.body|contains("## Windows: один EXE с автоматическим выбором режима") and contains("## Важно для Android")' "$base/release.json" >/dev/null
jq -r --arg win "$name" --arg backup "$backup" '.assets[]|select(.name!="SHA256SUMS.txt" and .name!=$win and .name!=$backup)|[.id,.name,.digest]|@tsv' "$base/release.json" | sort > "$base/current"
cmp "$base/unchanged" "$base/current"
# The user requested replacement; delete only the verified superseded Windows asset.
jq -e --arg backup "$backup" --arg digest "sha256:$oldsha" --argjson old "$oldid" '[.assets[]|select(.id==$old and .name==$backup and .digest==$digest)]|length==1' "$base/release.json" >/dev/null
gh api --method DELETE "repos/$GH_REPO/releases/assets/$oldid"
fetch
jq -e --arg n "$name" --arg d "sha256:$real_sha" --argjson count "$asset_count" '.draft==false and (.assets|length)==$count and ([.assets[]|select(.name==$n and .digest==$d)]|length)==1' "$base/release.json" >/dev/null
printf 'Published Windows EXE %s\nSHA-256 %s\n' "$name" "$real_sha"
