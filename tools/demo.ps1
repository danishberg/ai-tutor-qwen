<#
.SYNOPSIS
  Live demo without Docker: does natively on Windows what docker/entrypoint.sh does in the image.

.DESCRIPTION
  1. Reads docker\runtime.env (FEWSHOT_K, LLAMA_EXTRA_ARGS, MAX_NEW_TOKENS).
  2. Checks the model file (default models\model.gguf).
  3. Starts llama-server.exe with the same arguments as the entrypoint:
       -m MODEL --host 127.0.0.1 --port LLAMA_PORT -t 4 -tb 4 -c 2048 -np 1 --no-webui
       --cache-ram 0 --log-disable  + LLAMA_EXTRA_ARGS
     If it does not become healthy within 25 s with the extra args, it is restarted without them.
     While the demo runs, llama-server is restarted if it exits (as the entrypoint's supervisor does).
  4. Sets the service env vars (TUTOR_BACKEND, LLAMA_URL, TUTOR_FINETUNED, FEWSHOT_K, MAX_NEW_TOKENS,
     LLAMA_THREADS, MODEL_PATH) and starts "python -m uvicorn app.server:app" on PORT.
  5. Waits for GET /health = 200 (model loaded and warmed), prints the URLs.
  6. Ctrl+C stops both processes.

  The script is ASCII-only on purpose: Windows PowerShell 5.1 reads BOM-less scripts as ANSI.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\demo.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\demo.ps1 -Backend rule -Port 8010
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\demo.ps1 -Model C:\models\base.gguf -BaseModel
#>
[CmdletBinding()]
param(
    [ValidateSet('llamacpp', 'rule')]
    [string]$Backend = 'llamacpp',
    [string]$Model = '',
    [switch]$BaseModel,                      # model is the organizers' base model (TUTOR_FINETUNED=0)
    [int]$Port = 8000,                       # service port (the site's "live" mode expects 8000)
    [int]$LlamaPort = 8081,
    [int]$Threads = 4,
    [string]$ListenHost = '127.0.0.1',       # entrypoint uses 0.0.0.0; 127.0.0.1 avoids a firewall prompt
    [string]$LlamaBin = '',
    [string]$Python = 'python',
    [int]$ReadyTimeout = 180                 # seconds to wait for GET /health = 200
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

$Root = Split-Path -Parent $PSScriptRoot
if (-not $LlamaBin) { $LlamaBin = Join-Path $Root 'work\llama-win\llama-server.exe' }
if (-not $Model) { $Model = Join-Path $Root 'models\model.gguf' }
$LogDir = Join-Path $env:TEMP 'ai-tutor-demo'
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

function Write-Step([string]$text) { Write-Host "[demo] $text" -ForegroundColor Cyan }
function Write-Bad([string]$text) { Write-Host "[demo] $text" -ForegroundColor Red }

function Read-RuntimeEnv([string]$path) {
    $vars = @{}
    if (-not (Test-Path $path)) { return $vars }
    foreach ($line in (Get-Content -Path $path -Encoding UTF8)) {
        $t = $line.Trim()
        if (-not $t -or $t.StartsWith('#')) { continue }
        $eq = $t.IndexOf('=')
        if ($eq -lt 1) { continue }
        $key = $t.Substring(0, $eq).Trim()
        $val = $t.Substring($eq + 1).Trim()
        if ($val.Length -ge 2 -and (($val.StartsWith('"') -and $val.EndsWith('"')) -or ($val.StartsWith("'") -and $val.EndsWith("'")))) {
            $val = $val.Substring(1, $val.Length - 2)
        }
        $vars[$key] = $val
    }
    return $vars
}

function Test-PortBusy([int]$p) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $async = $client.BeginConnect('127.0.0.1', $p, $null, $null)
        if ($async.AsyncWaitHandle.WaitOne(300)) { $client.EndConnect($async); return $true }
        return $false
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Test-Health([string]$url) {
    try {
        $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 3
        return ($r.StatusCode -eq 200)
    } catch {
        return $false
    }
}

function Format-Arg([string]$a) {
    # Start-Process joins the list with spaces and does not quote: quote args with spaces ourselves
    if ($a -match '[\s"]') { return '"' + ($a -replace '"', '\"') + '"' }
    return $a
}

function Stop-Tree($proc) {
    if ($null -eq $proc) { return }
    try {
        if (-not $proc.HasExited) {
            & taskkill.exe /PID $proc.Id /T /F | Out-Null
            $proc.WaitForExit(5000) | Out-Null
        }
    } catch { }
}

$script:llamaLogN = 0
function Start-Llama([string]$extra) {
    # same list as BASE_ARGS in docker/entrypoint.sh, then LLAMA_EXTRA_ARGS split on whitespace
    $llamaArgs = @('-m', $Model, '--host', '127.0.0.1', '--port', "$LlamaPort",
                   '-t', "$Threads", '-tb', "$Threads",
                   '-c', '2048', '-np', '1', '--no-webui', '--cache-ram', '0', '--log-disable')
    if ($extra) { $llamaArgs += @($extra -split '\s+' | Where-Object { $_ }) }
    $script:llamaLogN += 1
    $out = Join-Path $LogDir "llama-$($script:llamaLogN).out.log"
    $err = Join-Path $LogDir "llama-$($script:llamaLogN).err.log"
    Write-Step ("llama-server " + ($llamaArgs -join ' '))
    $line = ($llamaArgs | ForEach-Object { Format-Arg $_ }) -join ' '
    $proc = Start-Process -FilePath $LlamaBin -ArgumentList $line -WorkingDirectory $Root -NoNewWindow -PassThru `
        -RedirectStandardOutput $out -RedirectStandardError $err
    $null = $proc.Handle   # cache the handle so ExitCode is available after exit (PS 5.1)
    return $proc
}

function Wait-Llama($proc, [int]$seconds) {
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) {
        if (Test-Health "http://127.0.0.1:$LlamaPort/health") { return $true }
        if ($proc.HasExited) { return $false }
        Start-Sleep -Milliseconds 250
    }
    return $false
}

# ---------------------------------------------------------------- settings
$runtime = Read-RuntimeEnv (Join-Path $Root 'docker\runtime.env')
$fewshot = 'auto'
if ($runtime.ContainsKey('FEWSHOT_K') -and $runtime['FEWSHOT_K']) { $fewshot = $runtime['FEWSHOT_K'] }
$maxNew = '320'
if ($runtime.ContainsKey('MAX_NEW_TOKENS') -and $runtime['MAX_NEW_TOKENS']) { $maxNew = $runtime['MAX_NEW_TOKENS'] }
$extraArgs = ''
if ($runtime.ContainsKey('LLAMA_EXTRA_ARGS')) { $extraArgs = $runtime['LLAMA_EXTRA_ARGS'].Trim() }
$finetuned = '1'
if ($BaseModel) { $finetuned = '0' }

Write-Step "repo: $Root"
Write-Step "backend=$Backend FEWSHOT_K=$fewshot MAX_NEW_TOKENS=$maxNew LLAMA_EXTRA_ARGS='$extraArgs' TUTOR_FINETUNED=$finetuned"

# ---------------------------------------------------------------- pre-flight
& $Python -c "import fastapi, uvicorn, pydantic, requests"
if ($LASTEXITCODE -ne 0) {
    Write-Bad "Python '$Python' cannot import fastapi/uvicorn/pydantic/requests. Run: $Python -m pip install -r requirements.txt"
    exit 1
}
if (Test-PortBusy $Port) {
    Write-Bad "Port $Port is already in use (an old demo still running?). Stop it or pass -Port."
    exit 1
}
if ($Backend -eq 'llamacpp') {
    if (-not (Test-Path $LlamaBin)) {
        Write-Bad "llama-server not found: $LlamaBin (pass -LlamaBin)"
        exit 1
    }
    if (-not (Test-Path $Model)) {
        Write-Bad "Model not found: $Model"
        Write-Bad "Put the fine-tuned GGUF at models\model.gguf, or pass -Model <path.gguf> (add -BaseModel for the base model),"
        Write-Bad "or run without a model: tools\demo.ps1 -Backend rule"
        exit 1
    }
    $Model = (Resolve-Path $Model).Path
    if (Test-PortBusy $LlamaPort) {
        Write-Bad "Port $LlamaPort (llama-server) is already in use. Stop that process or pass -LlamaPort."
        exit 1
    }
}

# ---------------------------------------------------------------- env for the service (restored on exit)
$envNames = @('TUTOR_BACKEND', 'LLAMA_URL', 'TUTOR_FINETUNED', 'FEWSHOT_K', 'MAX_NEW_TOKENS', 'LLAMA_EXTRA_ARGS',
              'LLAMA_THREADS', 'MODEL_PATH', 'PYTHONUNBUFFERED', 'PYTHONDONTWRITEBYTECODE', 'PYTHONIOENCODING')
$savedEnv = @{}
foreach ($n in $envNames) { $savedEnv[$n] = [Environment]::GetEnvironmentVariable($n, 'Process') }

$llama = $null
$service = $null
$exitCode = 0
try {
    $env:TUTOR_BACKEND = $Backend
    $env:LLAMA_URL = "http://127.0.0.1:$LlamaPort"
    $env:TUTOR_FINETUNED = $finetuned
    $env:FEWSHOT_K = $fewshot
    $env:MAX_NEW_TOKENS = $maxNew
    $env:LLAMA_EXTRA_ARGS = $extraArgs
    $env:LLAMA_THREADS = "$Threads"
    $env:MODEL_PATH = $Model
    $env:PYTHONUNBUFFERED = '1'
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $env:PYTHONIOENCODING = 'utf-8'

    $activeExtra = $extraArgs
    if ($Backend -eq 'llamacpp') {
        $llama = Start-Llama $activeExtra
        if ($activeExtra -and -not (Wait-Llama $llama 25)) {
            Write-Bad "llama-server did not start with '$activeExtra' - restarting without extra args"
            Stop-Tree $llama
            $activeExtra = ''
            $llama = Start-Llama ''
        }
    }

    $svcOut = Join-Path $LogDir 'service.out.log'
    $svcErr = Join-Path $LogDir 'service.err.log'
    $svcArgs = "-m uvicorn app.server:app --host $ListenHost --port $Port --log-level warning"
    Write-Step "$Python $svcArgs"
    $service = Start-Process -FilePath $Python -ArgumentList $svcArgs -WorkingDirectory $Root -NoNewWindow -PassThru `
        -RedirectStandardOutput $svcOut -RedirectStandardError $svcErr
    $null = $service.Handle

    $health = "http://127.0.0.1:$Port/health"
    Write-Step "waiting for $health = 200 (model load + warm-up, up to $ReadyTimeout s)..."
    $t0 = Get-Date
    $ready = $false
    while (((Get-Date) - $t0).TotalSeconds -lt $ReadyTimeout) {
        if ($service.HasExited) { break }
        if ($llama -and $llama.HasExited) {
            Write-Bad "llama-server exited (code $($llama.ExitCode)) - restarting; logs: $LogDir"
            $llama = Start-Llama $activeExtra
        }
        if (Test-Health $health) { $ready = $true; break }
        Start-Sleep -Milliseconds 500
    }

    if (-not $ready) {
        Write-Bad "Service did not become ready. Last lines of the logs ($LogDir):"
        foreach ($f in (Get-ChildItem $LogDir -Filter *.log | Sort-Object LastWriteTime -Descending | Select-Object -First 3)) {
            Write-Host "--- $($f.Name)"
            Get-Content $f.FullName -Tail 15 -Encoding UTF8 | ForEach-Object { Write-Host "    $_" }
        }
        $exitCode = 1
    } else {
        $secs = [math]::Round(((Get-Date) - $t0).TotalSeconds, 1)
        Write-Host ''
        Write-Host "READY in $secs s  (backend: $Backend)" -ForegroundColor Green
        Write-Host "  Demo page:    http://localhost:$Port/"
        Write-Host "  Health:       http://localhost:$Port/health"
        Write-Host "  Stats:        http://localhost:$Port/stats"
        Write-Host "  Public site:  https://ai-tutor-qwen.vercel.app  (mode 'live service' expects port 8000)"
        Write-Host "  Self-check:   powershell -ExecutionPolicy Bypass -File tools\demo_check.ps1 -Port $Port"
        Write-Host "  Logs:         $LogDir"
        Write-Host 'Press Ctrl+C to stop.' -ForegroundColor Yellow

        while ($true) {
            if ($service.HasExited) {
                Write-Bad "Service exited (code $($service.ExitCode)). See $svcErr"
                $exitCode = 1
                break
            }
            if ($llama -and $llama.HasExited) {
                # same as the entrypoint's supervisor; meanwhile the service answers with the fallback
                Write-Bad "llama-server exited (code $($llama.ExitCode)) - restarting"
                Start-Sleep -Seconds 1
                $llama = Start-Llama $activeExtra
            }
            Start-Sleep -Seconds 1
        }
    }
}
finally {
    Write-Step 'stopping...'
    Stop-Tree $service
    Stop-Tree $llama
    foreach ($n in $envNames) { [Environment]::SetEnvironmentVariable($n, $savedEnv[$n], 'Process') }
    Write-Step 'stopped.'
}
exit $exitCode
