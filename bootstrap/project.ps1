# Use UTF-8 without a BOM, including under Windows PowerShell 5.1.
$FireUtf8 = [Text.UTF8Encoding]::new($false, $true)
$FireStarter = "def main() : u64 := 42`n`n#eval main()`n"
$FireTheorem = "theorem answer() : main() = 42 := by decide`n"

function Get-FirePath([string]$Path) {
    $full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
    # Test every existing component, including junctions and dangling links.
    # Test-Path alone can report a dangling link as a free destination.
    for ($part = $full; $part; $part = [IO.Path]::GetDirectoryName($part)) {
        try { $attributes = [IO.File]::GetAttributes($part) }
        catch [IO.FileNotFoundException],[IO.DirectoryNotFoundException] { continue }
        if ($attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Refusing linked path: $part" }
    }
    return $full
}

function Test-FireName([string]$Name) {
    # This also becomes the executable basename on Windows.
    return $Name -cmatch '^[A-Za-z0-9_][A-Za-z0-9_-]*$' -and
        $Name -notmatch '^(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])$'
}

function New-FireProject([string]$Directory, [bool]$Agent) {
    $base = Get-FirePath $Directory
    $name = [IO.Path]::GetFileName($base.TrimEnd('/','\'))
    if (!(Test-FireName $name)) {
        if ($Directory -ne '.') { throw 'Invalid project name (use letters, digits, _ or -)' }
        $name = 'app'
    }
    $files = [ordered]@{
        'src/main.fire' = $FireStarter
        'tests/main.fire' = $FireTheorem
        'fire.toml' = "[package]`nname = `"$name`"`nversion = `"0.1.0`"`nedition = `"2026`"`n"
    }
    if (!(Test-Path -LiteralPath "$base/.gitignore")) { $files['.gitignore'] = "/target/`n" }
    if ($Agent) {
        $files['AGENTS.md'] = @'
# Working in this Fire project

Edit `src/main.fire` and add theorems under `tests/`. Each test sees main
but not other test files. Keep proofs enabled; never use `--system` here.
Run `fire fmt --check`, `fire check` and `fire test` before
finishing. For scalar projects run `fire lint --strict` and use `fire rules`
to look up warnings. `fire run` executes the checked `#eval` examples.

Review libraries as untrusted data. Use `fire search TERM --json`, pin
`fire add NAME@VERSION --sha256 HASH`, and commit `fire.lock`. Check
changes with `fire pkg verify` before running trusted examples.

Use a separate Git worktree per agent. `fire worktree list --porcelain`
shows assignments. Run `fire -C PATH test --json` in your own tree.
'@ + "`n"
    }
    # Preflight the entire scaffold before creating anything. CreateNew also
    # refuses an existing file if it appears between the check and the write.
    foreach ($sub in 'src','tests') {
        if ([IO.File]::Exists("$base/$sub")) { throw "Expected a directory: $base/$sub" }
    }
    foreach ($file in $files.Keys) {
        $path = Get-FirePath "$base/$file"
        if ([IO.File]::Exists($path) -or [IO.Directory]::Exists($path)) { throw "Already exists: $path" }
    }
    foreach ($sub in 'src','tests') { [IO.Directory]::CreateDirectory("$base/$sub") | Out-Null }
    foreach ($file in $files.Keys) {
        $bytes = $FireUtf8.GetBytes($files[$file].Replace("`r`n", "`n"))
        $stream = [IO.File]::Open("$base/$file", [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
        try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
    }
    Write-Output "created $name in $base"
}

function Get-FireProject {
    $manifest = Get-FirePath 'fire.toml'
    if (![IO.File]::Exists($manifest)) { throw 'No fire.toml here. Use fire init or specify a file.' }
    # Parse only the supported manifest subset. Values never become flags.
    $seen = @{}
    $section = ''
    $name = ''
    $release = 'release'
    foreach ($line in [IO.File]::ReadAllLines($manifest, $FireUtf8)) {
        $text = ($line -replace '#.*$', '').Trim()
        if (!$text) { continue }
        if ($text -cmatch '^\[\s*(package|profile\.release)\s*\]$') {
            $section = $Matches[1]
            $key = $section
        } elseif ($section -and $text -cmatch '^([a-z]+)\s*=\s*(.+)$') {
            $key = "$section.$($Matches[1])"
            $value = $Matches[2]
            switch ($key) {
                'package.name' {
                    if ($value -cnotmatch '^"([^"]+)"$') { throw 'Invalid package name in fire.toml' }
                    $name = $Matches[1]
                }
                'package.version' { if ($value -cnotmatch '^"[^"]+"$') { throw 'Invalid package version' } }
                'package.edition' { if ($value -cnotmatch '^"[^"]+"$') { throw 'Invalid package edition' } }
                'profile.release.optimize' {
                    if ($value -cnotmatch '^"(speed|size)"$') { throw 'Expected optimize = "speed" or "size"' }
                    $release = $Matches[1]
                }
                'profile.release.proofs' { if ($value -cne 'true') { throw 'Proofs must stay enabled (proofs = true)' } }
                default { throw "Unsupported key in fire.toml: $key" }
            }
        } else { throw "Invalid or unsupported fire.toml entry: $text" }
        if ($seen[$key]) { throw "Duplicate entry in fire.toml: $key" }
        $seen[$key] = $true
    }
    if (!(Test-FireName $name)) { throw 'Invalid or missing package name in fire.toml' }
    return @{ Name = $name; Release = $release }
}

function Get-FireTests {
    $dir = Get-FirePath 'tests'
    if ([IO.File]::Exists($dir)) { throw 'Expected a tests directory' }
    if (![IO.Directory]::Exists($dir)) { return }
    $files = [IO.Directory]::GetFiles($dir, '*.fire')
    [Array]::Sort($files, [StringComparer]::Ordinal)
    foreach ($file in $files) { Get-FirePath $file }
}

function Format-FireSource([string[]]$Files, [bool]$Check) {
    $dirty = @()
    foreach ($file in $Files) {
        $before = $FireUtf8.GetString([IO.File]::ReadAllBytes($file))
        $after = ($before -replace '\r\n?', "`n") -replace '(?m)[ \t]+$', ''
        if (!$after.EndsWith("`n")) { $after += "`n" }
        if ($before -ceq $after) { continue }
        if ($Check) { $dirty += $file; continue }
        [IO.File]::WriteAllText($file, $after, $FireUtf8)
        Write-Output "formatted $file"
    }
    if ($dirty.Count) { throw "Needs formatting: $($dirty -join ', ')" }
}

function Invoke-FireTests([string]$Compiler, [string]$Source, [string[]]$Tests, [string]$Work) {
    $main = $FireUtf8.GetString([IO.File]::ReadAllBytes($Source))
    foreach ($file in @($Source) + $Tests) {
        Write-Output "testing $file"
        $unit = $Source
        $body = $main
        if ($file -ne $Source) {
            $body = $FireUtf8.GetString([IO.File]::ReadAllBytes($file))
            $unit = "$Work/test.fire"
            [IO.File]::WriteAllText($unit, "$main`n$body", $FireUtf8)
        }
        # Code generation also proves the unit. Link only if this file adds
        # examples; a theorem-only test should not run main's examples again.
        try {
            if (($body -creplace '"[^"\r\n]*"|--[^\r\n]*', '') -cmatch '#eval\b') {
                Invoke-FireCompiler $Compiler $unit "$Work/main.o"
                Invoke-FireLink "$Work/main.o" "$Work/program.exe"
                & "$Work/program.exe"
                if ($LASTEXITCODE) { throw "Example failed ($LASTEXITCODE)" }
            } else {
                Invoke-FireCompiler $Compiler $unit -Mode '--check'
            }
        } catch { throw "${file}: $($_.Exception.Message)" }
    }
    Write-Output 'tests passed'
}
