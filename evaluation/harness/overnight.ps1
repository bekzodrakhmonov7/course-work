# The night run of the pre-defence (plan: thesis folder, 4. System testing and evaluation/02_predefence_light_plan.md).
# Asks the 50 questions with the local and the cloud model, reads the passages given to the model, computes the
# measures, judges faithfulness (Ragas, Claude Opus 5.5) and, if the command exists, correctness; makes the raters'
# sheets; runs the wiki's own tests last, after every timed answer. A step that fails is logged and the next steps that
# do not need it still run. Everything goes to evaluation\runs\overnight_<time>.log; the last lines are the summary.
#
#   Smoke test first (3 questions, one repetition, both models, every step but the sheets and the tests):
#     powershell -ExecutionPolicy Bypass -File evaluation\harness\overnight.ps1 -Load evaluation\runs\<load folder> -Smoke
#   The night:
#     powershell -ExecutionPolicy Bypass -File evaluation\harness\overnight.ps1 -Load evaluation\runs\<load folder>
#
# Before it: the installation is up and loaded (load), WIKI_EVAL_ADMIN_PASSWORD needs not be set (ask reads the
# accounts' passwords from the load folder), secrets\anthropic.key exists. Written by the author on 25 November 2026,
# not run on Windows: the smoke test is its first run.
param(
    [Parameter(Mandatory = $true)][string]$Load,
    [switch]$Smoke,
    [int]$Repetitions = 3,
    [string]$CloudModel = 'anthropic/claude-sonnet-5-5',
    [switch]$SkipCloud,
    [switch]$SkipTests
)

$ErrorActionPreference = 'Continue'
$env:NO_COLOR = '1'
Set-Location -LiteralPath (Resolve-Path (Join-Path $PSScriptRoot '..\..'))
$Runs = 'evaluation\runs'
$Questions = 'evaluation\questions\questions.toml'
$Log = Join-Path $Runs ("overnight_{0:yyyy-MM-dd_HHmm}{1}.log" -f (Get-Date), $(if ($Smoke) { '_smoke' } else { '' }))
$Summary = New-Object System.Collections.Generic.List[string]
$Compose = @('compose', '--env-file', 'production.env', '-f', 'compose.production.yaml')

if ($Smoke) {
    $Repetitions = 1
    $Ids = @('--ids', 'Q01,Q13,U01')      # an English and a Lithuanian answerable question, one not covered
    # A run name can be used once per commit and day (ask makes <run>_<commit>_<date>), so each smoke test has its own.
    $stamp = Get-Date -Format 'HHmm'
    $LocalRun, $CloudRun = "smoke$($stamp)local", "smoke$($stamp)cloud"
} else {
    $Ids = @()
    $LocalRun, $CloudRun = 'D3local', 'D3cloud'
}
if (-not $env:ANTHROPIC_API_KEY -and (Test-Path -LiteralPath 'secrets\anthropic.key')) {
    $env:ANTHROPIC_API_KEY = (Get-Content -LiteralPath 'secrets\anthropic.key' -Raw).Trim()
}

function Write-Log([string]$Text) {
    Write-Host $Text
    Add-Content -LiteralPath $Log -Value $Text -Encoding UTF8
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

# The newest run folder of a run's name, e.g. D3local_<commit>_<date>.
function Get-RunFolder([string]$Run) {
    Get-ChildItem -LiteralPath $Runs -Directory | Where-Object { $_.Name -like "$($Run)_*" } |
        Sort-Object CreationTime -Descending | Select-Object -First 1 -ExpandProperty FullName
}

function Test-Command([string]$Name, [string]$Option = '') {
    $help = & uv run python -m evaluation.harness $Name --help 2>&1 | Out-String
    return ($LASTEXITCODE -eq 0) -and (-not $Option -or $help.Contains($Option))
}

Write-Log ("Night run, commit {0}, started {1:yyyy-MM-dd HH:mm:ss}, smoke={2}, repetitions={3}" -f `
    (git rev-parse --short HEAD), (Get-Date), [bool]$Smoke, $Repetitions)
Write-Log (git status --porcelain -- . ':!evaluation/runs' | Out-String)

# 1. The answers. Local first, then cloud; ollama ps right after the local run (is the model on the GPU?).
$asked = @{}
$asked[$LocalRun] = Invoke-Step "ask $LocalRun (local default model, x$Repetitions)" {
    uv run python -m evaluation.harness ask --run $LocalRun --load $Load --questions $Questions --model default `
        --repetitions $Repetitions @Ids
}
Invoke-Step 'ollama ps after the local run' {
    $folder = Get-RunFolder $LocalRun
    docker @Compose exec -T ollama ollama ps | Tee-Object -FilePath (Join-Path $folder 'ollama_ps.txt')
} | Out-Null
if (-not $SkipCloud) {
    $asked[$CloudRun] = Invoke-Step "ask $CloudRun ($CloudModel, x$Repetitions)" {
        uv run python -m evaluation.harness ask --run $CloudRun --load $Load --questions $Questions `
            --model $CloudModel --repetitions $Repetitions @Ids
    }
}

# 2. The passages given to the model, read while the installation is as it was.
$read = @{}
foreach ($run in $asked.Keys) {
    if (-not $asked[$run]) { continue }
    $read[$run] = Invoke-Step "passages $run" {
        uv run python -m evaluation.harness passages --folder (Get-RunFolder $run)
    }
}

# 3. The measures (source hit rate, not found, times), faithfulness, correctness by the judge if it exists.
$timedRuns = if ($Repetitions -eq 1 -and (Test-Command 'measure' '--timed-runs')) { @('--timed-runs', '1') } else { @() }
$judgeExists = Test-Command 'judge'
foreach ($run in $asked.Keys) {
    if (-not $asked[$run]) { continue }
    Invoke-Step "measure $run" {
        uv run python -m evaluation.harness measure --folder (Get-RunFolder $run) @timedRuns
    } | Out-Null
    if ($read[$run]) {
        Invoke-Step "faithfulness $run (Ragas 0.4.4, Claude Opus 5.5)" {
            uv run --with ragas==0.4.4 --with anthropic python -m evaluation.harness faithfulness --folder (Get-RunFolder $run)
        } | Out-Null
    }
    if ($judgeExists) {
        Invoke-Step "judge $run (correctness, Claude Opus 5.5)" {
            uv run --with anthropic python -m evaluation.harness judge --folder (Get-RunFolder $run)
        } | Out-Null
    }
}

# 4. The raters' sheets (not in the smoke test: the second rater's sample needs all 40 answerable questions).
if (-not $Smoke -and $asked[$LocalRun] -and $asked[$CloudRun]) {
    Invoke-Step 'sheets D3sheets' {
        uv run python -m evaluation.harness sheets --run D3sheets --first (Get-RunFolder $LocalRun) --second (Get-RunFolder $CloudRun)
    } | Out-Null
}

# 5. The wiki's own tests, last, so that they never run beside a timed answer. Only the development database is
#    started (its Ollama and mail catcher would take the GPU memory and port 8025 of the installation).
if (-not $Smoke -and -not $SkipTests) {
    $tests = Join-Path $Runs ("D1_{0}_{1:yyyy-MM-dd}" -f (git rev-parse --short HEAD).Trim(), (Get-Date))
    New-Item -ItemType Directory -Force -Path $tests | Out-Null
    Invoke-Step 'development database for the tests' {
        docker compose -f compose.development.yaml up -d --wait postgres
    } | Out-Null
    Invoke-Step 'backend tests (pytest)' {
        uv run pytest -q -p no:cacheprovider --junitxml (Join-Path $tests 'pytest.xml')
    } | Out-Null
    $vitestXml = '--outputFile.junit=' + (Join-Path (Resolve-Path -LiteralPath $tests).Path 'vitest.xml')
    Invoke-Step 'web client tests (Vitest)' {
        npm test --prefix frontend -- --reporter=default --reporter=junit $vitestXml
    } | Out-Null
}

Write-Log ("`n===== SUMMARY ({0:yyyy-MM-dd HH:mm:ss}) =====" -f (Get-Date))
$Summary | ForEach-Object { Write-Log $_ }
