# VORA project activation for PowerShell.
# Dot-source this file:  . C:\Users\Deviprasad\Desktop\projects\VORA\activate.ps1
# It is loaded automatically by the PowerShell profile when the terminal is
# inside the VORA project (see the block at the end of the profile).

$global:VoraHome = $PSScriptRoot
if (-not $global:VoraHome) { $global:VoraHome = (Get-Location).Path }
$global:VoraUrl = 'http://127.0.0.1:8000'
$env:VORA_HOME = $global:VoraHome

function global:vora-status {
    $conn = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
    if ($conn) {
        $serverPid = ($conn.OwningProcess | Select-Object -First 1)
        Write-Host "[VORA] backend running (PID $serverPid) - $global:VoraUrl" -ForegroundColor Green
    } else {
        Write-Host '[VORA] backend stopped' -ForegroundColor DarkGray
    }
    $index = Join-Path $global:VoraHome 'frontend\dist\index.html'
    if (Test-Path $index) {
        Write-Host '[VORA] web UI built (frontend\dist)' -ForegroundColor DarkGray
    } else {
        Write-Host '[VORA] web UI not built - run: cd frontend; npm install; npm run build' -ForegroundColor Yellow
    }
}

function global:vora-start {
    param([switch]$Quiet)
    $conn = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
    if ($conn) {
        if (-not $Quiet) { Write-Host '[VORA] backend already running.' -ForegroundColor DarkGray }
        return
    }
    $dataDir = Join-Path $global:VoraHome 'backend\data'
    New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
    $outLog = Join-Path $dataDir 'server.out.log'
    $errLog = Join-Path $dataDir 'server.err.log'
    if (-not $Quiet) { Write-Host '[VORA] starting backend...' -ForegroundColor Cyan }
    Start-Process -FilePath 'py' `
        -ArgumentList '-m', 'uvicorn', 'backend.app.main:app', '--host', '127.0.0.1', '--port', '8000' `
        -WorkingDirectory $global:VoraHome -WindowStyle Hidden `
        -RedirectStandardOutput $outLog -RedirectStandardError $errLog
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 250
        try {
            Invoke-RestMethod "$global:VoraUrl/api/health" -TimeoutSec 2 | Out-Null
            if (-not $Quiet) { Write-Host '[VORA] backend ready.' -ForegroundColor Green }
            return
        } catch { }
    }
    Write-Host '[VORA] backend did not become ready; see backend\data\server.err.log' -ForegroundColor Red
}

function global:vora-stop {
    $conn = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
    if ($conn) {
        $serverPids = $conn.OwningProcess | Select-Object -Unique
        foreach ($serverPid in $serverPids) {
            Stop-Process -Id $serverPid -Force -ErrorAction SilentlyContinue
        }
        Write-Host ('[VORA] stopped backend PID ' + ($serverPids -join ', ')) -ForegroundColor Yellow
    } else {
        Write-Host '[VORA] backend is not running.' -ForegroundColor DarkGray
    }
    # Stop the Ollama instance VORA started, if any (validated by process name).
    $ollamaPidFile = Join-Path $global:VoraHome 'backend\data\ollama.pid'
    if (Test-Path $ollamaPidFile) {
        $ollamaPid = (Get-Content $ollamaPidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
        if ($ollamaPid) {
            $ollamaProc = Get-Process -Id $ollamaPid -ErrorAction SilentlyContinue
            if ($ollamaProc -and $ollamaProc.ProcessName -like 'ollama*') {
                Stop-Process -Id $ollamaPid -Force -ErrorAction SilentlyContinue
                Write-Host ("[VORA] stopped Ollama PID $ollamaPid") -ForegroundColor Yellow
            }
        }
        Remove-Item $ollamaPidFile -Force -ErrorAction SilentlyContinue
    }
}

function global:vora-open {
    vora-start
    Start-Process $global:VoraUrl
}

function global:vora-desktop {
    vora-start
    $desktopArgs = @('-m', 'desktop')
    if ($env:VORA_DESKTOP_ARGS) { $desktopArgs += $env:VORA_DESKTOP_ARGS -split ' ' }
    $pythonw = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
    if ($pythonw) {
        Start-Process -FilePath $pythonw -ArgumentList $desktopArgs -WorkingDirectory $global:VoraHome
    } else {
        Start-Process -FilePath 'py' -ArgumentList $desktopArgs -WorkingDirectory $global:VoraHome
    }
}

function global:vora-cli {
    Push-Location $global:VoraHome
    try { py -m backend.cli } finally { Pop-Location }
}

# Optional auto-start: enabled while .vora-autostart exists in the project.
$voraAutoStart = -not ($env:VORA_AUTOSTART -eq '0')
if ($voraAutoStart -and (Test-Path (Join-Path $global:VoraHome '.vora-autostart'))) {
    vora-start -Quiet
}

if (-not $global:VoraActivated) {
    $global:VoraActivated = $true
    Write-Host ''
    Write-Host '  VORA project activated' -ForegroundColor Cyan
    Write-Host '  vora-start  vora-stop  vora-status  vora-open  vora-desktop  vora-cli' -ForegroundColor DarkGray
}
