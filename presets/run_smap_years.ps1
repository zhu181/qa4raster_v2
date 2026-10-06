<#
.SYNOPSIS
    Convert SMAP L3 enhanced 9 km year by year for the shape-② campaign.

.DESCRIPTION
    Shape ② needs an SMAP store for every year it covers. Only
    smap_spl3smpe_2017.zarr existed, so 2018-2021 are missing.

    Same shape as run_nsmc_years.ps1: one config per year into
    presets/convert/smap/, a row per year into years.csv, sequential,
    resumable, -Force to rebuild.

    Sequential because a convert peaks near the full dense output array.
    SMAP's output chunks are (365, 4096) rather than NSMC's (365, 256),
    so per-chunk buffers are 16x larger; whether that changes the peak
    is measured per year from the runner's own PEAK_RSS_MB rather than
    assumed.

.EXAMPLE
    ./run_smap_years.ps1 -Years 2018
    ./run_smap_years.ps1 -Force
#>
[CmdletBinding()]
param(
    [int[]]$Years = (2018..2021),
    [string]$SourceRoot = 'F:/DATA/smap',
    [string]$OutputRoot = 'F:/DATA/zarr',
    # 4096 matches the shipped examples/from_F_DATA/convert_smap_l3_*.json
    # and smap_spl3smpe_2017.zarr. 256 is the NSMC campaign value, and is
    # the setting that makes SMAP fit in this machine's 31.9 GB: at 4096
    # a 2018 convert peaks at 25.7 GB and then fails to allocate the
    # 4.37 GiB dense output array.
    [int]$ChunkHint = 4096,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
$PresetDir = $PSScriptRoot
$CfgDir = Join-Path $PresetDir 'convert/smap'
$Runner = Join-Path $PresetDir 'run_convert.ps1'
New-Item -ItemType Directory -Force -Path $CfgDir | Out-Null
$Csv = Join-Path $CfgDir 'years.csv'

if (-not (Test-Path $SourceRoot)) { throw "SMAP source root not found: $SourceRoot" }

function New-SmapConfig {
    param([int]$Year, [string]$Out)
    return [ordered]@{
        dataset = [ordered]@{
            short_name   = "smap_spl3smpe_$Year"
            reader       = 'geo_raster_file'
            storage_path = $SourceRoot
            variable     = 'sm'
            bbox         = @(-90.0, -180.0, 90.0, 180.0)
            reader_options = [ordered]@{
                format = 'hdf5_smap'
                grid   = [ordered]@{
                    n_cols = 1624; n_rows = 2436
                    lon_origin = -173.675; lat_origin = 85.044
                    dx = 0.22125; dy = 0.22125; crs = 'EPSG:6933'
                }
                regrid_target_grid = 'smap_9km_ease_grid_2'
                path_template      = '{year}.{month}.{day}/SMAP_L3_SM_P_E_{year}{month}{day}_R19240_001.h5'
                filename_glob      = '*.h5'
                date_regex         = '(20\d{2})\.(\d{2})\.(\d{2})'
                date_groups        = [ordered]@{ year = 1; month = 2; day = 3 }
                date_format        = '%Y.%m.%d'
                extras = [ordered]@{
                    sm   = [ordered]@{ path = 'Soil_Moisture_Retrieval_Data_AM/soil_moisture' }
                    qual = [ordered]@{ path = 'Soil_Moisture_Retrieval_Data_AM/retrieval_qual_flag' }
                }
                valid_range  = @(0.0, 1.0)
                fill_value   = -9999.0
                parallel_io  = [ordered]@{ enabled = $true; max_workers = 4 }
            }
        }
        time_range        = @("$Year-01-01", "$Year-12-31")
        chunk_hint_pixels = $ChunkHint
        idempotency       = 'mtime'
        output            = $Out
    }
}

foreach ($y in $Years) {
    $out = Join-Path $OutputRoot "smap_spl3smpe_$y.zarr"
    $cfgPath = Join-Path $CfgDir "smap_spl3smpe_$y.json"

    if ((Test-Path $out) -and -not $Force) {
        Write-Host "== $y  SKIP (store exists; -Force to rebuild)"
        continue
    }

    # Count day-dirs of the form YYYY.MM.DD; the source is one HDF5 per
    # day in its own directory, so a missing day is a missing directory.
    $days = (Get-ChildItem $SourceRoot -Directory -Filter "$y.*.*" -ErrorAction SilentlyContinue).Count
    if ($days -eq 0) {
        Write-Host "== $y  SKIP (no $y.MM.DD dirs in $SourceRoot)"
        continue
    }

    (New-SmapConfig -Year $y -Out $out) | ConvertTo-Json -Depth 8 |
        Set-Content -Path $cfgPath -Encoding utf8

    Write-Host ("== {0}  {1} source day-dirs  {2}" -f $y, $days, (Get-Date -Format 'HH:mm:ss'))
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    & pwsh -File $Runner -Config $cfgPath *>&1 |
        Where-Object { $_ -match 'read complete|PEAK_RSS|store bytes|exit code|ERROR|Traceback|convert: done' } |
        ForEach-Object { "   $_" }
    $code = $LASTEXITCODE
    $sw.Stop()

    $bytes = 0
    if (Test-Path $out) { foreach ($f in (Get-ChildItem $out -Recurse -File)) { $bytes += $f.Length } }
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
