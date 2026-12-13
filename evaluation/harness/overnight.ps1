# The night run of Chapter 4 (spec: deterministic evaluation, "Overnight script"). Asks the questions with the local
# model (Qwen3 8B, no thinking) once, then twice more unless skipped, and with each cloud model (Claude Haiku 5.5,
# Sonnet 5.5, Opus 5.5 as the API serves them) three times; ask empties answer memory before every repetition. Each
# ask run is followed by the passages read, the rebuild of the sentences given and the quotes suite; the summary of all
# quotes runs ends the night, then the wiki's own tests, after every timed answer. The faithfulness judge runs only
# with -Faithfulness; the raters' sheets are not made (both stay commands of the harness). A step that fails is logged
# and the next steps that do not need it still run. Everything goes to evaluation\runs\overnight_<time>.log; the last
# lines are the summary of the steps.
#
#   Smoke test first (3 questions, one repetition, every model, the whole chain, no tests):
#     powershell -ExecutionPolicy Bypass -File evaluation\harness\overnight.ps1 -Load evaluation\runs\<load folder> -Smoke
#   The night:
#     powershell -ExecutionPolicy Bypass -File evaluation\harness\overnight.ps1 -Load evaluation\runs\<load folder>
#   -SkipLocalRepetitions when the local model's first run was too slow for two more; -CloudModels a,b to choose the
#   cloud models; -DryRun prints the commands instead of running them.
#
# Before it: the installation is up and loaded (load), secrets\anthropic.key exists.
param(
    [Parameter(Mandatory = $true)][string]$Load,
    [switch]$Smoke,
    [string[]]$CloudModels = @('anthropic/claude-haiku-5-5', 'anthropic/claude-sonnet-5-5', 'anthropic/claude-opus-5-5'),
    [switch]$SkipLocalRepetitions,
    [switch]$Faithfulness,
    [switch]$SkipTests,
    [switch]$DryRun
)

$ErrorActionPreference = 'Continue'
$env:NO_COLOR = '1'
Set-Location -LiteralPath (Resolve-Path (Join-Path $PSScriptRoot '..\..'))
$Runs = 'evaluation\runs'
$Questions = 'evaluation\questions\questions.toml'
$Log = Join-Path $Runs ("overnight_{0:yyyy-MM-dd_HHmm}{1}.log" -f (Get-Date), $(if ($Smoke) { '_smoke' } else { '' }))
$Summary = New-Object System.Collections.Generic.List[string]
$Compose = @('compose', '--env-file', 'production.env', '-f', 'compose.production.yaml')
$Harness = @('uv', 'run', 'python', '-m', 'evaluation.harness')

# The ask runs of the night: a run's name, its model and its repetitions. A run name can be used once per commit and
# day (ask makes <run>_<commit>_<date>), so each smoke test has its own.
if ($Smoke) {
    $Ids = @('--ids', 'Q01,Q13,U01')      # an English and a Lithuanian answerable question, one not covered
    $stamp = Get-Date -Format 'HHmm'
    $AskPrefix, $QuotesPrefix = "smoke$stamp", "smokeq$stamp"
    $SkipLocalRepetitions, $CloudRepetitions = $true, 1
} else {
    $Ids = @()
    $AskPrefix, $QuotesPrefix = 'D3', 'Q3'
    $CloudRepetitions = 3
}
$Matrix = @([pscustomobject]@{ Label = 'local'; Model = 'default'; Repetitions = 1 })
if (-not $SkipLocalRepetitions) {
    $Matrix += [pscustomobject]@{ Label = 'local23'; Model = 'default'; Repetitions = 2 }
}
foreach ($model in ($CloudModels -split ',' | Where-Object { $_ })) {    # -File passes "a,b" as one string
    $label = ($model -split '/')[-1] -replace '^claude-', '' -replace '-[\d-]+$', ''
    $Matrix += [pscustomobject]@{ Label = $label; Model = $model; Repetitions = $CloudRepetitions }
}

if (-not $env:ANTHROPIC_API_KEY -and (Test-Path -LiteralPath 'secrets\anthropic.key')) {
    $env:ANTHROPIC_API_KEY = (Get-Content -LiteralPath 'secrets\anthropic.key' -Raw).Trim()
}

function Write-Log([string]$Text) {
    Write-Host $Text
    if (-not $DryRun) { Add-Content -LiteralPath $Log -Value $Text -Encoding UTF8 }
}

# A command of the night; with -DryRun only printed, as "> <command>".
function Invoke-Tool {
    if ($DryRun) {
        Write-Output ('> ' + ($args -join ' '))
        $global:LASTEXITCODE = 0
    } else {
        $exe, $rest = $args
        & $exe @rest
    }
}

# One step: its output logged line by line, its exit code kept; never throws.
function Invoke-Step([string]$Title, [scriptblock]$Block) {
    $started = Get-Date
    Write-Log ("`n=== {0}  ({1:HH:mm:ss})" -f $Title, $started)
    $global:LASTEXITCODE = 0
    try {
        & $Block 2>&1 | ForEach-Object { Write-Log "$_" }
        $code = $global:LASTEXITCODE
    } catch {
        Write-Log ($_ | Out-String)
        $code = -1
    }
    $result = if ($code -eq 0) { 'OK    ' } else { "FAILED($code)" }
    $line = "{0} {1}  ({2:N0} min)" -f $result, $Title, ((Get-Date) - $started).TotalMinutes
    Write-Log "=== $line"
    $Summary.Add($line)
    return ($code -eq 0)
}

# The newest run folder of a run's name, e.g. D3local_<commit>_<date>; with -DryRun, "<D3local>".
function Get-RunFolder([string]$Run) {
    if ($DryRun) { return "<$Run>" }
    Get-ChildItem -LiteralPath $Runs -Directory | Where-Object { $_.Name -like "$($Run)_*" } |
        Sort-Object CreationTime -Descending | Select-Object -First 1 -ExpandProperty FullName
}

Write-Log ("Night run, commit {0}, started {1:yyyy-MM-dd HH:mm:ss}, smoke={2}, dry run={3}" -f `
    (git rev-parse --short HEAD), (Get-Date), [bool]$Smoke, [bool]$DryRun)
Write-Log (git status --porcelain -- . ':!evaluation/runs' | Out-String)

# 1. Each run: ask (memory emptied before every repetition), the passages read while the installation is as it was,
#    the sentences given rebuilt, the quotes suite. ollama ps right after the local model's first run.
$rated = New-Object System.Collections.Generic.List[string]
foreach ($run in $Matrix) {
    $name = "$AskPrefix$($run.Label)"
    $asked = Invoke-Step "ask $name ($($run.Model), x$($run.Repetitions))" {
        Invoke-Tool @Harness ask --run $name --load $Load --questions $Questions --model $run.Model `
            --repetitions $run.Repetitions @Ids
    }
    if ($run.Label -eq 'local') {
        Invoke-Step 'ollama ps after the local run' {
            if ($DryRun) { Invoke-Tool docker @Compose exec -T ollama ollama ps; return }
            docker @Compose exec -T ollama ollama ps | Tee-Object -FilePath (Join-Path (Get-RunFolder $name) 'ollama_ps.txt')
        } | Out-Null
    }
    if (-not $asked) { continue }
    Invoke-Step "passages $name" { Invoke-Tool @Harness passages --folder (Get-RunFolder $name) } | Out-Null
    Invoke-Step "sentences-given $name" { Invoke-Tool @Harness sentences-given --folder (Get-RunFolder $name) } | Out-Null
    $quotes = "$QuotesPrefix$($run.Label)"
    # Run even when the passages were not read: an answer with a matching rebuild needs none, and the suite refuses
    # the run itself if one without needs them. It fails when a criterion is not met; its folder is written all the same.
    Invoke-Step "quotes $quotes" {
        Invoke-Tool @Harness quotes --run $quotes --asked (Get-RunFolder $name)
    } | Out-Null
    if (Get-RunFolder $quotes) { $rated.Add((Get-RunFolder $quotes)) }
    if ($Faithfulness) {
        Invoke-Step "faithfulness $name (Ragas 0.4.4, Claude Opus 5.5)" {
            Invoke-Tool uv run --with ragas==0.4.4 --with anthropic python -m evaluation.harness faithfulness `
                --folder (Get-RunFolder $name)
        } | Out-Null
    }
}

# 2. The summary of every quotes run of the night.
if ($rated.Count -gt 0) {
    $out = Join-Path $Runs ("summary_{0}_{1:yyyy-MM-dd_HHmm}.md" -f $AskPrefix, (Get-Date))
    Invoke-Step 'summary' { Invoke-Tool @Harness summary @rated --out $out } | Out-Null
}

# 3. The wiki's own tests, last, so that they never run beside a timed answer. Only the development database is
#    started (its Ollama and mail catcher would take the GPU memory and port 8025 of the installation).
if (-not $Smoke -and -not $SkipTests) {
    $tests = Join-Path $Runs ("D1_{0}_{1:yyyy-MM-dd}" -f (git rev-parse --short HEAD).Trim(), (Get-Date))
    if (-not $DryRun) { New-Item -ItemType Directory -Force -Path $tests | Out-Null }
    Invoke-Step 'development database for the tests' {
        Invoke-Tool docker compose -f compose.development.yaml up -d --wait postgres
    } | Out-Null
    Invoke-Step 'backend tests (pytest)' {
        Invoke-Tool uv run pytest -q -p no:cacheprovider --junitxml (Join-Path $tests 'pytest.xml')
    } | Out-Null
    $vitestXml = '--outputFile.junit=' + (Join-Path $tests 'vitest.xml')
    if (-not $DryRun) { $vitestXml = '--outputFile.junit=' + (Join-Path (Resolve-Path -LiteralPath $tests).Path 'vitest.xml') }
    Invoke-Step 'web client tests (Vitest)' {
        Invoke-Tool npm test --prefix frontend '--' --reporter=default --reporter=junit $vitestXml
    } | Out-Null
}

Write-Log ("`n===== SUMMARY ({0:yyyy-MM-dd HH:mm:ss}) =====" -f (Get-Date))
$Summary | ForEach-Object { Write-Log $_ }
