$ErrorActionPreference = 'Stop'

$ProjectRoot = [System.IO.Path]::GetFullPath($PSScriptRoot).TrimEnd('\')
$DistDir = Join-Path $ProjectRoot 'dist'
$SpecPath = Join-Path $ProjectRoot 'VideoDownloader.spec'
$ExtensionDir = Join-Path $ProjectRoot 'Browser-Media-Extractor2'
$ManifestPath = Join-Path $ExtensionDir 'manifest.json'

$Python = Get-Command 'python' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $Python) {
    throw 'Python was not found on PATH.'
}

Write-Host 'Installing runtime and build dependencies...'
& $Python.Source -m pip install --upgrade pip
& $Python.Source -m pip install -r (Join-Path $ProjectRoot 'requirements.txt') -r (Join-Path $ProjectRoot 'requirements-build.txt')
if ($LASTEXITCODE -ne 0) {
    throw 'Failed to install dependencies.'
}

Write-Host 'Building VideoDownloader.exe with PyInstaller...'
& $Python.Source -m PyInstaller --clean --noconfirm $SpecPath
if ($LASTEXITCODE -ne 0) {
    throw 'PyInstaller build failed.'
}

$ExePath = Join-Path $DistDir 'VideoDownloader.exe'
if (-not (Test-Path -LiteralPath $ExePath -PathType Leaf)) {
    throw "Expected executable not found at $ExePath"
}

Write-Host 'Packaging Browser-Media-Extractor2 extension archive...'
$Manifest = Get-Content -LiteralPath $ManifestPath -Raw | ConvertFrom-Json
$ExtVersion = [string]$Manifest.version
$ExtZipName = "Browser-Media-Extractor2-v$ExtVersion.zip"
$ExtZipPath = Join-Path $DistDir $ExtZipName
if (Test-Path -LiteralPath $ExtZipPath -PathType Leaf) {
    Remove-Item -LiteralPath $ExtZipPath -Force
}
Compress-Archive -Path $ExtensionDir -DestinationPath $ExtZipPath -CompressionLevel Optimal

Write-Host 'Generating SHA256SUMS.txt...'
$Artifacts = @($ExePath, $ExtZipPath)
$ChecksumLines = foreach ($Artifact in $Artifacts) {
    $Hash = (Get-FileHash -LiteralPath $Artifact -Algorithm SHA256).Hash.ToLowerInvariant()
    $Name = [System.IO.Path]::GetFileName($Artifact)
    "$Hash  $Name"
}
$ChecksumPath = Join-Path $DistDir 'SHA256SUMS.txt'
Set-Content -LiteralPath $ChecksumPath -Value $ChecksumLines -Encoding ASCII

Write-Host ''
Write-Host 'Build completed:'
Get-ChildItem -LiteralPath $DistDir -File | Select-Object Name, @{N='MB';E={[math]::Round($_.Length/1MB,2)}} | Format-Table -AutoSize
