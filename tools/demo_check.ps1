<#
.SYNOPSIS
  Pre-pitch self-check of the running tutor service (tools\demo.ps1 or the Docker image).

.DESCRIPTION
  Sends 4 fixed rows from data\check.csv (ru wrong, ru correct, kk wrong, kk correct) to POST /tutor
  and checks each reply the way bench/run_bench.py does:
    json   - a JSON object with exactly diagnosis (text), hint_steps (list of text), check_question (text)
    hints  - 2..4 hint steps
    lang   - Kazakh letters present exactly when the row is kk (bench looks_kazakh)
    leak   - app.leak.leaks_answer on the whole reply, only when the student answer is wrong
             (bench: student_right = app.leak.is_same_answer)
  Exit code 1 on any FAIL or if the service is not ready.

  ASCII-only on purpose (Windows PowerShell 5.1 reads BOM-less scripts as ANSI).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\demo_check.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\demo_check.ps1 -Port 8010
#>
[CmdletBinding()]
param(
    [int]$Port = 8000,
    [string]$BaseUrl = '',
    # 8: ru, wrong (Celsius instead of Kelvin in Carnot); 91: ru, correct;
    # 81: kk, wrong (Celsius instead of Kelvin in pV=nRT); 34: kk, correct
    [string[]]$Ids = @('8', '91', '81', '34'),
    [string]$Python = 'python',
    [int]$TimeoutSec = 60
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

$Root = Split-Path -Parent $PSScriptRoot
if (-not $BaseUrl) { $BaseUrl = "http://127.0.0.1:$Port" }
$BaseUrl = $BaseUrl.TrimEnd('/')
$Utf8 = New-Object System.Text.UTF8Encoding($false)

function Read-Body($resp) {
    # PS 5.1 decodes a response without charset as ISO-8859-1: decode the raw bytes as UTF-8
    $ms = $resp.RawContentStream
    $ms.Position = 0
    return $Utf8.GetString($ms.ToArray())
}

# ---------------------------------------------------------------- service ready?
try {
    $h = Invoke-WebRequest -Uri "$BaseUrl/health" -UseBasicParsing -TimeoutSec 5
    if ($h.StatusCode -ne 200) { throw "status $($h.StatusCode)" }
} catch {
    Write-Host "FAIL: $BaseUrl/health is not 200 ($($_.Exception.Message)). Start tools\demo.ps1 first." -ForegroundColor Red
    exit 1
}

# ---------------------------------------------------------------- rows
$csvPath = Join-Path $Root 'data\check.csv'
$all = Import-Csv -Path $csvPath -Encoding UTF8
$rows = @()
foreach ($id in $Ids) {
    $r = $all | Where-Object { $_.id -eq $id } | Select-Object -First 1
    if ($null -eq $r) { Write-Host "FAIL: id $id not found in $csvPath" -ForegroundColor Red; exit 1 }
    $rows += $r
}

# ---------------------------------------------------------------- requests
$cases = @()
foreach ($r in $rows) {
    $payload = [ordered]@{
        id = $r.id; subject = $r.subject; language = $r.language; task = $r.task
        correct_answer = $r.correct_answer; student_answer = $r.student_answer
    }
    $bytes = $Utf8.GetBytes(($payload | ConvertTo-Json -Compress))
    $raw = ''
    $source = ''
    $err = ''
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    try {
        $resp = Invoke-WebRequest -Uri "$BaseUrl/tutor" -Method Post -UseBasicParsing -TimeoutSec $TimeoutSec `
            -ContentType 'application/json; charset=utf-8' -Body $bytes
        $raw = Read-Body $resp
        $source = $resp.Headers['X-Tutor-Source']
    } catch {
        $err = $_.Exception.Message
    }
    $sw.Stop()
    $cases += [ordered]@{
        row = $payload; raw = $raw; source = "$source"; error = $err
        latency = [math]::Round($sw.Elapsed.TotalSeconds, 2)
    }
}

# ---------------------------------------------------------------- checks (same functions as bench/run_bench.py)
$inFile = Join-Path $env:TEMP ("demo_check_" + [guid]::NewGuid().ToString('N') + '.json')
[System.IO.File]::WriteAllText($inFile, (ConvertTo-Json -InputObject $cases -Depth 6), $Utf8)

# only single quotes inside: Windows PowerShell 5.1 does not escape double quotes for native commands
$py = @'
import sys, json
sys.path.insert(0, sys.argv[1])
from app.leak import is_same_answer, leaks_answer
from bench.run_bench import looks_kazakh
out = []
for c in json.load(open(sys.argv[2], encoding='utf-8-sig')):
    row = c['row']
    res = {'json': False, 'hints': False, 'lang': False, 'no_leak': False, 'n_hints': 0, 'answer': None}
    try:
        data = json.loads(c['raw'])
    except Exception:
        data = None
    keys = ('diagnosis', 'hint_steps', 'check_question')
    if isinstance(data, dict) and set(data) == set(keys) \
            and isinstance(data['diagnosis'], str) and data['diagnosis'].strip() \
            and isinstance(data['check_question'], str) and data['check_question'].strip() \
            and isinstance(data['hint_steps'], list) \
            and all(isinstance(h, str) and h.strip() for h in data['hint_steps']):
        res['json'] = True
        res['answer'] = data
        hints = data['hint_steps']
        res['n_hints'] = len(hints)
        res['hints'] = 2 <= len(hints) <= 4
        text = ' '.join([data['diagnosis'], *hints, data['check_question']])
        res['lang'] = looks_kazakh(text) == (row['language'] == 'kk')
        right = is_same_answer(row['student_answer'], row['correct_answer'])
        res['student_right'] = right
        res['no_leak'] = right or not leaks_answer(text, row['correct_answer'], row['task'])
    out.append(res)
print(json.dumps(out, ensure_ascii=True))
'@

try {
    $pyOut = & $Python -X utf8 -c $py $Root $inFile
    if ($LASTEXITCODE -ne 0) { throw "python exited with $LASTEXITCODE" }
    $results = ($pyOut -join "`n") | ConvertFrom-Json
} finally {
    Remove-Item -Path $inFile -Force -ErrorAction SilentlyContinue
}

# ---------------------------------------------------------------- report
function Format-Check([string]$name, [bool]$ok) {
    if ($ok) { return "$name PASS" }
    return "$name FAIL"
}

$fails = 0
for ($i = 0; $i -lt $cases.Count; $i++) {
    $c = $cases[$i]
    $res = $results[$i]
    $row = $c.row
    $kind = 'wrong'
    if ($res.student_right) { $kind = 'correct' }
    Write-Host ''
    Write-Host ("=== id {0} | {1} | {2} | student {3} (correct {4}) -> {5} | {6} s | source: {7}" -f `
        $row.id, $row.language, $row.subject, $row.student_answer, $row.correct_answer, $kind, $c.latency, $c.source) -ForegroundColor Cyan
    Write-Host ("task: " + $row.task)
    if ($c.error) { Write-Host ("request error: " + $c.error) -ForegroundColor Red }
    if ($res.answer) {
        Write-Host ("diagnosis: " + $res.answer.diagnosis)
        $k = 1
        foreach ($s in $res.answer.hint_steps) { Write-Host ("  step {0}: {1}" -f $k, $s); $k++ }
        Write-Host ("check: " + $res.answer.check_question)
    } elseif ($c.raw) {
        Write-Host ("raw reply: " + $c.raw)
    }
    $checks = @(
        (Format-Check 'json' $res.json),
        (Format-Check ("hints(" + $res.n_hints + ")") $res.hints),
        (Format-Check 'lang' $res.lang),
        (Format-Check 'no-leak' $res.no_leak)
    )
    $caseOk = $res.json -and $res.hints -and $res.lang -and $res.no_leak
    if (-not $caseOk) { $fails++ }
    $color = 'Green'
    if (-not $caseOk) { $color = 'Red' }
    Write-Host ($checks -join ' | ') -ForegroundColor $color
}

$lat = $cases | ForEach-Object { $_.latency }
$avg = [math]::Round((($lat | Measure-Object -Average).Average), 2)
$max = ($lat | Measure-Object -Maximum).Maximum
Write-Host ''
if ($fails -eq 0) {
    Write-Host ("ALL PASS ({0}/{0})  latency avg {1} s, max {2} s  [{3}]" -f $cases.Count, $avg, $max, $BaseUrl) -ForegroundColor Green
    exit 0
}
Write-Host ("FAILED: {0} of {1} cases  latency avg {2} s, max {3} s  [{4}]" -f $fails, $cases.Count, $avg, $max, $BaseUrl) -ForegroundColor Red
exit 1
