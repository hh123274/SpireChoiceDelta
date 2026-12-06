param([string]$GameDir = 'C:\software\Steam\steamapps\common\Slay the Spire 2', [switch]$Update)
$ErrorActionPreference = 'Stop'
$game = (Resolve-Path -LiteralPath $GameDir).Path
$mods = [System.IO.Path]::GetFullPath((Join-Path $game 'mods'))
$target = [System.IO.Path]::GetFullPath((Join-Path $mods 'SpireChoiceDelta'))
if (-not $target.StartsWith($mods + '\', [System.StringComparison]::OrdinalIgnoreCase)) { throw 'Invalid install path.' }
if (-not (Test-Path -LiteralPath (Join-Path $mods 'SpireAdvisor\SpireAdvisor.dll'))) { throw 'SpireAdvisor is not installed.' }
if (Test-Path -LiteralPath $target) {
    if (-not $Update) { throw "Destination already exists; use -Update to back it up and upgrade: $target" }
    $oldManifest = Get-Content -LiteralPath (Join-Path $target 'SpireChoiceDelta.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($oldManifest.id -ne 'SpireChoiceDelta') { throw 'Unexpected mod in target folder.' }
}
$stage = Join-Path (Split-Path -Parent $PSScriptRoot) 'dist\SpireChoiceDelta'
$files = @('SpireChoiceDelta.dll','SpireChoiceDelta.json','README.txt','THIRD-PARTY-NOTICES.txt','engine\frame.py','engine\choices.py','engine\worker.py','engine\events.py','engine\plans.py','engine\relics.py','engine\effects.py','engine\rest.py','engine\rest_previews.py','engine\public_items.py','engine\outcome_rules.py','engine\outcomes.py','engine\potion_rewards.py','engine\evaluation_control.py','engine\candidate_reuse.py','engine\potion_portfolio.py')
foreach ($file in $files) {
    if (-not (Test-Path -LiteralPath (Join-Path $stage $file))) { throw "Missing package file: $file" }
}
$original = Join-Path $mods 'SpireAdvisor\SpireAdvisor.dll'
$before = (Get-FileHash -LiteralPath $original -Algorithm SHA256).Hash
if (Test-Path -LiteralPath $target) {
    $backup = Join-Path (Split-Path -Parent $PSScriptRoot) ('backups\SpireChoiceDelta-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
    New-Item -ItemType Directory -Path (Split-Path -Parent $backup) -Force | Out-Null
    Copy-Item -LiteralPath $target -Destination $backup -Recurse
    Write-Output "Backed up previous version: $backup"
}
New-Item -ItemType Directory -Path (Join-Path $target 'engine') -Force | Out-Null
foreach ($file in $files) {
    $src = Join-Path $stage $file
    $dst = Join-Path $target $file
    if ((Test-Path -LiteralPath $dst) -and (Get-FileHash -LiteralPath $src).Hash -eq (Get-FileHash -LiteralPath $dst).Hash) { continue }
    try {
        Copy-Item -LiteralPath $src -Destination $dst -Force
    } catch {
        # Loaded game assemblies may deny writes but permit a rename. Preserve
        # the mapped old DLL in our backup; the new file loads on next start.
        if ($file -ne 'SpireChoiceDelta.dll' -or -not $backup -or -not (Test-Path -LiteralPath $dst)) { throw }
        $loadedBackup = Join-Path $backup 'loaded-SpireChoiceDelta.dll'
        if (Test-Path -LiteralPath $loadedBackup) { throw 'Unexpected loaded-DLL backup exists.' }
        $loadedHash = (Get-FileHash -LiteralPath $dst).Hash
        Move-Item -LiteralPath $dst -Destination $loadedBackup
        try {
            Copy-Item -LiteralPath $src -Destination $dst
            if ((Get-FileHash -LiteralPath $src).Hash -ne (Get-FileHash -LiteralPath $dst).Hash) { throw 'DLL verification failed.' }
        } catch {
            if (Test-Path -LiteralPath $dst) { Remove-Item -LiteralPath $dst }
            Move-Item -LiteralPath $loadedBackup -Destination $dst
            if ((Get-FileHash -LiteralPath $dst).Hash -ne $loadedHash) { throw 'DLL rollback hash mismatch.' }
            throw
        }
        Write-Output 'Updated on-disk DLL; restart the running game to load the new interface.'
    }
    if ((Get-FileHash -LiteralPath $src).Hash -ne (Get-FileHash -LiteralPath $dst).Hash) { throw "Installed file differs: $file" }
}
if ($before -ne (Get-FileHash -LiteralPath $original -Algorithm SHA256).Hash) { throw 'Original advisor DLL changed unexpectedly.' }
Write-Output "Installed and verified $($files.Count) files: $target"
Write-Output 'Original SpireAdvisor DLL unchanged. Restart the game to load the update. Default hotkeys: F3 visibility, Shift+F3 details, F11 settings; all three are configurable.'
