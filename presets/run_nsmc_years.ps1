<#
.SYNOPSIS
    Convert NSMC year by year for the Task 84 shape-① campaign.

.DESCRIPTION
    Writes one config per year into presets/convert/nsmc/ and runs each
    through run_convert.ps1 (peak RSS + wall clock), appending a row to
    presets/convert/nsmc/years.csv.

    Sequential, not parallel. Each convert already saturates four IO
    workers and ~4 GB of RSS; overlapping years would trade wall clock
    for a memory ceiling this machine has not been measured for, and a
    year that dies half-written is worse than a year that starts late.

    Resumable: a year whose output store already exists is skipped unless
    -Force is passed. That matters because this batch is long enough to
    be interrupted.

.EXAMPLE
    ./run_nsmc_years.ps1 -Years 2010,2011
    ./run_nsmc_years.ps1 -Resume
#>
[CmdletBinding()]
param(
    [int[]]$Years = (2010..2024 | Where-Object { $_ -ne 2017 }),
    [string]$SourceRoot = 'F:/DATA/数据集',
    [string]$OutputRoot = 'F:/DATA/zarr',
    [switch]$Force,
    [switch]$Resume
)

$ErrorActionPreference = 'Stop'
$PresetDir = $PSScriptRoot
$CfgDir = Join-Path $PresetDir 'convert/nsmc'
$Runner = Join-Path $PresetDir 'run_convert.ps1'
New-Item -ItemType Directory -Force -Path $CfgDir | Out-Null
$Csv = Join-Path $CfgDir 'years.csv'

if (-not (Test-Path (Join-Path $SourceRoot '2010'))) {
    throw "NSMC source root has no year directories: $SourceRoot"
}

# The reader options are identical for every year; only the time window,
# short_name and output move. NSMC is already a daily product (one ENVI
# .img per day), so there is no time_aggregation to set -- that knob is
# the ISMN reader's, for hourly archives.
function New-NsmcConfig {
    param([int]$Year, [string]$Out)
    $cfg = [ordered]@{
        dataset = [ordered]@{
            short_name    = "nsmc_smc_$Year"
            reader        = 'geo_raster_file'
            storage_path  = $SourceRoot
            variable      = 'sm'
            bbox          = @(-90.0, -180.0, 90.0, 180.0)
            reader_options = [ordered]@{
                format = 'envi_bsq'
                grid   = [ordered]@{
                    n_cols = 3600; n_rows = 1800
                    lon_origin = -180.0; lat_origin = 90.0
                    dx = 0.1; dy = 0.1; crs = 'EPSG:4326'
                }
                regrid_target_grid = 'smap_9km_ease_grid_2'
                path_template      = '{year}/SmC_MERG_Day_{date}_Global.img'
                filename_glob      = '*.img'
                date_regex         = '(20\d{2})(\d{2})(\d{2})'
                date_groups        = [ordered]@{ year = 1; month = 2; day = 3 }
                date_format        = '%Y%m%d'
                fill_value         = -9999.0
                valid_range        = @(0.0, 0.7)
                parallel_io        = [ordered]@{ enabled = $true; max_workers = 4 }
            }
        }
        time_range      = @("$Year-01-01", "$Year-12-31")
        chunk_hint_pixels = 256
        idempotency     = 'mtime'
        output          = $Out
    }
    return $cfg
}

if ($Resume -and (Test-Path $Csv)) { Write-Host "resuming from $Csv" }

foreach ($y in $Years) {
    $out = Join-Path $OutputRoot "nsmc_$y.zarr"
    $cfgPath = Join-Path $CfgDir "nsmc_$y.json"

    if ((Test-Path $out) -and -not $Force) {
        Write-Host "== $y  SKIP (store exists; -Force to rebuild)"
        continue
    }

    $days = (Get-ChildItem (Join-Path $SourceRoot "$y") -Filter *.img -ErrorAction SilentlyContinue).Count
    if ($days -eq 0) {
        Write-Host "== $y  SKIP (no .img files in $SourceRoot\$y)"
        continue
    }

    # Write the config BOM-free explicitly. `Set-Content -Encoding utf8`
    # means UTF-8 *without* BOM under pwsh 7 but UTF-8 *with* BOM under
    # Windows PowerShell 5.1, so the same line produced a config the
    # convert CLI could parse in one shell and rejected in the other:
    #
    #   config is not valid JSON (Unexpected UTF-8 BOM (decode using utf-8-sig))
    #
    # A driver that works or fails depending on which PowerShell launched
    # it is a trap, and this one is invoked from several places, so the
    # encoding is pinned rather than inherited from the host.
    $json = (New-NsmcConfig -Year $y -Out $out) | ConvertTo-Json -Depth 8
    [System.IO.File]::WriteAllText(
        $cfgPath, $json, (New-Object System.Text.UTF8Encoding($false))
    )

    Write-Host ("== {0}  {1} source files  {2}" -f $y, $days, (Get-Date -Format 'HH:mm:ss'))
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    & pwsh -File $Runner -Config $cfgPath *>&1 |
        Where-Object { $_ -match 'read complete|PEAK_RSS|store bytes|exit code|ERROR|Traceback|convert: done' } |
        ForEach-Object { "   $_" }
    $code = $LASTEXITCODE
    $sw.Stop()

    $bytes = if (Test-Path $out) { (Get-ChildItem $out -Recurse -File | Measure-Object Length -Sum).Sum } else { 0 }
    $row = [pscustomobject]@{
        year = $y; source_days = $days; exit = $code
        wall_s = [math]::Round($sw.Elapsed.TotalSeconds, 1)
        store_gb = [math]::Round($bytes / 1GB, 3)
        at = (Get-Date -Format 's')
    }
    $row | Export-Csv -Path $Csv -Append -NoTypeInformation
    Write-Host ("   -> exit {0}, {1} GB, {2} s" -f $code, $row.store_gb, $row.wall_s)
    if ($code -ne 0) { Write-Host "   !! $y failed; stopping the batch" ; break }
}

Write-Host ''
Write-Host '--- batch summary ---'
if (Test-Path $Csv) { Import-Csv $Csv | Format-Table -AutoSize }
