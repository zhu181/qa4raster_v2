<#
.SYNOPSIS
    Validate NSMC x ISMN year by year for the Task 84 shape-① campaign.

.DESCRIPTION
    Writes one validate config per year into presets/validate/ismn/ and
    runs each through run_validate.ps1 (peak RSS + wall clock), appending
    a row to presets/validate/ismn/years.csv.

    The comparison store is the full-year NSMC conversion; the reference
    is the single corrected ISMN 2010-2024 store. The validate config
    subsets both to the calendar year via time_range, so the campaign is
    15 year-scoped runs against one reference rather than 15 references.

    Sequential, and now that SPEC-align.md rev D reads only the matched
    comparison columns, a year costs ~0.77 GB instead of ~4.56 GB, so
    there is no longer a memory reason to consider overlapping them --
    but the runs are ~1 min each, so there is no wall-clock reason to
    either. Sequential keeps the peak-RSS numbers comparable year to
    year, which is the point of measuring them.

    Resumable: a year whose result store already exists is skipped unless
    -Force is passed.

.EXAMPLE
    ./run_ismn_years.ps1 -Years 2017
    ./run_ismn_years.ps1 -Force
#>
# 2024 is deliberately excluded. The source holds only 271 of 366 days
# (T=271 in nsmc_2024.zarr, 74% coverage) with no filename mismatch to
# explain it, so the year is genuinely incomplete and was dropped from
# the campaign rather than averaged over. The ISMN reference store below
# is unaffected: it is a 2010-2024 superset and every run windows to its
# own year, so it does not need rebuilding.
[CmdletBinding()]
param(
    [int[]]$Years = (2010..2023),
    [string]$OutputRoot = 'F:/DATA/zarr',
    [string]$IsmnStore = 'F:/DATA/zarr/ismn_2010_2024.zarr',
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
$PresetDir = $PSScriptRoot
$CfgDir = Join-Path $PresetDir 'validate/ismn'
$Runner = Join-Path $PresetDir 'run_validate.ps1'
New-Item -ItemType Directory -Force -Path $CfgDir | Out-Null
$Csv = Join-Path $CfgDir 'years.csv'

if (-not (Test-Path $IsmnStore)) { throw "ISMN store not found: $IsmnStore" }

# Identical for every year except the time window and the output path.
# The metric set is the Task 84 shape-① set: the three correlations plus
# bias, rmsd and ubrmsd. ubrmsd is the one that actually discriminated --
# the contaminated run scored 1.098 against a clean ~0.05, where rmsd and
# bias were both absurd but not diagnostic on their own.
function New-IsmnYearConfig {
    param([int]$Year, [string]$Out)
    return [ordered]@{
        version    = 1
        reference  = [ordered]@{
            short_name   = 'ismn'
            dataset_zarr = $IsmnStore
            variable     = 'sm'
        }
        comparisons = @(
            [ordered]@{
                short_name   = "nsmc_$Year"
                dataset_zarr = (Join-Path $OutputRoot "nsmc_$Year.zarr")
                variable     = 'sm'
                window_hours = 24.0
            }
        )
        metrics    = [ordered]@{
            scope    = 'pairwise'
            pairwise = @('pearson_r', 'spearman_r', 'rmsd', 'bias', 'ubrmsd')
        }
        time_range = @("$Year-01-01", "$Year-12-31")
        output     = $Out
    }
}

foreach ($y in $Years) {
    $cmpStore = Join-Path $OutputRoot "nsmc_$y.zarr"
    $out = Join-Path $OutputRoot "results/nsmc_vs_ismn_$y.zarr"
    $cfgPath = Join-Path $CfgDir "nsmc_vs_ismn_$y.json"

    if (-not (Test-Path $cmpStore)) {
        Write-Host "== $y  SKIP (no comparison store at $cmpStore)"
        continue
    }
    if ((Test-Path $out) -and -not $Force) {
        Write-Host "== $y  SKIP (result exists; -Force to redo)"
        continue
    }

    (New-IsmnYearConfig -Year $y -Out $out) | ConvertTo-Json -Depth 8 |
        Set-Content -Path $cfgPath -Encoding utf8

    Write-Host ("== {0}  {1}" -f $y, (Get-Date -Format 'HH:mm:ss'))
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    # Two different "already exists" guards, and conflating them cost
    # two aborted batches:
    #   * the *result* dir must not exist -- rust-core rejects creating
    #     an output that is already there, to keep a run atomic, and
    #     `--overwrite` does not cover it. So delete it here.
    #   * the *aligned* store is skip-if-exists unless --overwrite,
    #     which SPEC-align.md rev E now guards for staleness.
    if ($Force -and (Test-Path $out)) {
        Remove-Item $out -Recurse -Force
    }
    $log = if ($Force) {
        & pwsh -File $Runner -Config $cfgPath -Overwrite 2>&1
    } else {
        & pwsh -File $Runner -Config $cfgPath 2>&1
    }
    $code = $LASTEXITCODE
    $sw.Stop()
    # Join before matching: the console hard-wraps the "Run ... complete"
    # line at the terminal width, so a per-element regex sees a fragment
    # like "s fully scorable" and captures nothing.
    $joined = ($log -join "`n")
    $scored = if ($joined -match '(\d+)/(\d+)\s+pixels fully scorable') { "$($Matches[1])/$($Matches[2])" } else { '' }
    $peak = if ($joined -match 'PEAK_RSS_MB=([\d.]+)') { $Matches[1] } else { '' }
    $joined -split "`n" | Where-Object { $_ -match 'PEAK_RSS|ERROR|Traceback' } |
        ForEach-Object { "   $_" }

    # Sum by accumulation. Measure-Object returns 0 for a recursive sum
    # in this sandbox, which silently put a 0.00 GB in every row of the
    # first run of this script; the stores were on disk and fine.
    $bytes = 0
    if (Test-Path $out) {
        foreach ($f in (Get-ChildItem $out -Recurse -File)) { $bytes += $f.Length }
    }
    $row = [pscustomobject]@{
        year = $y; exit = $code; scorable = $scored; peak_rss_mb = $peak
        wall_s = [math]::Round($sw.Elapsed.TotalSeconds, 1)
        result_mb = [math]::Round($bytes / 1MB, 2)
        at = (Get-Date -Format 's')
    }
    $row | Export-Csv -Path $Csv -Append -NoTypeInformation
    Write-Host ("   -> exit {0}, {1} scorable, {2} MB, {3} s" -f $code, $scored, $row.result_mb, $row.wall_s)
    if ($code -ne 0) { Write-Host "   !! $y failed; stopping the batch" ; break }
}

Write-Host ''
Write-Host '--- batch summary ---'
if (Test-Path $Csv) { Import-Csv $Csv | Format-Table -AutoSize }
