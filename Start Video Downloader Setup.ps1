$ErrorActionPreference = 'Stop'
$env:PYTHONNOUSERSITE = '1'
if (Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue) {
    $PSNativeCommandUseErrorActionPreference = $false
}

$ProjectRoot = [System.IO.Path]::GetFullPath($PSScriptRoot).TrimEnd('\')
$RequirementsPath = Join-Path $ProjectRoot 'requirements.txt'
$MainPath = Join-Path $ProjectRoot 'main.py'
$GuiPath = Join-Path $ProjectRoot 'run_gui.py'
$VenvPath = Join-Path $ProjectRoot '.venv'
$LocalPythonDirectory = Join-Path $ProjectRoot '.python-runtime-3.14'
$LocalPythonPath = Join-Path $LocalPythonDirectory 'python.exe'
$LocalPythonwPath = Join-Path $LocalPythonDirectory 'pythonw.exe'
$LocalSitePackagesPath = Join-Path $LocalPythonDirectory 'Lib\site-packages'
$FreshInstallMarkerPath = Join-Path $ProjectRoot '.fresh-install-test'
$SetupReadyMarkerPath = Join-Path $ProjectRoot '.setup-ready'
$MinimumPythonVersion = [version]'3.10'
$BootstrapPythonVersion = '3.14.10'
$BootstrapPythonUrl = "https://www.python.org/ftp/python/$BootstrapPythonVersion/python-$BootstrapPythonVersion-embed-amd64.zip"
$BootstrapPythonSha256 = '90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159'
$PipBootstrapVersion = '26.3'

function Get-CompatiblePython {
    param([Parameter(Mandatory = $true)][string]$ExecutablePath)

    if (-not (Test-Path -LiteralPath $ExecutablePath -PathType Leaf)) {
        return $null
    }

    try {
        $versionText = & $ExecutablePath -c "import sys; print('%d.%d' % (sys.version_info[0], sys.version_info[1]))" 2>$null
        if ($LASTEXITCODE -ne 0) {
            return $null
        }

        $parsedVersion = [version]([string]$versionText).Trim()
        if ($parsedVersion -lt $MinimumPythonVersion) {
            return $null
        }

        return [PSCustomObject]@{
            Path       = $ExecutablePath
            Version    = $parsedVersion
            IsEmbedded = (Test-IsEmbeddedPythonPath -ExecutablePath $ExecutablePath)
        }
    }
    catch {
        return $null
    }
}

function Test-PythonInstallManagerAvailable {
    try {
        $managerPackage = Get-AppxPackage -Name 'PythonSoftwareFoundation.PythonManager' -ErrorAction SilentlyContinue | Select-Object -First 1
        return ($null -ne $managerPackage)
    }
    catch {
        return $false
    }
}

function Test-IsWindowsAppsAlias {
    param([Parameter(Mandatory = $true)][string]$ExecutablePath)

    $aliasDirectory = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps'
    return $ExecutablePath.StartsWith(
        ($aliasDirectory.TrimEnd('\') + '\'),
        [System.StringComparison]::OrdinalIgnoreCase
    )
}

function Get-InstalledPythonCandidates {
    $candidates = @()
    $launcher = Get-Command 'py.exe' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1

    if ($null -ne $launcher -and (-not (Test-IsWindowsAppsAlias -ExecutablePath $launcher.Source) -or (Test-PythonInstallManagerAvailable))) {
        $launcherOutput = @(& $launcher.Source -0p 2>$null)
        foreach ($line in $launcherOutput) {
            $match = [regex]::Match([string]$line, '(?i)(?<path>[A-Z]:\\.*?python(?:w)?\.exe)\s*$')
            if ($match.Success) {
                $candidates += $match.Groups['path'].Value
            }
        }
    }

    foreach ($commandName in @('python.exe', 'python3.exe')) {
        $commands = Get-Command $commandName -CommandType Application -All -ErrorAction SilentlyContinue
        foreach ($command in $commands) {
            if ($command.Source -and $command.Source -notlike (Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\*')) {
                $candidates += $command.Source
            }
        }
    }

    return @($candidates | Select-Object -Unique)
}

function Get-BestCompatiblePython {
    $localPython = Get-CompatiblePython -ExecutablePath $LocalPythonPath
    $compatible = @()
    if ($null -ne $localPython) {
        if ($localPython.IsEmbedded -and (Test-EmbeddedPythonReady -ExecutablePath $LocalPythonPath)) {
            $compatible += $localPython
        }
        elseif (-not $localPython.IsEmbedded -and (Test-PythonRuntimePrerequisites -ExecutablePath $LocalPythonPath)) {
            $compatible += $localPython
        }
    }

    foreach ($candidate in (Get-InstalledPythonCandidates)) {
        $python = Get-CompatiblePython -ExecutablePath $candidate
        if ($null -ne $python -and (Test-PythonRuntimePrerequisites -ExecutablePath $candidate)) {
            $compatible += $python
        }
    }

    if ($compatible.Count -gt 0) {
        return ($compatible | Sort-Object -Property Version -Descending | Select-Object -First 1)
    }

    return $null
}

function Get-PythonManagerExecutable {
    $launchers = @()
    $managerCommand = Get-Command 'pymanager.exe' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -ne $managerCommand) {
        $launchers += $managerCommand
    }

    $launcher = Get-Command 'py.exe' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -ne $launcher -and ($launchers.Count -eq 0 -or $launcher.Source -ne $launchers[0].Source)) {
        $launchers += $launcher
    }

    foreach ($candidate in $launchers) {
        if ((Test-IsWindowsAppsAlias -ExecutablePath $candidate.Source) -and -not (Test-PythonInstallManagerAvailable)) {
            continue
        }

        try {
            $helpText = (& $candidate.Source install --help 2>$null | Out-String)
            $helpExitCode = $LASTEXITCODE
            if ($helpExitCode -eq 0 -and $helpText -match '(?m)--target(?:=|\s|<)') {
                return $candidate.Source
            }
        }
        catch {
            continue
        }
    }

    return $null
}

function Test-PythonRuntimePrerequisites {
    param([Parameter(Mandatory = $true)][string]$ExecutablePath)

    $runtimeCheckCode = @'
import sys
try:
    import ensurepip, venv
except Exception:
    sys.exit(1)
'@
    & $ExecutablePath -c $runtimeCheckCode 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Test-IsEmbeddedPythonPath {
    param([Parameter(Mandatory = $true)][string]$ExecutablePath)

    $runtimeDirectory = Split-Path -Parent $ExecutablePath
    return (
        (Test-Path -LiteralPath (Join-Path $runtimeDirectory 'python314._pth') -PathType Leaf) -or
        (Test-Path -LiteralPath (Join-Path $runtimeDirectory 'python._pth') -PathType Leaf)
    )
}

function Test-EmbeddedPythonReady {
    param([Parameter(Mandatory = $true)][string]$ExecutablePath)

    if (-not (Test-IsEmbeddedPythonPath -ExecutablePath $ExecutablePath)) {
        return $false
    }

    & $ExecutablePath -m pip --version 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Configure-EmbeddedPythonPath {
    $pthFile = Get-ChildItem -LiteralPath $LocalPythonDirectory -Filter '*._pth' -File | Select-Object -First 1
    if ($null -eq $pthFile) {
        throw 'The portable Python package did not contain its path configuration file.'
    }

    $pthLines = @(Get-Content -LiteralPath $pthFile.FullName | Where-Object { $_ -ne 'import site' })
    foreach ($requiredPath in @('Lib\site-packages', '..')) {
        if ($pthLines -notcontains $requiredPath) {
            $pthLines += $requiredPath
        }
    }
    $pthLines += 'import site'
    Set-Content -LiteralPath $pthFile.FullName -Value $pthLines -Encoding ASCII
}

function Confirm-SetupDownload {
    param(
        [Parameter(Mandatory = $true)][string]$Title,
        [Parameter(Mandatory = $true)][string]$Message
    )

    Add-Type -AssemblyName System.Windows.Forms
    $answer = [System.Windows.Forms.MessageBox]::Show(
        $Message,
        $Title,
        [System.Windows.Forms.MessageBoxButtons]::YesNo,
        [System.Windows.Forms.MessageBoxIcon]::Question,
        [System.Windows.Forms.MessageBoxDefaultButton]::Button2
    )
    return ($answer -eq [System.Windows.Forms.DialogResult]::Yes)
}

function Show-SetupCancelled {
    param([Parameter(Mandatory = $true)][string]$Message)

    Add-Type -AssemblyName System.Windows.Forms
    [void][System.Windows.Forms.MessageBox]::Show(
        $Message,
        'Setup cancelled',
        [System.Windows.Forms.MessageBoxButtons]::OK,
        [System.Windows.Forms.MessageBoxIcon]::Information
    )
}

function Remove-ProjectDirectory {
    param([Parameter(Mandatory = $true)][string]$Path)

    $fullPath = [System.IO.Path]::GetFullPath($Path).TrimEnd('\')
    $projectPrefix = $ProjectRoot + '\'
    if (-not $fullPath.StartsWith($projectPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw 'A generated setup directory was outside the project folder.'
    }

    if (Test-Path -LiteralPath $fullPath) {
        Remove-Item -LiteralPath $fullPath -Recurse -Force
    }
}

function Get-VenvBaseDirectory {
    param([Parameter(Mandatory = $true)][string]$EnvironmentDirectory)

    $configurationPath = Join-Path $EnvironmentDirectory 'pyvenv.cfg'
    if (-not (Test-Path -LiteralPath $configurationPath -PathType Leaf)) {
        return $null
    }

    $homeLine = Get-Content -LiteralPath $configurationPath | Where-Object { $_ -match '^\s*home\s*=' } | Select-Object -First 1
    if ($homeLine -and $homeLine -match '^\s*home\s*=\s*(.+?)\s*$') {
        return $Matches[1].Trim('"')
    }

    return $null
}

function Test-RequiredPythonModules {
    param([Parameter(Mandatory = $true)][string]$ExecutablePath)

    $moduleCheckCode = @'
import sys
try:
    import requests, webview, psutil
    from PIL import Image
except Exception:
    sys.exit(1)
'@
    & $ExecutablePath -c $moduleCheckCode 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Get-Sha256Hex {
    param([Parameter(Mandatory = $true)][string]$LiteralPath)

    $sha256 = [System.Security.Cryptography.SHA256]::Create()
    try {
        $stream = [System.IO.File]::OpenRead($LiteralPath)
        try {
            $hashBytes = $sha256.ComputeHash($stream)
            return ([System.BitConverter]::ToString($hashBytes).Replace('-', '').ToLowerInvariant())
        }
        finally {
            $stream.Dispose()
        }
    }
    finally {
        $sha256.Dispose()
    }
}

function Install-LocalPython {
    if (-not [System.Environment]::Is64BitOperatingSystem) {
        throw 'This project includes 64-bit Windows media tools and requires 64-bit Windows.'
    }

    Write-Host "No compatible Python was found. Downloading the portable Python $BootstrapPythonVersion package..."
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $archivePath = Join-Path $env:TEMP "VideoDownloader-Python-$BootstrapPythonVersion-$([guid]::NewGuid().ToString('N')).zip"
    $pipWheelPath = Join-Path $env:TEMP "VideoDownloader-pip-$PipBootstrapVersion-$([guid]::NewGuid().ToString('N')).whl"

    try {
        Invoke-WebRequest -Uri $BootstrapPythonUrl -OutFile $archivePath -UseBasicParsing
        $archiveHash = Get-Sha256Hex -LiteralPath $archivePath
        if ($archiveHash -ne $BootstrapPythonSha256) {
            throw 'The portable Python archive failed its SHA-256 integrity check.'
        }

        if (Test-Path -LiteralPath $LocalPythonDirectory) {
            Remove-ProjectDirectory -Path $LocalPythonDirectory
        }

        New-Item -ItemType Directory -Path $LocalPythonDirectory -Force | Out-Null
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [System.IO.Compression.ZipFile]::ExtractToDirectory($archivePath, $LocalPythonDirectory)

        New-Item -ItemType Directory -Path $LocalSitePackagesPath -Force | Out-Null
        Configure-EmbeddedPythonPath

        Write-Host "Bootstrapping pip $PipBootstrapVersion inside the project runtime..."
        $pipMetadata = Invoke-RestMethod -Uri "https://pypi.org/pypi/pip/$PipBootstrapVersion/json" -UseBasicParsing
        $pipWheel = @($pipMetadata.urls | Where-Object { $_.filename -eq "pip-$PipBootstrapVersion-py3-none-any.whl" } | Select-Object -First 1)
        if ($pipWheel.Count -eq 0) {
            throw "The pip $PipBootstrapVersion wheel was not found on PyPI."
        }
        Invoke-WebRequest -Uri $pipWheel[0].url -OutFile $pipWheelPath -UseBasicParsing
        $pipHash = Get-Sha256Hex -LiteralPath $pipWheelPath
        if ($pipHash -ne ([string]$pipWheel[0].digests.sha256).ToLowerInvariant()) {
            throw 'The downloaded pip package failed its SHA-256 integrity check.'
        }
        [System.IO.Compression.ZipFile]::ExtractToDirectory($pipWheelPath, $LocalSitePackagesPath)

        $python = Get-CompatiblePython -ExecutablePath $LocalPythonPath
        if ($null -eq $python -or -not (Test-EmbeddedPythonReady -ExecutablePath $LocalPythonPath)) {
            throw "The portable Python runtime could not be prepared at $LocalPythonDirectory."
        }
        return $python
    }
    finally {
        foreach ($temporaryPath in @($archivePath, $pipWheelPath)) {
            if (Test-Path -LiteralPath $temporaryPath -PathType Leaf) {
                Remove-Item -LiteralPath $temporaryPath -Force
            }
        }
    }
}

try {
    if (Test-Path -LiteralPath $SetupReadyMarkerPath -PathType Leaf) {
        Remove-Item -LiteralPath $SetupReadyMarkerPath -Force
    }

    if (-not (Test-Path -LiteralPath $RequirementsPath -PathType Leaf)) {
        throw 'requirements.txt was not found in the project folder.'
    }
    if (-not (Test-Path -LiteralPath $MainPath -PathType Leaf)) {
        throw 'main.py was not found in the project folder.'
    }

    $venvPythonPath = Join-Path $VenvPath 'Scripts\python.exe'
    $venvPythonwPath = Join-Path $VenvPath 'Scripts\pythonw.exe'
    $freshInstallTestMode = Test-Path -LiteralPath $FreshInstallMarkerPath -PathType Leaf
    $venvIsValid = $false
    $useEmbeddedPython = $false

    if ($freshInstallTestMode -and (Test-Path -LiteralPath $VenvPath -PathType Container)) {
        Write-Host 'Fresh-install test mode is active. Removing the existing virtual environment...'
        Remove-ProjectDirectory -Path $VenvPath
    }

    if (-not $freshInstallTestMode -and (Test-Path -LiteralPath $VenvPath -PathType Container)) {
        $venvBaseDirectory = Get-VenvBaseDirectory -EnvironmentDirectory $VenvPath
        $venvPython = Get-CompatiblePython -ExecutablePath $venvPythonPath
        $basePythonPath = if ($venvBaseDirectory) { Join-Path $venvBaseDirectory 'python.exe' } else { $null }
        if ($null -ne $venvPython -and $basePythonPath -and (Test-Path -LiteralPath $basePythonPath -PathType Leaf)) {
            $venvIsValid = $true
        }
        else {
            if (-not (Test-Path -LiteralPath (Join-Path $VenvPath 'pyvenv.cfg') -PathType Leaf)) {
                throw 'The .venv folder exists but is not a Python virtual environment. Rename it and start again.'
            }
            Write-Host 'Refreshing the project Python environment...'
            Remove-ProjectDirectory -Path $VenvPath
        }
    }

    if (-not $venvIsValid) {
        if ($freshInstallTestMode) {
            $basePython = Get-CompatiblePython -ExecutablePath $LocalPythonPath
            if ($null -eq $basePython -or -not $basePython.IsEmbedded -or -not (Test-EmbeddedPythonReady -ExecutablePath $LocalPythonPath)) {
                $pythonConsentMessage = "Fresh-install test mode is active. Download Python $BootstrapPythonVersion into this project so the test uses its own clean runtime?"
                if (-not (Confirm-SetupDownload -Title 'Download private Python for fresh-install test' -Message $pythonConsentMessage)) {
                    Show-SetupCancelled -Message 'The fresh-install test was cancelled. Its marker remains so setup can be retried.'
                    exit 0
                }
                $basePython = Install-LocalPython
            }
            $useEmbeddedPython = $true
        }
        else {
            $basePython = Get-BestCompatiblePython
            if ($null -eq $basePython) {
                $pythonConsentMessage = "Python $BootstrapPythonVersion is required because no Python 3.10 or newer was found.`r`n`r`nDownload and install it in the project folder?"
                if (-not (Confirm-SetupDownload -Title 'Python is required' -Message $pythonConsentMessage)) {
                    Show-SetupCancelled -Message 'Setup was cancelled. Python 3.10 or newer is required to run this app.'
                    exit 0
                }
                $basePython = Install-LocalPython
            }
            $useEmbeddedPython = [bool]$basePython.IsEmbedded
        }

        if ($useEmbeddedPython) {
            Write-Host "Using portable Python $($basePython.Version) from the project folder..."
        }
        else {
            Write-Host "Preparing the project virtual environment with Python $($basePython.Version)..."
            & $basePython.Path -m venv $VenvPath
            if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $venvPythonPath -PathType Leaf)) {
                throw 'The project Python environment could not be created.'
            }
        }
    }

    if ($venvIsValid) {
        $appPythonPath = $venvPythonPath
        $appPythonwPath = $venvPythonwPath
        $packageDirectory = $VenvPath
    }
    elseif ($useEmbeddedPython) {
        $appPythonPath = $LocalPythonPath
        $appPythonwPath = $LocalPythonwPath
        $packageDirectory = $LocalPythonDirectory
    }
    else {
        $appPythonPath = $venvPythonPath
        $appPythonwPath = $venvPythonwPath
        $packageDirectory = $VenvPath
    }

    if ($useEmbeddedPython) {
        Configure-EmbeddedPythonPath
    }

    $requirementsHash = (Get-Sha256Hex -LiteralPath $RequirementsPath).ToUpperInvariant()
    $stampPath = Join-Path $packageDirectory '.requirements.sha256'
    $stampMatches = $false
    if (Test-Path -LiteralPath $stampPath -PathType Leaf) {
        $stampMatches = (Get-Content -LiteralPath $stampPath -Raw).Trim() -eq $requirementsHash
    }
    $modulesPresent = Test-RequiredPythonModules -ExecutablePath $appPythonPath

    if (-not $stampMatches -or -not $modulesPresent) {
        $packageNames = @(Get-Content -LiteralPath $RequirementsPath | Where-Object { $_.Trim() -and -not $_.Trim().StartsWith('#') } | ForEach-Object { ($_ -split '[<>=!~; ]')[0].Trim() })
        $packageList = $packageNames -join ', '
        $packageConsentMessage = "These required packages are missing or need setup:`r`n$packageList`r`n`r`nDownload and install them inside the project's runtime?"
        if (-not (Confirm-SetupDownload -Title 'Python packages are required' -Message $packageConsentMessage)) {
            Show-SetupCancelled -Message 'Setup was cancelled. The required Python packages are needed to run this app.'
            exit 0
        }

        Write-Host 'Installing the required Python packages in the project runtime...'
        if ($useEmbeddedPython) {
            $setuptoolsPath = Join-Path $LocalSitePackagesPath 'setuptools'
            if (-not (Test-Path -LiteralPath $setuptoolsPath -PathType Container)) {
                Write-Host 'Installing the local Python package build tool...'
                $buildToolArguments = @('-m', 'pip', 'install', '--disable-pip-version-check', '--upgrade', '--target', $LocalSitePackagesPath, 'setuptools')
                if ($freshInstallTestMode) {
                    $buildToolArguments += '--no-cache-dir'
                }
                & $appPythonPath @buildToolArguments
                if ($LASTEXITCODE -ne 0) {
                    throw 'The local Python package build tool could not be installed.'
                }
            }

            $pipArguments = @('-m', 'pip', 'install', '--disable-pip-version-check', '--no-build-isolation', '--upgrade', '--target', $LocalSitePackagesPath, '-r', $RequirementsPath)
            if ($freshInstallTestMode) {
                $pipArguments += '--no-cache-dir'
            }
            & $appPythonPath @pipArguments
        }
        elseif ($freshInstallTestMode) {
            & $appPythonPath -m pip install --disable-pip-version-check --no-cache-dir -r $RequirementsPath
        }
        else {
            & $appPythonPath -m pip install --disable-pip-version-check -r $RequirementsPath
        }
        if ($LASTEXITCODE -ne 0) {
            throw 'One or more required Python packages could not be installed.'
        }
        if (-not (Test-RequiredPythonModules -ExecutablePath $appPythonPath)) {
            throw 'The required Python packages are still unavailable after installation.'
        }
        Set-Content -LiteralPath $stampPath -Value $requirementsHash -Encoding ASCII
    }

    $requiredMediaTools = @('yt-dlp.exe', 'ffmpeg.exe', 'ffplay.exe', 'ffprobe.exe')
    $missingMediaTools = @()
    foreach ($tool in $requiredMediaTools) {
        $toolPath = Join-Path $ProjectRoot $tool
        $toolOnPath = Get-Command $tool -CommandType Application -ErrorAction SilentlyContinue
        $requiresProjectCopy = $tool -ieq 'yt-dlp.exe'
        if (-not (Test-Path -LiteralPath $toolPath -PathType Leaf) -and ($requiresProjectCopy -or $null -eq $toolOnPath)) {
            $missingMediaTools += $tool
        }
    }
    if ($missingMediaTools.Count -gt 0) {
        Write-Host 'Some media tools are missing. The application will try to download them when it starts.'
    }

    $aria2Path = Join-Path $ProjectRoot 'aria2c.exe'
    if (-not (Test-Path -LiteralPath $aria2Path -PathType Leaf) -and $null -eq (Get-Command 'aria2c.exe' -CommandType Application -ErrorAction SilentlyContinue)) {
        Write-Host 'The optional aria2c tool is missing; the built-in download engine will remain available.'
    }

    if (Test-Path -LiteralPath $FreshInstallMarkerPath -PathType Leaf) {
        Remove-Item -LiteralPath $FreshInstallMarkerPath -Force
        Write-Host 'Fresh-install test setup completed.'
    }

    $launchTarget = if (Test-Path -LiteralPath $GuiPath -PathType Leaf) { $GuiPath } else { $MainPath }
    Set-Content -LiteralPath $SetupReadyMarkerPath -Value $requirementsHash -Encoding ASCII

    if (Test-Path -LiteralPath $appPythonwPath -PathType Leaf) {
        Start-Process -FilePath $appPythonwPath -ArgumentList ('"' + $launchTarget + '"') -WorkingDirectory $ProjectRoot
    }
    else {
        Start-Process -FilePath $appPythonPath -ArgumentList ('"' + $launchTarget + '"') -WorkingDirectory $ProjectRoot
    }
}
catch {
    Write-Host ''
    Write-Host 'Setup could not be completed. A required component could not be prepared.' -ForegroundColor Red
    Write-Host 'Review the details below. Other Python installations on your computer were not changed or removed.'
    Write-Host "Details: $($_.Exception.Message)" -ForegroundColor Yellow
    if ($_.ScriptStackTrace) {
        Write-Host $_.ScriptStackTrace -ForegroundColor DarkYellow
    }
    exit 1
}
