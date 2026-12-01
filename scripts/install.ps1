$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $root
Write-Host "ClipEngine AI - Windows setup"
$osInfo = Get-CimInstance Win32_OperatingSystem
Write-Host "$($osInfo.Caption) build $($osInfo.BuildNumber)"
if ([int]$osInfo.BuildNumber -lt 10240) { throw 'Windows 10 or 11 is required.' }
function Refresh-AppPath {
    $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User') + ';' + $env:Path
}
function Install-Tool($id, $name) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw "Install $name and run install.bat again. Windows App Installer provides winget." }
    if ((Read-Host "Install the free $name dependency using Windows Package Manager? [Y/N]") -notmatch '^y') { throw "$name is required for this setup." }
    & winget install --exact --id $id --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) { throw "$name installation did not finish." }
    Refresh-AppPath
}
$py = Get-Command py -ErrorAction SilentlyContinue
$pyPath = $null
if ($py) { $pyPath = & py -3.11 -c "import sys;print(sys.executable)" 2>$null }
if (-not $pyPath) {
    $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($pythonCmd -and $pythonCmd.Source -notlike '*WindowsApps*') { $pyPath = & python -c "import sys;print(sys.executable if sys.version_info[:2]==(3,11) else '')" }
}
if (-not $pyPath) { Install-Tool 'Python.Python.3.11' 'Python 3.11'; $pyPath = & py -3.11 -c "import sys;print(sys.executable)" }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { Install-Tool 'OpenJS.NodeJS.LTS' 'Node.js LTS' }
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    $wg = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
    $ff = Get-ChildItem -Path (Join-Path $wg 'Gyan.FFmpeg*\ffmpeg*\bin\ffmpeg.exe') -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $ff) { Install-Tool 'Gyan.FFmpeg' 'FFmpeg' }
}
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    $ollamaFolder=Join-Path $env:LOCALAPPDATA 'Programs\Ollama'
    if (Test-Path -LiteralPath (Join-Path $ollamaFolder 'ollama.exe')) { $env:Path += ';' + $ollamaFolder } else { Install-Tool 'Ollama.Ollama' 'Ollama' }
}
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) { & nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv } else { Write-Host 'CPU mode available. NVIDIA GPU not detected.' }
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    & $pyPath -m venv .venv
    if ($LASTEXITCODE) { throw 'Python environment creation failed.' }
}
$pythonExe=Join-Path $root '.venv\Scripts\python.exe'
& $pythonExe -m ensurepip --upgrade
& $pythonExe -m pip install --upgrade pip
& $pythonExe -m pip install -r requirements.txt
if ($LASTEXITCODE) { throw 'Python dependency installation failed. Rerun install.bat to resume.' }
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    & $pythonExe -c "from backend.hardware import speech_runtime; import sys; sys.exit(0 if speech_runtime() else 1)"
    if ($LASTEXITCODE -ne 0 -and (Read-Host 'Install optional NVIDIA speech acceleration in the studio environment? This downloads more than 1 GB. CPU transcription also works. [Y/N]') -match '^y') {
        & $pythonExe -m pip install --only-binary=:all: 'nvidia-cublas-cu12==12.9.1.4' 'nvidia-cudnn-cu12>=9.1,<10'
        if ($LASTEXITCODE -ne 0) { Write-Host 'GPU speech libraries were unavailable. CPU transcription will be used.' }
    }
}
$env:NODE_USE_SYSTEM_CA='1'
& npm.cmd ci --no-audit --no-fund
if ($LASTEXITCODE) { throw 'Frontend dependency installation failed.' }
& $pythonExe scripts\models.py
if ($LASTEXITCODE) { throw 'Local model setup did not finish. Rerun install.bat to resume.' }
& npm.cmd run build
if ($LASTEXITCODE) { throw 'Dashboard build failed.' }
& $pythonExe -m backend.launch start --no-browser
if ($LASTEXITCODE) { throw 'The service health check failed.' }
if ((Read-Host 'Create a desktop shortcut? [Y/N]') -match '^y') {
    $sc=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'ClipEngine AI.lnk'))
    $sc.TargetPath=Join-Path $root 'start.bat'; $sc.WorkingDirectory=$root; $sc.Save()
}
if ((Read-Host 'Start the studio automatically when you sign in to Windows? [Y/N]') -match '^y') {
    $startup=New-ScheduledTaskAction -Execute $pythonExe -Argument '-m backend.launch start --no-browser' -WorkingDirectory $root
    $trigger=New-ScheduledTaskTrigger -AtLogOn -User ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name)
    Register-ScheduledTask -TaskName 'ClipEngine AI Studio' -Action $startup -Trigger $trigger -Description "Local studio in $root" -Force | Out-Null
}
Write-Host 'Setup complete. Use start.bat to open your studio.'
