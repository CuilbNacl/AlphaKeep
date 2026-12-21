$ErrorActionPreference="Stop"
Set-Location -LiteralPath $PSScriptRoot
$env:TEMP="$PSScriptRoot\build"
$env:TMP=$env:TEMP
$env:DOTNET_CLI_TELEMETRY_OPTOUT="1"
New-Item -ItemType Directory -Force build,dist | Out-Null
if (Test-Path -LiteralPath "build\app") { Remove-Item -Recurse -Force -LiteralPath "build\app" }
dotnet publish src -c Release -o build\app --ignore-failed-sources
if($LASTEXITCODE -ne 0){throw "Publish failed"}
$exe = Get-Item -LiteralPath "build\app\AlphaKeep.exe"
$setupText = Get-Content -LiteralPath "Setup.iss" -Raw
if ($setupText -match 'VersionInfoVersion=([0-9.]+)') {
    $expectedVer = $matches[1]
    if ($exe.VersionInfo.FileVersion -ne $expectedVer) { throw "Version mismatch: $($exe.VersionInfo.FileVersion) != $expectedVer" }
}
if ($exe.Length -lt 50MB) { throw "AlphaKeep.exe too small ($($exe.Length) bytes): expected single-file publish" }
if (Test-Path -LiteralPath "build\app\AlphaKeep.dll") { throw "Unexpected loose AlphaKeep.dll in build\app" }
& "$PSScriptRoot\tools\Inno\ISCC.exe" /Qp Setup.iss > build\setup.log
if($LASTEXITCODE -ne 0){Get-Content build\setup.log -Tail 12;throw "Inno Setup failed"}
$installers = @(Get-ChildItem -LiteralPath dist -File -Filter 'AlphaKeep-*-Setup-x64.exe' | Sort-Object Name)
if (!$installers.Count) { throw 'No installers to checksum' }
$lines = foreach ($installer in $installers) {
    $hash = Get-FileHash -LiteralPath $installer.FullName -Algorithm SHA256
    '{0}  {1}' -f $hash.Hash, $installer.Name
}
$manifest = Join-Path $PSScriptRoot 'dist\SHA256SUMS.txt'
[IO.File]::WriteAllLines("$manifest.new", [string[]]$lines, [Text.Encoding]::ASCII)
if ([IO.File]::Exists($manifest)) {
    [IO.File]::Replace("$manifest.new", $manifest, "$manifest.bak")
    [IO.File]::Delete("$manifest.bak")
} else {
    [IO.File]::Move("$manifest.new", $manifest)
}

