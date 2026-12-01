$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
if (-not (Test-Path -LiteralPath (Join-Path $root 'backend\service.py'))) { throw 'This is not a ClipEngine install folder.' }
Write-Host 'This removes the studio runtime, installed frontend packages, and its startup shortcut. Your source videos, clips, database and project files are kept.'
if ((Read-Host 'Uninstall this local runtime? [Y/N]') -notmatch '^y') { return }
$py=Join-Path $root '.venv\Scripts\python.exe'
if (Test-Path -LiteralPath $py) { Push-Location -LiteralPath $root; try { & $py -m backend.launch stop; if ($LASTEXITCODE) { throw 'Stop the running studio first.' } } finally { Pop-Location } }
foreach ($name in @('.venv','node_modules')) {
    $dest=[IO.Path]::GetFullPath((Join-Path $root $name))
    if ([IO.Path]::GetDirectoryName($dest) -ne $root) { throw 'Invalid runtime folder.' }
    if (Test-Path -LiteralPath $dest) {
        $item=Get-Item -LiteralPath $dest -Force
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Linked runtime folder requires manual removal.' }
        Remove-Item -LiteralPath $dest -Recurse -Force
    }
}
$task=Get-ScheduledTask -TaskName 'ClipEngine AI Studio' -ErrorAction SilentlyContinue
if ($task -and $task.Actions[0].WorkingDirectory -eq $root) { Unregister-ScheduledTask -TaskName $task.TaskName -Confirm:$false }
$shortcut=Join-Path ([Environment]::GetFolderPath('Desktop')) 'ClipEngine AI.lnk'
if (Test-Path -LiteralPath $shortcut) {
    $sc=(New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
    if ($sc.TargetPath -eq (Join-Path $root 'start.bat')) { Remove-Item -LiteralPath $shortcut }
}
$loginShortcut=Join-Path ([Environment]::GetFolderPath('Startup')) 'ClipEngine AI Studio.lnk'
if (Test-Path -LiteralPath $loginShortcut) {
    $sc=(New-Object -ComObject WScript.Shell).CreateShortcut($loginShortcut)
    if ($sc.TargetPath -eq (Join-Path $root '.venv\Scripts\pythonw.exe') -and $sc.WorkingDirectory -eq $root) { Remove-Item -LiteralPath $loginShortcut }
}
Write-Host 'Runtime uninstalled. To return, run install.bat.'
