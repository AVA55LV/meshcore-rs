#!/usr/bin/env bash
# Never enable xtrace in this script or print the signing bundle.
set +x
set -euo pipefail
umask 077

apk=${1:?Pass the aligned input APK}
dest=${2:?Pass the release APK destination}
signer="${ANDROID_HOME:?ANDROID_HOME is required}/build-tools/35.0.0/apksigner"
expected=${OTA_ANDROID_CERT_SHA256,,}
[[ "$expected" =~ ^[a-f0-9]{64}$ ]] || { echo 'Missing or invalid certificate fingerprint.' >&2; exit 1; }
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
printf '%s' "${OTA_ANDROID_SIGNING:?Missing GitHub signing secret}" > "$scratch/secret"
unset OTA_ANDROID_SIGNING
jq -er '.p12 | select(type=="string" and length>0)' "$scratch/secret" | base64 --decode > "$scratch/signing.p12"
jq -er '.password | select(type=="string" and test("^[^\n\r]+$"))' "$scratch/secret" > "$scratch/password"
rm -f -- "$scratch/secret"

"$signer" sign --v4-signing-enabled false --ks "$scratch/signing.p12" --ks-type PKCS12 \
    --ks-key-alias ota-release --ks-pass "file:$scratch/password" \
    --out "$scratch/signed.apk" "$apk"
"$signer" verify --verbose --print-certs "$scratch/signed.apk" > "$scratch/verify"
actual=$(sed -n 's/^Signer #1 certificate SHA-256 digest: //p' "$scratch/verify")
if [[ "${actual,,}" != "$expected" ]]; then
    echo 'APK signer does not match the pinned release certificate. Nothing uploaded.' >&2
    exit 1
fi
cat "$scratch/verify"
mkdir -p "$(dirname "$dest")"
cp -- "$scratch/signed.apk" "$dest"
