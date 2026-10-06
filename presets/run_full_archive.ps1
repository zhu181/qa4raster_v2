<#
.SYNOPSIS
    Drive a year of a product archive: convert the calendar quarters, and
    optionally merge them into the yearly store and/or run a validate config.

.DESCRIPTION
    Modes:
      -Mode convert   (default) convert each quarter to its own store
      -Mode merge     build_yearly.ps1 for every year in the range
      -Mode full      convert then merge (the year pipeline)
      -Mode validate  run `python -m next_qa4raster validate` on a config
                     (delegates to the root project's CLI, not the convert CLI)
      -Mode campaign  full + validate, whole years, for the entire campaign:
                     the single entry point Task 88 asks for. Implies
                     -SliceDays 365 (Task 85 settled whole years) and
                     runs each year's validate config after its convert.
                     -PlanOnly prints the (product, year) plan and touches
                     nothing, which is the cheap way to check the runner
                     covers the campaign before paying 30+ hours for it.

    Sizing:
      -SliceDays <int>    escape-hatch: an exact calendar half-day count
      -BudgetGB <int>     preferred: derive SliceDays from the memory model
                          `peak_MB = 400 + T * MB_per_day` per product
                          (NSMC 92.7, FY-3 62.6, SMAP 137.2 MB/day)

    `convert` has no append mode and the merge is a separate verb, so a
    single store spanning a whole archive cannot be built in one pass: it
    would need the entire archive resident (see README.md in this
    directory). This script splits each year into slice windows and (in
    full mode) chains into build_yearly.ps1 for the merge + verify + prune.

    Slice length is chosen for memory, not speed. The total wall time is
    the same however you slice it; only peak RSS changes.

    Re-running is safe: convert is idempotent on `mtime`, so a slice
    whose sources are unchanged is skipped. Delete a store to force a
    rebuild -- changing the *config* does NOT invalidate an mtime-fresh
    store.

.EXAMPLE
    # Quarter slices for NSMC, 2002-2024 (the default slice length)
    ./run_full_archive.ps1 -Product nsmc -StartYear 2002 -EndYear 2024

.EXAMPLE
    # See what would run, touch nothing
    ./run_full_archive.ps1 -Product smap -DryRun

.EXAMPLE
    # One year of FY-3C on a big-memory machine
    ./run_full_archive.ps1 -Product fy3c -Year 2017 -SliceDays 365

.EXAMPLE
    # Convert + merge for SMAP 2017, derived from a memory budget
    ./run_full_archive.ps1 -Product smap -Year 2017 -Mode full -BudgetGB 8

.EXAMPLE
    # Re-run a validate config without touching anything
    ./run_full_archive.ps1 -Mode validate -ValidateConfig presets/validate/nsmc_vs_smap_2017.json -DryRun
#>
[CmdletBinding()]
param(
    [ValidateSet('convert', 'merge', 'full', 'validate', 'campaign')]
    [string]$Mode = 'convert',

    [ValidateSet('nsmc', 'fy3b', 'fy3c', 'fy3d', 'smap')]
    [string]$Product,

    [int]$StartYear,
    [int]$EndYear,
    [int]$Year,

    # Sizing. Either -SliceDays (low-level) or -BudgetGB (derived from the
    # memory model). They are mutually exclusive; -BudgetGB wins when both
    # are passed (because it is the model and -SliceDays is the escape hatch).
    #
    # The memory model is `peak_MB = 400 + T * MB_per_day` with the per-
    # product MB/day rates from `docs/performance-envelope.md` (measured):
    #   NSMC  92.7   FY-3  62.6   SMAP 137.2   (MB/day)
    # On a 32 GB box budgeting 8 GB:
    #   NSMC  82 d   FY-3  121 d  SMAP  55 d
    [int]$SliceDays,
    [int]$BudgetGB,

    [string]$ConvertVenv,
    [string]$RootVenv,
    [string]$OutputRoot = 'F:/DATA/zarr',

    # For -Mode merge / -Mode full. build_yearly.ps1 reuses this.
    [switch]$MergeOverwrite,
    [switch]$KeepSlices,

    # For -Mode validate.
    [Parameter(Mandatory = $false)]
    [string]$ValidateConfig,

    # Stop after N slices (for a smoke test, or to resume by hand).
    # 0 = no limit.
    [int]$MaxSlices = 0,
    [switch]$DryRun,
    # -Mode campaign: print the (product, year) plan and touch nothing.
    [switch]$PlanOnly
)

$ErrorActionPreference = 'Stop'
$PresetDir = $PSScriptRoot

# --- Memory-bounded concurrency ----------------------------------------
# `geo_raster_file` (readers/geo_raster_file.py:866) drives a ThreadPoolExecutor
# sized by `reader_options.parallel_io.max_workers` (templates set 4) and
# each worker holds up to `cache_bytes` (default 1 GiB) of decoded source
# raster blocks. On an 8-core box with `max_workers = 4`, peak read cache
# is ~4 GiB — that's why the templates stay at 4 even though `cpu_count() = 8`
# would otherwise allow the cap at 866. The cap is per-product, not global;
# setting max_workers above the box's RAM divided by ~1.5 GiB-per-worker is
# how you would crash the convert.
#
# Re-running this script with a different box therefore requires checking
# `parallel_io.max_workers` in `presets/convert/*.json` against
# `(available RAM - 8 GiB headroom) / 1.5 GiB per worker`, not just against
# `os.cpu_count()`.

# Archive extents, measured from the filenames on disk -- these are the
# real first/last observation days, NOT whole calendar years. Several
# products start or stop mid-year, and slicing to a bare year would ask
# for files that do not exist (convert then exits 1 with "reader
# returned no observations in the requested time range").
#   nsmc  8124 .img          2002-06-02 .. 2024-09-27
#   fy3b  3200 .TIFF         2010-11-11 .. 2019-08-19
#   fy3c  2272 .TIFF         2013-09-29 .. 2020-02-04
#   fy3d  2498 .TIFF         2018-01-01 .. 2024-11-04
#   smap  1793 granules      2017-01-01 .. 2021-12-31
$Archive = @{
    nsmc = @{ From = '2002-06-02'; To = '2024-09-27'; Template = 'convert/nsmc_2017.json'; Name = 'nsmc'; MBperDay = 92.7
              Result = 'nsmc_vs_ismn_{year}.zarr'; VDir = 'validate/ismn'; VPrefix = 'nsmc_vs_ismn_{year}.json' }
    fy3b = @{ From = '2010-11-11'; To = '2019-08-19'; Template = 'convert/fy3b_2017.json'; Name = 'fy3b_mwri'; MBperDay = 62.6
              Result = 'fy3b_vs_ismn_{year}.zarr'; VDir = 'validate/fy3_years'; VPrefix = 'fy3b_ismn_{year}.json' }
    fy3c = @{ From = '2013-09-29'; To = '2020-02-04'; Template = 'convert/fy3c_2017.json'; Name = 'fy3c_mwri'; MBperDay = 62.6
              Result = 'fy3c_vs_ismn_{year}.zarr'; VDir = 'validate/fy3_years'; VPrefix = 'fy3c_ismn_{year}.json' }
    fy3d = @{ From = '2018-01-01'; To = '2024-11-04'; Template = 'convert/fy3d_2018.json'; Name = 'fy3d_mwri'; MBperDay = 62.6
              Result = 'fy3d_vs_ismn_{year}.zarr'; VDir = 'validate/fy3_years'; VPrefix = 'fy3d_ismn_{year}.json' }
    smap = @{ From = '2017-01-01'; To = '2021-12-31'; Template = 'convert/smap_2017.json'; Name = 'smap_spl3smpe'; MBperDay = 137.2
              Result = 'ismn_vs_nsmc_smap_{year}.zarr'; VDir = 'validate/shape2'; VPrefix = 'ismn_vs_nsmc_smap_{year}.json' }
}

# -Mode campaign: the years the campaign actually covers, per product. These
# are the *planned* years, not the archive extents. Two exclusions, and the
# difference matters:
#   - archive EDGE years (fy3b 2010/2019, fy3c 2013/2020, fy3d 2024) are
#     short because the archive itself starts or stops inside the year --
#     51, 230, 94, 35 and 309 days. Not gaps, boundaries.
#   - mid-series GAP years (fy3c 2015/2018, fy3d 2021, nsmc 2024) ARE
#     included, per Task 121, and are tagged by coverage everywhere they
#     are reported. See docs/fy3-coverage.json.
# The runner drives the campaign, so it must know the same exclusions
# scripts/campaign_manifest.py and docs/fy3-coverage.json do; the three
# are cross-checked by `campaign_manifest.py`.
$CampaignYears = @{
    nsmc = @(2010, 2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024)
    smap = @(2017, 2018, 2019, 2020, 2021)
    fy3b = @(2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018)
    fy3c = @(2014, 2015, 2016, 2017, 2018, 2019)
    fy3d = @(2018, 2019, 2020, 2021, 2022, 2023)
}


# --- -Mode validate ----------------------------------------------------
# The validate pipeline lives in the root project (not tools/convert) and is
# not the convert CLI. The "validate" mode therefore takes a different venv
# and a validate config; -Product is not relevant.
if ($Mode -eq 'validate') {
    if (-not $ValidateConfig) { throw "-Mode validate requires -ValidateConfig <path>" }
    if (-not (Test-Path $ValidateConfig)) { throw "Validate config not found: $ValidateConfig" }
    if (-not $RootVenv) {
        $repoRoot = Split-Path $PresetDir -Parent
        $RootVenv = Join-Path $repoRoot '.venv'
    }
    $RootPy = Join-Path $RootVenv 'Scripts/python.exe'
    if (-not (Test-Path $RootPy)) { $RootPy = Join-Path $RootVenv 'bin/python' }
    if (-not (Test-Path $RootPy)) { throw "No python in root venv at $RootVenv" }

    # The validate CLI requires --output, which the config also carries. We
    # pass the config's output verbatim so a hand-written --ValidateOutput
    # is unnecessary; in a campaign run, the config is the source of truth.
    $vc = Get-Content $ValidateConfig -Raw | ConvertFrom-Json
    if (-not $vc.output) { throw "Validate config has no 'output' field: $ValidateConfig" }
    $env:PYTHONPATH = (Split-Path $PresetDir -Parent) + '/src'
    $vArgs = @('-m', 'next_qa4raster', 'validate', $ValidateConfig, '--output', $vc.output)
    if ($DryRun) { $vArgs += '--dry-run' }
    Write-Host "validate ..."
    & $RootPy @vArgs
    exit $LASTEXITCODE
}

# From here on, -Product is required.
if (-not $Product) { throw "-Mode $Mode requires -Product" }
$spec = $Archive[$Product]
$specFrom = [datetime]::ParseExact($spec.From, 'yyyy-MM-dd', $null)
$specTo = [datetime]::ParseExact($spec.To, 'yyyy-MM-dd', $null)

# -Year is a convenience for -StartYear -EndYear <Year>
if ($Year) { $StartYear = $Year; $EndYear = $Year }

if (-not $StartYear) { $StartYear = $specFrom.Year }
if (-not $EndYear) { $EndYear = $specTo.Year }

# --- -Mode campaign: one entry point for the whole campaign -------------
# Task 88: "All shapes complete for every planned year, driven from
# run_full_archive.ps1 rather than hand-invoked." The stores in the
# campaign were in fact produced by sibling drivers (run_fy3_years.ps1,
# run_nsmc_years.ps1, ...) as each task ran, so the criterion was not
# met by the campaign that exists. This mode is the fix: one invocation
# per product covers every planned year, and -PlanOnly checks coverage
# without paying for the converts.
if ($Mode -eq 'campaign') {
    $planned = $CampaignYears[$Product]
    if (-not $planned) { throw "No campaign years defined for -Product $Product" }
    $years = $planned | Where-Object { $_ -ge $StartYear -and $_ -le $EndYear }
    if (-not $years) { throw "No campaign years in $StartYear..$EndYear for $Product" }

    # Whole years, not quarters. Task 85 measured quarter-merge at 4
    # quarter stores per year against 1 whole-year store, for the same
    # result: peak RSS and disk are both higher, and the merge is a
    # separate step that can be skipped.
    $SliceDays = 365
    $Mode = 'full'
    # Constrain the convert loop below to exactly the campaign years. The
    # loop otherwise walks every year in $StartYear..$EndYear, which for
    # campaign mode would silently include the partial archive years the
    # campaign deliberately drops.
    $script:YearFilter = $years
    $script:RunValidate = $true

    $vdir = Join-Path $PresetDir $spec.VDir
    Write-Host "campaign: $Product, $($years -join ', ')"
    Write-Host "  convert -> $OutputRoot/$($spec.Name)_<year>.zarr"
    Write-Host "  validate -> $vdir/$($spec.VPrefix -replace '\{year\}', '<year>')"
    if ($PlanOnly) {
        Write-Host "  (-PlanOnly: nothing will run)"
        return
    }
    # A result store that already exists is a refusal from the kernel
    # (writer.rs returns OutputDir { AlreadyExists } and --overwrite does
    # not cover it), so an existing result is skipped rather than
    # deleted: the runner is resumable and it never destroys output.
}

# --- Sizing: -BudgetGB (model) overrides -SliceDays --------------------
if ($BudgetGB) {
    $peakMB = $BudgetGB * 1024
    $derivedDays = [int][math]::Floor(($peakMB - 400) / $spec.MBperDay)
    $SliceDays = [math]::Max(25, [math]::Min(365, $derivedDays))
    Write-Host "[sizing] -BudgetGB $BudgetGB -> peak ${peakMB} MB / $($spec.MBperDay) MB/day = $derivedDays d -> SliceDays $SliceDays"
}

# Default: 90 d (the README's safe choice for 32 GB / 8 GB headroom on SMAP)
if (-not $SliceDays) { $SliceDays = 90 }

if (-not $ConvertVenv) {
    $repoRoot = Split-Path $PresetDir -Parent
    $ConvertVenv = Join-Path $repoRoot 'tools/convert/.venv'
}
$Py = Join-Path $ConvertVenv 'Scripts/python.exe'
if (-not (Test-Path $Py)) { $Py = Join-Path $ConvertVenv 'bin/python' }
if (-not (Test-Path $Py)) { throw "No python in convert venv at $ConvertVenv" }

$Template = Join-Path $PresetDir $spec.Template
if (-not (Test-Path $Template)) { throw "Missing preset template: $Template" }

$SliceRoot = Join-Path $env:TEMP "q4r_slices_$Product"
New-Item -ItemType Directory -Force -Path $SliceRoot | Out-Null

# Slice configs are written here and KEPT (Task 78). They are the record
# of what was actually converted: a re-run can hand-run one slice, and
# `merge` can point at the stores they name. They used to be deleted after
# each convert, which left no trace of the windows a store came from.
$SliceConfigDir = Join-Path $PresetDir 'slices'
New-Item -ItemType Directory -Force -Path $SliceConfigDir | Out-Null

# Measure a child's peak working set by having it report its own -- on
# Windows, Get-Process and Start-Process -PassThru both report a launcher
# wrapper rather than the worker.
$MemRun = Join-Path $SliceRoot 'memrun.py'
@'
import ctypes, ctypes.wintypes as wt, runpy, sys, time

class PMC(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

def peak_mb():
    p = PMC(); p.cb = ctypes.sizeof(p)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    # argtypes/restype are load-bearing on 64-bit: without them ctypes
    # marshals the HANDLE as a 32-bit int, the call fails, and the peak
    # silently reads back as 0.
    psapi.GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.POINTER(PMC), wt.DWORD]
    psapi.GetProcessMemoryInfo.restype = wt.BOOL
    if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(p), p.cb):
        return -1.0
    return p.PeakWorkingSetSize / (1024 * 1024)

if __name__ == "__main__":
    sys.argv = sys.argv[1:]
    t0 = time.perf_counter(); rc = 0
    try:
        runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True)
    except SystemExit as e:
        rc = int(e.code or 0)
    finally:
        sys.stderr.write(f"PEAK_RSS_MB={peak_mb():.1f} WALL_S={time.perf_counter()-t0:.1f}\n")
    raise SystemExit(rc)
'@ | Set-Content -Path $MemRun -Encoding utf8

# Slice boundaries are calendar-aligned, not fixed-length from Jan 1:
# 365 is not a multiple of 90, so a fixed stride would leave a 5-day runt
# at the end of every year. Quarters (and months) divide cleanly and line
# up with seasons, which is what a seasonal analysis wants anyway.
#
# Emits one PSCustomObject per slice. Deliberately NOT an array of
# 2-element arrays: a single-element outer array unrolls in the pipeline,
# and the caller would then iterate the pair's *elements* instead of the
# pair (this bit `-SliceDays 365`, which yields exactly one slice).
function Get-SliceBounds {
    param([int]$Year, [int]$Days)
    $yearStart = Get-Date -Year $Year -Month 1 -Day 1
    $yearEnd = $yearStart.AddYears(1).AddDays(-1)

    $months = if ($Days -ge 300) { 12 } elseif ($Days -ge 80) { 3 } elseif ($Days -ge 25) { 1 } else { 0 }

    if ($months -gt 0) {
        for ($m = 1; $m -le 12; $m += $months) {
            $s = Get-Date -Year $Year -Month $m -Day 1
            $e = $s.AddMonths($months).AddDays(-1)
            if ($e -gt $yearEnd) { $e = $yearEnd }
            [pscustomobject]@{ Start = $s; End = $e }
        }
        return
    }

    $cursor = $yearStart
    while ($cursor -le $yearEnd) {
        $e = $cursor.AddDays($Days - 1)
        if ($e -gt $yearEnd) { $e = $yearEnd }
        [pscustomobject]@{ Start = $cursor; End = $e }
        $cursor = $e.AddDays(1)
    }
}

$total = 0; $done = 0; $failed = @()

for ($year = $StartYear; $year -le $EndYear; $year++) {
    if ($MaxSlices -gt 0 -and $total -ge $MaxSlices) { break }
    # -Mode campaign narrows the walk to the planned years; see the
    # campaign block above for why the default range is not good enough.
    if ($script:YearFilter -and ($script:YearFilter -notcontains $year)) { continue }
    foreach ($bound in (Get-SliceBounds -Year $year -Days $SliceDays)) {
        if ($MaxSlices -gt 0 -and $total -ge $MaxSlices) { break }
        # Clip to the archive window so the boundary years ask only for
        # files that exist.
        $sliceStart = $bound.Start
        $sliceEnd = $bound.End
        if ($sliceStart -lt $specFrom) { $sliceStart = $specFrom }
        if ($sliceEnd -gt $specTo) { $sliceEnd = $specTo }
        if ($sliceStart -gt $sliceEnd) { continue }

        $from = $sliceStart.ToString('yyyy-MM-dd')
        $to = $sliceEnd.ToString('yyyy-MM-dd')
        $tag = "$($spec.Name)_$($sliceStart.ToString('yyyyMMdd'))_$($sliceEnd.ToString('yyyyMMdd'))"
        $out = "$OutputRoot/$tag.zarr"

        $cfgPath = Join-Path $SliceConfigDir "$tag.json"
        $total++

        if ($DryRun) {
            Write-Host "[dry-run] $from .. $to  ->  $out"
        } else {
            # Build the slice config from the template so every
            # reader_options block stays exactly as exercised.
            #
            # `dataset.short_name` is deliberately NOT overridden with
            # the slice tag (Task 78). It identifies the *dataset*, and
            # `merge` requires every input of one merge to share it
            # (ADR-0043 "all inputs belonging to one dataset (same
            # dataset.short_name in .q4r/source.json)"). Tagging each
            # slice with its own name made the four quarters of a year
            # look like four different datasets, so the merge that joins
            # them was refused. The store *path* still carries the tag,
            # which is what distinguishes the slices on disk.
            & $Py -c @"
import json, sys
tpl, out, tag, frm, to = sys.argv[1:6]
c = json.load(open(tpl, encoding='utf-8'))
c['time_range'] = [frm, to]
c['output'] = out
json.dump(c, open(sys.argv[6], 'w', encoding='utf-8'), indent=2, ensure_ascii=False)
"@ $Template $out $tag $from $to $cfgPath

            Write-Host "=== $tag  ($from .. $to) ==="
            $sw = [System.Diagnostics.Stopwatch]::StartNew()
            & $Py $MemRun next_qa4raster_convert convert --config $cfgPath 2>&1 |
                Select-String -Pattern 'PEAK_RSS_MB|done \u2014|ERROR|error'
            $code = $LASTEXITCODE
            $sw.Stop()
            if ($code -ne 0) {
                Write-Warning "slice $tag exited $code"
                $failed += $tag
            } else {
                $done++
            }
        }
    }
}

Write-Host ""
if ($DryRun) {
    Write-Host "$total slice(s) would run for $Product ($StartYear-$EndYear, $SliceDays days each)."
} else {
    Write-Host "converted $done/$total slice(s) for $Product."
    if ($failed.Count) { Write-Warning "failed: $($failed -join ', ')" }
    Write-Host "Stores are under $OutputRoot."
}

# -Mode merge / -Mode full: chain into build_yearly.ps1 for the merge +
# verify + prune. Doing it here rather than a separate script keeps the
# runner the one entry point for "convert a year".
if (-not $DryRun -and ($Mode -eq 'merge' -or $Mode -eq 'full')) {
    $by = Join-Path $PresetDir 'build_yearly.ps1'
    for ($y = $StartYear; $y -le $EndYear; $y++) {
        if ($script:YearFilter -and ($script:YearFilter -notcontains $y)) { continue }
        $byArgs = @('-Product', $Product, '-Year', $y, '-OutputRoot', $OutputRoot)
        if ($MergeOverwrite) { $byArgs += '-Overwrite' }
        if ($KeepSlices) { $byArgs += '-KeepSlices' }
        Write-Host "=== merge: build_yearly.ps1 -Product $Product -Year $y ==="
        & pwsh -NoProfile -File $by @byArgs
        if ($LASTEXITCODE -ne 0) { throw "merge for $Product $y exited $LASTEXITCODE" }
    }
}

# -Mode campaign: validate each planned year, after its merge, through this
# script's own -Mode validate so there is exactly one validate path in the
# repo. An existing result store is skipped, never deleted.
if ($script:RunValidate) {
    foreach ($y in $script:YearFilter) {
        $cfg = Join-Path $PresetDir ($spec.VDir + '/' + ($spec.VPrefix -replace '\{year\}', "$y"))
        $result = Join-Path "F:/DATA/zarr/results" ($spec.Result -replace '\{year\}', "$y")
        if (-not (Test-Path $cfg)) {
            Write-Warning "no validate config for $Product $y at $cfg -- skipped"
            continue
        }
        if (Test-Path $result) {
            Write-Host "validate: $Product $y -- result exists, skipped (kernel refuses overwrite)"
            continue
        }
        Write-Host "=== validate: $Product $y ==="
        & pwsh -NoProfile -File $PSCommandPath -Mode validate -ValidateConfig $cfg
        if ($LASTEXITCODE -ne 0) { throw "validate for $Product $y exited $LASTEXITCODE" }
    }
}
