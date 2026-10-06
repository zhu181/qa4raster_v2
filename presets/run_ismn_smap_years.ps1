<#
.SYNOPSIS
    Validate shape ② — one ISMN reference against NSMC *and* SMAP per year.

.DESCRIPTION
    Shape ① (run_ismn_years.ps1) pairs ISMN with NSMC. Shape ② adds SMAP
    as a second comparison in the same run, so both satellite products
    are scored against the same in-situ sensors through one reference
    and one align per pair.

    This is the shape that was blocked on memory: before SPEC-align.md
    rev D, a point reference against a 1608531-pixel raster cost 4.56 GB
    *per comparison*, because align materialised the whole comparison
    before subsetting. With the gather it is ~0.77 GB, and two
    comparisons are affordable in one process.

    A year needs BOTH `nsmc_<year>.zarr` and `smap_spl3smpe_<year>.zarr`.
    Years missing either are reported and skipped, not silently run with
    one comparison -- a one-comparison result would still be labelled
    "shape 2" and quietly mean shape 1.

.EXAMPLE
    ./run_ismn_smap_years.ps1 -Years 2017
    ./run_ismn_smap_years.ps1 -ListOnly
#>
[CmdletBinding()]
param(
    [int[]]$Years = (2017..2021),
    [string]$OutputRoot = 'F:/DATA/zarr',
    [string]$IsmnStore = 'F:/DATA/zarr/ismn_2010_2024.zarr',
    [switch]$Force,
    [switch]$ListOnly
)

$ErrorActionPreference = 'Stop'
$PresetDir = $PSScriptRoot
$CfgDir = Join-Path $PresetDir 'validate/shape2'
$Runner = Join-Path $PresetDir 'run_validate.ps1'
New-Item -ItemType Directory -Force -Path $CfgDir | Out-Null
$Csv = Join-Path $CfgDir 'years.csv'

if (-not (Test-Path $IsmnStore)) { throw "ISMN store not found: $IsmnStore" }

function New-Shape2Config {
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
            },
            [ordered]@{
                short_name   = "smap_$Year"
                dataset_zarr = (Join-Path $OutputRoot "smap_spl3smpe_$Year.zarr")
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

$skipped = @()
foreach ($y in $Years) {
    $nsmc = Join-Path $OutputRoot "nsmc_$y.zarr"
    $smap = Join-Path $OutputRoot "smap_spl3smpe_$y.zarr"
    if (-not ((Test-Path $nsmc) -and (Test-Path $smap))) {
        $missing = @()
        if (-not (Test-Path $nsmc)) { $missing += 'nsmc' }
        if (-not (Test-Path $smap)) { $missing += 'smap' }
        $skipped += $y
        Write-Host ("== {0}  SKIP (missing {1})" -f $y, ($missing -join ', '))
        continue
    }
    if ($ListOnly) { Write-Host ("== {0}  READY" -f $y); continue }
    break
}

if ($ListOnly) {
    if ($skipped) { Write-Host "`nnot runnable: $($skipped -join ', ')" }
    return
}

foreach ($y in $Years) {
    $nsmc = Join-Path $OutputRoot "nsmc_$y.zarr"
    $smap = Join-Path $OutputRoot "smap_spl3smpe_$y.zarr"
    if (-not ((Test-Path $nsmc) -and (Test-Path $smap))) { continue }

    $out = Join-Path $OutputRoot "results/ismn_vs_nsmc_smap_$y.zarr"
    $cfgPath = Join-Path $CfgDir "ismn_vs_nsmc_smap_$y.json"
    if ((Test-Path $out) -and -not $Force) {
        Write-Host "== $y  SKIP (result exists; -Force to redo)"
        continue
    }

    (New-Shape2Config -Year $y -Out $out) | ConvertTo-Json -Depth 8 |
        Set-Content -Path $cfgPath -Encoding utf8

    Write-Host ("== {0}  {1}" -f $y, (Get-Date -Format 'HH:mm:ss'))
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    # rust-core refuses to create a result zarr that already exists, to
    # keep a run atomic; --overwrite only covers the *aligned* store.
    if ($Force -and (Test-Path $out)) { Remove-Item $out -Recurse -Force }
    $log = if ($Force) {
        & pwsh -File $Runner -Config $cfgPath -Overwrite 2>&1
    } else {
        & pwsh -File $Runner -Config $cfgPath 2>&1
    }
    $code = $LASTEXITCODE
    $sw.Stop()
    $joined = ($log -join "`n")
    $scored = if ($joined -match '(\d+)/(\d+)\s+pixels fully scorable') { "$($Matches[1])/$($Matches[2])" } else { '' }
    $peak = if ($joined -match 'PEAK_RSS_MB=([\d.]+)') { $Matches[1] } else { '' }
    $joined -split "`n" | Where-Object { $_ -match 'PEAK_RSS|ERROR|Traceback' } |
        ForEach-Object { "   $_" }

    $bytes = 0
    if (Test-Path $out) { foreach ($f in (Get-ChildItem $out -Recurse -File)) { $bytes += $f.Length } }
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
