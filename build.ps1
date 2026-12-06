param(
    [string]$GameDir = 'C:\software\Steam\steamapps\common\Slay the Spire 2',
    [string]$Dotnet = ''
)
$ErrorActionPreference = 'Stop'
$workspace = Split-Path -Parent $PSScriptRoot
if (-not $Dotnet) {
    $Dotnet = Join-Path $workspace '.tools\dotnet\dotnet.exe'
    if (-not (Test-Path -LiteralPath $Dotnet)) { $Dotnet = (Get-Command dotnet -ErrorAction Stop).Source }
}
$env:DOTNET_CLI_HOME = Join-Path $workspace '.tools\dotnet-home'
$env:DOTNET_SKIP_FIRST_TIME_EXPERIENCE = '1'
$env:DOTNET_CLI_TELEMETRY_OPTOUT = '1'
$env:DOTNET_GENERATE_ASPNET_CERTIFICATE = 'false'
$env:NUGET_PACKAGES = Join-Path $workspace '.tools\nuget'
& $Dotnet build (Join-Path $PSScriptRoot 'SpireChoiceDelta.csproj') -c Release --ignore-failed-sources '-p:NuGetAudit=false' "-p:GameDir=$GameDir" -v:minimal
if ($LASTEXITCODE -ne 0) { throw 'Build failed.' }

$stage = Join-Path $workspace 'dist\SpireChoiceDelta'
New-Item -ItemType Directory -Path (Join-Path $stage 'engine') -Force | Out-Null
$files = @('SpireChoiceDelta.dll','SpireChoiceDelta.json','README.txt','THIRD-PARTY-NOTICES.txt','engine\frame.py','engine\choices.py','engine\worker.py','engine\events.py','engine\plans.py','engine\relics.py','engine\effects.py','engine\rest.py','engine\rest_previews.py','engine\public_items.py','engine\outcome_rules.py','engine\outcomes.py','engine\potion_rewards.py','engine\evaluation_control.py','engine\candidate_reuse.py','engine\potion_portfolio.py')
foreach ($file in $files) {
    $source = if ($file -eq 'SpireChoiceDelta.dll') { Join-Path $PSScriptRoot 'bin\Release\net9.0\SpireChoiceDelta.dll' } else { Join-Path $PSScriptRoot $file }
    Copy-Item -LiteralPath $source -Destination (Join-Path $stage $file) -Force
}
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zipPath = Join-Path $workspace 'dist\SpireChoiceDelta-v0.2.24.zip'
$stream = [System.IO.File]::Open($zipPath, [System.IO.FileMode]::Create)
$zip = [System.IO.Compression.ZipArchive]::new($stream, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($file in $files) {
        $entry = 'SpireChoiceDelta/' + $file.Replace('\','/')
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, (Join-Path $stage $file), $entry) | Out-Null
    }
} finally { $zip.Dispose(); $stream.Dispose() }
Get-FileHash -LiteralPath $zipPath -Algorithm SHA256 | Format-List
Write-Output "Package: $zipPath"
