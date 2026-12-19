$ErrorActionPreference = 'Stop'

$ProjectRoot = [System.IO.Path]::GetFullPath($PSScriptRoot).TrimEnd('\')
$ProjectPrefix = $ProjectRoot + '\'
$LocalPythonDirectory = Join-Path $ProjectRoot '.python-runtime-3.14'
$FreshInstallMarkerPath = Join-Path $ProjectRoot '.fresh-install-test'
$KnownTargets = @(
    '.venv',
    '.python-runtime-3.14',
    '.pytest_cache',
    'logs',
    'config.json',
    'download_history.json',
    'download_history.json.tmp',
    'yt-dlp.exe',
    'yt-dlp.exe.update',
    'ffmpeg.exe',
    'ffplay.exe',
    'ffprobe.exe',
    'aria2c.exe'
)

Write-Host 'This reset removes app-generated runtimes, settings, logs, and media tools.' -ForegroundColor Yellow
Write-Host 'It preserves source code, the local Git repository, and downloaded media outside this project.'
Write-Host 'Other Python installations and the shared Edge WebView2 runtime are not removed.'
Write-Host ''

$runningAppProcesses = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    $commandLine = [string]$_.CommandLine
    $commandLine.IndexOf($ProjectRoot, [System.StringComparison]::OrdinalIgnoreCase) -ge 0 -and
    $commandLine -match '(?i)(run_gui|main)\.py'
}
if ($runningAppProcesses) {
    Write-Host 'Close the running app before resetting these files:' -ForegroundColor Red
    $runningAppProcesses | ForEach-Object {
        Write-Host ("PID {0}: {1}" -f $_.ProcessId, $_.CommandLine)
    }
    Read-Host 'Press Enter to close'
    exit 1
}

# Remove only the legacy Python registration created by this project's former installer flow.
$pythonInstallPathKey = 'HKCU:\Software\Python\PythonCore\3.14\InstallPath'
if (Test-Path -LiteralPath $pythonInstallPathKey) {
    $pythonInstallRegistration = Get-ItemProperty -LiteralPath $pythonInstallPathKey -ErrorAction SilentlyContinue
    $registeredPythonPath = [string]$pythonInstallRegistration.PSObject.Properties['(default)'].Value
    if ($registeredPythonPath) {
        $registeredPythonPath = [System.IO.Path]::GetFullPath([string]$registeredPythonPath).TrimEnd('\')
        $expectedPythonPath = [System.IO.Path]::GetFullPath($LocalPythonDirectory).TrimEnd('\')
        if ($registeredPythonPath.Equals($expectedPythonPath, [System.StringComparison]::OrdinalIgnoreCase)) {
            Write-Host 'Removing the stale per-user Python registration for this project...'
            Remove-Item -LiteralPath 'HKCU:\Software\Python\PythonCore\3.14' -Recurse -Force
        }
    }
}

$targets = [System.Collections.Generic.List[string]]::new()
foreach ($relativePath in $KnownTargets) {
    $fullPath = [System.IO.Path]::GetFullPath((Join-Path $ProjectRoot $relativePath))
    if (-not $fullPath.StartsWith($ProjectPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to remove a path outside the project: $fullPath"
    }
    if (Test-Path -LiteralPath $fullPath) {
        $item = Get-Item -LiteralPath $fullPath -Force
        if ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            throw "Refusing to remove a linked or redirected path: $fullPath"
        }
        $targets.Add($fullPath)
    }
}

# Remove known generated directories first so cache discovery does not traverse the venv.
foreach ($fullPath in $targets) {
    Remove-Item -LiteralPath $fullPath -Recurse -Force
    Write-Host "Removed $([System.IO.Path]::GetFileName($fullPath))"
}

$cacheDirectories = Get-ChildItem -LiteralPath $ProjectRoot -Directory -Force -Recurse -ErrorAction SilentlyContinue |
    Where-Object {
        $_.Name -eq '__pycache__' -and
        -not $_.FullName.StartsWith(($ProjectRoot + '\.git\'), [System.StringComparison]::OrdinalIgnoreCase) -and
        -not ($_.Attributes -band [System.IO.FileAttributes]::ReparsePoint)
    }
foreach ($cacheDirectory in $cacheDirectories) {
    Remove-Item -LiteralPath $cacheDirectory.FullName -Recurse -Force
    Write-Host "Removed Python cache at $($cacheDirectory.FullName.Substring($ProjectPrefix.Length))"
}

Set-Content -LiteralPath $FreshInstallMarkerPath -Value 'force project-local Python for the next setup' -Encoding ASCII
Remove-Item -LiteralPath (Join-Path $ProjectRoot '.setup-ready') -Force -ErrorAction SilentlyContinue
Write-Host ''
Write-Host 'Reset complete. The next setup will download Python into this project even if system Python is installed.' -ForegroundColor Green
Write-Host 'Double-click Start Video Downloader.bat to begin the clean installation.' -ForegroundColor Green
Read-Host 'Press Enter to close'
