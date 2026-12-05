param(
    [string]$BackupDirectory = (Join-Path $HOME 'ota-app-signing-backup'),
    [long]$RunId = 0
)
# Review and run this file locally; do not pipe scripts from the internet.
$ErrorActionPreference = 'Stop'
$repo = 'AVA55LV/meshcore-rs'
$target = 'ota-android-release'
$secretName = 'OTA_ANDROID_SIGNING'
$varName = 'OTA_ANDROID_CERT_SHA256'
$prefix = "repos/$repo/environments/$target"
function GhChecked {
    $out = & gh @args
    if ($LASTEXITCODE -ne 0) { throw 'GitHub CLI command failed. Do not share the key in chat.' }
    return $out
}
Get-Command gh, keytool -ErrorAction Stop | Out-Null
GhChecked auth status --hostname github.com | Out-Null
$current = & gh api $prefix 2>$null
if ($LASTEXITCODE -ne 0 -or -not ($current | ConvertFrom-Json).deployment_branch_policy) {
    '{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}' |
        & gh api --method PUT $prefix --input - | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not restrict the signing environment.' }
} else {
    $envPolicy = ($current | ConvertFrom-Json).deployment_branch_policy
    if ($envPolicy.protected_branches -or -not $envPolicy.custom_branch_policies) {
        throw 'Check the existing deployment policy before using this environment.'
    }
}
$rules = (GhChecked api "$prefix/deployment-branch-policies") | ConvertFrom-Json
if ($rules.total_count -gt 1 -or ($rules.total_count -eq 1 -and
    ($rules.branch_policies[0].name -ne 'ota-app' -or
    ($rules.branch_policies[0].type -and $rules.branch_policies[0].type -ne 'branch')))) {
    throw 'Review the existing branch policies. Only ota-app should be allowed.'
}
if ($rules.total_count -eq 0) {
    GhChecked api --method POST "$prefix/deployment-branch-policies" -f name=ota-app -f type=branch | Out-Null
}
$existing = (GhChecked secret list --repo $repo --env $target --json name) | ConvertFrom-Json
if ($existing | Where-Object name -eq $secretName) {
    throw 'Signing is already configured. This script will not replace the existing key.'
}
New-Item -ItemType Directory -Force $BackupDirectory | Out-Null
$keystore = Join-Path $BackupDirectory 'ota-app-release.p12'
$certificate = Join-Path $BackupDirectory 'ota-app-release.cer'
if (-not (Test-Path -LiteralPath $keystore)) {
    Write-Host 'Create a strong keystore password and store it separately.'
    & keytool -genkeypair -storetype PKCS12 -keystore $keystore -alias ota-release -keyalg RSA -keysize 3072 -validity 10000 -dname 'CN=ota-app Android release'
    if ($LASTEXITCODE -ne 0) { throw 'Key generation failed.' }
}
$secure = Read-Host 'Keystore password (not displayed or saved by this script)' -AsSecureString
$plain = [System.Net.NetworkCredential]::new('', $secure).Password
if ([string]::IsNullOrWhiteSpace($plain) -or $plain -match '[\r\n]') { throw 'Invalid keystore password.' }
try {
    $env:OTA_LOCAL_KEY_PASSWORD = $plain
    & keytool -exportcert -storetype PKCS12 -keystore $keystore -alias ota-release -storepass:env OTA_LOCAL_KEY_PASSWORD -file $certificate
    if ($LASTEXITCODE -ne 0) { throw 'Could not read the public certificate.' }
    $pin = (Get-FileHash -LiteralPath $certificate -Algorithm SHA256).Hash.ToLowerInvariant()
    $vars = (GhChecked variable list --repo $repo --env $target --json name,value) | ConvertFrom-Json
    $previous = $vars | Where-Object name -eq $varName
    if ($previous -and $previous.value -ne $pin) { throw 'Certificate does not match the existing pin.' }
    if (-not $previous) { GhChecked variable set $varName --repo $repo --env $target --body $pin | Out-Null }
    @{p12 = [Convert]::ToBase64String([IO.File]::ReadAllBytes($keystore)); password = $plain } |
        ConvertTo-Json -Compress | & gh secret set $secretName --repo $repo --env $target
    if ($LASTEXITCODE -ne 0) { throw 'GitHub did not accept the signing secret.' }
    $test = (GhChecked secret list --repo $repo --env $target --json name) | ConvertFrom-Json
    if (-not ($test | Where-Object name -eq $secretName)) { throw 'Could not verify the new secret.' }
} finally {
    Remove-Item Env:OTA_LOCAL_KEY_PASSWORD -ErrorAction SilentlyContinue
    $plain = $null
    $secure.Dispose()
}
Write-Host "GitHub signing is configured. Certificate SHA-256: $pin"
Write-Host "Keep the .p12 backup in $BackupDirectory and its password separately."
if ($RunId) {
    $run = (GhChecked run view $RunId --repo $repo --json workflowName,headBranch) | ConvertFrom-Json
    if ($run.workflowName -ne 'Android APK' -or $run.headBranch -ne 'ota-app') {
        throw 'Unexpected workflow run. Open the Android APK run for ota-app on GitHub.'
    }
    GhChecked run rerun $RunId --repo $repo
}
