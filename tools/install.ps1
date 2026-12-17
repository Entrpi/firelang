# Offline only. SHA256SUMS must come from a trusted local release.
# .\install.ps1 -Prefix C:\Fire [-From RELEASE_DIRECTORY]
[CmdletBinding()]
param(
    [string]$Prefix = $env:PREFIX,
    [Alias('Dist')][string]$From = $env:FIRE_DIST
)
$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($Prefix)) { throw 'Specify -Prefix DIR' }
if ($env:OS -ne 'Windows_NT') { throw 'Use install.sh on Unix' }
switch ($env:PROCESSOR_ARCHITECTURE) {
    'AMD64' { $arch = 'x64' }
    'ARM64' { $arch = 'arm64' }
    default { throw 'Use x64 or ARM64 PowerShell' }
}
if (!$From) {
    $From = $PSScriptRoot
    if (![IO.File]::Exists("$From/SHA256SUMS")) { $From = "$From/../dist/native" }
}
$Prefix = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Prefix)
$From = (Get-Item -LiteralPath $From).FullName
$version = [IO.File]::ReadAllText("$From/VERSION").TrimEnd()
if ($version -cnotmatch '^[0-9.]+$') { throw 'Invalid VERSION' }
$name = "fire-$version-windows-$arch"
$archive = "$name.zip"
$pattern = '^[0-9a-f]{64}  ' + [regex]::Escape($archive) + '$'
$entries = @([IO.File]::ReadAllLines("$From/SHA256SUMS") -cmatch $pattern)
if ($entries.Count -ne 1) { throw "Expected one SHA256 entry for $archive" }
foreach ($dir in 'lib','bin') {
    try { $attributes = [IO.File]::GetAttributes("$Prefix/$dir") }
    catch [IO.FileNotFoundException],[IO.DirectoryNotFoundException] { continue }
    if ($attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Refusing linked directory: $Prefix/$dir" }
}
foreach ($path in 'lib/fire','bin/fire.cmd','bin/firec.cmd') {
    if (Test-Path -LiteralPath "$Prefix/$path") { throw "Refusing to replace $Prefix/$path" }
}
Add-Type -AssemblyName System.IO.Compression.FileSystem
# Hold a read lock through extraction so the verified archive cannot change.
$stream = [IO.File]::OpenRead("$From/$archive")
$stage = "$Prefix/.fire-install.$([guid]::NewGuid())"
try {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $hash = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') }
    finally { $sha.Dispose() }
    if ($hash -ne $entries[0].Substring(0,64)) { throw "SHA256 mismatch: $archive" }
    [IO.Compression.ZipFile]::ExtractToDirectory("$From/$archive", $stage)
    $kit = "$stage/$name"
    if (![IO.File]::Exists("$kit/fire.cmd") -or ![IO.File]::Exists("$kit/.fire-build/firec.exe") -or
        [IO.File]::ReadAllText("$kit/VERSION").TrimEnd() -cne $version) { throw 'Invalid Fire kit' }
    [IO.Directory]::CreateDirectory("$Prefix/lib") | Out-Null
    [IO.Directory]::CreateDirectory("$Prefix/bin") | Out-Null
    [IO.Directory]::Move($kit, "$Prefix/lib/fire")
    $launcher = "@echo off`r`n" + '"%~dp0..\lib\fire\firec.cmd" %*' + "`r`n"
    [IO.File]::WriteAllText("$stage/launcher.cmd", $launcher, [Text.Encoding]::ASCII)
    foreach ($cmd in 'fire.cmd','firec.cmd') { [IO.File]::Copy("$stage/launcher.cmd", "$Prefix/bin/$cmd") }
} finally {
    $stream.Dispose()
    if ([IO.Directory]::Exists($stage)) { [IO.Directory]::Delete($stage, $true) }
}
Write-Output "Installed Fire $version (windows-$arch). Add $Prefix\bin to PATH."
Write-Output "Install the Microsoft Visual C++ v14 Redistributable ($arch) to run fire and Zig for build/run."
