param([Parameter(Mandatory)][string]$Installer)
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:RUNNER_TEMP ("Syzygy install " + [guid]::NewGuid())
$data = Join-Path $env:RUNNER_TEMP ("Syzygy data " + [guid]::NewGuid())
$marker = Join-Path $data "Syzygy\runs\preserve.txt"
New-Item -ItemType Directory -Force (Split-Path $marker) | Out-Null
Set-Content $marker "preserve"

function Install-Syzygy {
    $process = Start-Process -FilePath $Installer -ArgumentList "/S /D=$root" -PassThru -Wait
    if ($process.ExitCode -ne 0) { throw "Install failed ($($process.ExitCode))" }
}

Install-Syzygy
try {
    $app = Join-Path $root 'syzygy.exe'
    if (!(Test-Path $app)) { throw "Installed application missing" }
    $engine = Get-ChildItem -LiteralPath $root -Filter 'engine.exe' -Recurse | Select-Object -First 1
    if (!$engine) { throw "Installed engine missing" }
    python -B packaging/smoke.py $engine.FullName
    if ($LASTEXITCODE) { throw "Installed engine smoke failed" }

    $env:LOCALAPPDATA = $data
    $hostProcess = Start-Process -FilePath $app -PassThru
    try {
        $elapsed = [Diagnostics.Stopwatch]::StartNew()
        do {
            $hostProcess.Refresh()
            if ($hostProcess.HasExited) { throw "Desktop exited during startup" }
            $child = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($hostProcess.Id)" |
                Where-Object { $_.ExecutablePath -eq $engine.FullName } | Select-Object -First 1
            if (!$child) { Start-Sleep -Milliseconds 500 }
        } until ($child -or $elapsed.Elapsed.TotalSeconds -gt 30)
        if (!$child -or !($hostProcess.WaitForInputIdle(30000))) { throw "Desktop did not start" }
        $second = Start-Process -FilePath $app -PassThru
        if (!$second.WaitForExit(15000)) {
            $second.Kill()
            throw "Duplicate desktop instance did not exit"
        }
    } finally {
        if (!$hostProcess.HasExited) { $hostProcess.Kill() }
        if (!$hostProcess.WaitForExit(10000)) { throw "Desktop did not exit" }
    }
    $childProcess = Get-Process -Id $child.ProcessId -ErrorAction SilentlyContinue
    if ($childProcess -and !$childProcess.WaitForExit(10000)) { throw "Orphan engine after desktop shutdown" }
    Install-Syzygy
    if (!(Test-Path $marker)) { throw "Reinstall removed local data" }
} finally {
    $uninstaller = Join-Path $root 'uninstall.exe'
    if (Test-Path $uninstaller) { Start-Process $uninstaller -ArgumentList '/S' -Wait }
    if (!(Test-Path $marker)) { throw "Uninstall removed local data" }
}
