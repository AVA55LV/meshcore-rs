# PowerShell AST/path fixture, compatible with Windows PowerShell or pwsh.
# The packaged application tests the actual button bounds in -SmokeTest.
param([string[]]$UiFiles = @(
    (Join-Path $PSScriptRoot 'MeshCore.ps1'),
    (Join-Path $PSScriptRoot '../windows-fast-release/MeshCore.ps1')
))
$ErrorActionPreference = 'Stop'
foreach ($file in $UiFiles) {
    $tokens = $errors = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseFile(
        $file, [ref]$tokens, [ref]$errors)
    if ($errors.Count) { throw ($errors | Out-String) }
    $functions = $ast.FindAll({
        param($item)
        $item -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
            $item.Name -in @('Get-DownloadDirectory','Get-LibraryBrowseDirectory','Start-Library')
    }, $true)
    if ($functions.Count -ne 3) { throw "Missing library functions: $file" }
    & {
        param($definitions)
        foreach ($node in $definitions) { . ([scriptblock]::Create($node.Extent.Text)) }
        $test = Join-Path ([IO.Path]::GetTempPath()) 'ota download fixture'
        function Get-WindowsDownloads { Join-Path $test 'Redirected' }
        $root = Join-Path (Join-Path (Join-Path $test 'Redirected') 'ota-app') 'Firmware'
        if ((Get-DownloadDirectory) -ne $root) { throw 'Download placement does not honor redirected storage' }
        if (Test-Path -LiteralPath $root) { throw 'Resolution should not create folders at startup' }
        $old = Join-Path $test 'Legacy'
        $otherFiles = Join-Path $test 'Other Files'
        $mesh = Join-Path $root 'library'
        $omcasm = Join-Path $root 'library-omcasm'
        $state = @{ Process=$null; LibrarySource='cm4ker/omcasm' }
        function Get-LegacyDownloadDirectory { return $old }
        function Start-Engine([string]$mode,[string]$scriptName,[string[]]$arguments) {
            if ($mode -ne 'Library' -or $scriptName -ne 'firmware_library.py') { throw 'Wrong library engine' }
            $expect = @('--directory',$root,'--legacy-directory',$old,'--source','cm4ker/omcasm','list','e30=')
            if (($arguments -join '|') -ne ($expect -join '|')) { throw 'Wrong library engine arguments' }
            return 'Recorded library command'
        }
        if ((Start-Library 'Library' @('list','e30=')) -ne 'Recorded library command') { throw 'Library engine did not run' }
        if ((Get-LibraryBrowseDirectory $root $old 'cm4ker/meshcore-rs' $null) -ne $mesh) { throw 'Wrong MeshCore-RS root' }
        if ((Get-LibraryBrowseDirectory $root $old 'cm4ker/omcasm' $null) -ne $omcasm) { throw 'Wrong OMCASM root' }
        $release = Join-Path $omcasm 'release-r289'
        $oldRelease = Join-Path (Join-Path $old 'library-omcasm') 'release-r289'
        $item = @{tag='r289';path=(Join-Path $release 'update.mcfw')}
        if ((Get-LibraryBrowseDirectory $root $old 'cm4ker/omcasm' $item) -ne $release) { throw 'Wrong selected release' }
        $item.path = Join-Path $oldRelease 'update.mcfw'
        if ((Get-LibraryBrowseDirectory $root $old 'cm4ker/omcasm' $item) -ne $oldRelease) { throw 'Legacy release cannot be opened' }
        $item.path = Join-Path $otherFiles 'update.mcfw'
        if ((Get-LibraryBrowseDirectory $root $old 'cm4ker/omcasm' $item) -ne $release) { throw 'Unowned path escaped to Explorer' }
        $item.tag = '../unowned'
        if ((Get-LibraryBrowseDirectory $root $old 'cm4ker/omcasm' $item) -ne $omcasm) { throw 'Malformed tag escaped to Explorer' }
        $item.tag = "valid`n"
        if ((Get-LibraryBrowseDirectory $root $old 'cm4ker/omcasm' $item) -ne $omcasm) { throw 'Control character in release tag' }
    } $functions
    Write-Output "Windows offline Downloads routing passed: $file"
}
