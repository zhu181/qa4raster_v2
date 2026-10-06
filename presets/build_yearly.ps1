<#
.SYNOPSIS
    Build one product's yearly store: quarterly converts, merge, verify,
    then prune the slices.

.DESCRIPTION
    Task 78's procedure, in the order it must run. `convert` has no
    append mode, so a year that does not fit in RAM is built as calendar
    quarters and joined with `merge` (ADR-0043). The order matters:

      1. convert each quarter  (run_full_archive.ps1 -SliceDays 90)
      2. merge the quarters into <Name>_<Year>.zarr
      3. verify the merged store (shape, form, spatial axis, T == sum)
      4. prune the quarter stores -- ONLY after (3) passes

    Re-running is safe and cheap after a failure: convert is idempotent on
    `mtime`, and a merge refuses to replace an existing store unless
    -Overwrite is passed, so a completed product is not rebuilt by accident.

    The slice configs are kept under `presets/slices/` and every step is
    logged to `presets/logs/<product>_<year>.log`, so a re-run can see
    exactly which windows produced which stores.

.EXAMPLE
    # Build both yearly stores (the Task 78 run)
    ./build_yearly.ps1 -Product nsmc -Year 2017
    ./build_yearly.ps1 -Product smap -Year 2017

.EXAMPLE
    # Merge and verify only; the quarters already exist
    ./build_yearly.ps1 -Product nsmc -Year 2017 -SkipConvert

.EXAMPLE
    # See the plan, touch nothing
    ./build_yearly.ps1 -Product smap -Year 2017 -DryRun
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('nsmc', 'smap')]
    [string]$Product,

    [int]$Year = 2017,

    [string]$OutputRoot = 'F:/DATA/zarr',
    [string]$ConvertVenv,

    # Skip the convert pass (quarters already on disk).
    [switch]$SkipConvert,
    # Merge and verify, but leave the quarter stores in place.
    [switch]$KeepSlices,
    # Replace an existing yearly store. Without this the merge refuses,
    # which is what stops a completed product from being rebuilt.
    [switch]$Overwrite,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$PresetDir = $PSScriptRoot

# 2017 products. `Name` is the store-name prefix run_full_archive.ps1
# uses; `Template` supplies chunk_hint_pixels for the merge envelope.
#   nsmc  (envi_bsq,  1 variable  `sm`)            ~4.4 GiB/year
#   smap  (hdf5_smap, 2 variables `sm` + `qual`)   ~8.8 GiB/year
$Products = @{
    nsmc = @{ Name = 'nsmc'; Template = 'convert/nsmc_2017.json' }
    smap = @{ Name = 'smap_spl3smpe'; Template = 'convert/smap_2017.json' }
}
$spec = $Products[$Product]
$Template = Join-Path $PresetDir $spec.Template
if (-not (Test-Path $Template)) { throw "Missing preset template: $Template" }

if (-not $ConvertVenv) {
    $repoRoot = Split-Path $PresetDir -Parent
    $ConvertVenv = Join-Path $repoRoot 'tools/convert/.venv'
}
$Py = Join-Path $ConvertVenv 'Scripts/python.exe'
if (-not (Test-Path $Py)) { $Py = Join-Path $ConvertVenv 'bin/python' }
if (-not (Test-Path $Py)) { throw "No python in convert venv at $ConvertVenv" }

$LogDir = Join-Path $PresetDir 'logs'
$MergeDir = Join-Path $PresetDir 'merge'
New-Item -ItemType Directory -Force -Path $LogDir, $MergeDir | Out-Null
$Log = Join-Path $LogDir "$Product`_$Year.log"

$YearlyStore = Join-Path $OutputRoot "$($spec.Name)_$Year.zarr"
$MergeCfg = Join-Path $MergeDir "$Product`_$Year.json"
$Runner = Join-Path $PresetDir 'run_full_archive.ps1'

function Write-Log {
    param([string]$Message)
    $line = "[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
    Write-Host $line
    Add-Content -Path $Log -Value $line -Encoding utf8
}

$freeBefore = (Get-PSDrive -Name ([System.IO.Path]::GetPathRoot($OutputRoot).TrimEnd(':', '\'))).Free

if ($DryRun) {
    Write-Host "would build $YearlyStore from the $Year quarters of $Product"
    Write-Host "    convert:   $Runner -Product $Product -StartYear $Year -EndYear $Year"
    Write-Host "    merge cfg: $MergeCfg"
    Write-Host "    log:       $Log"
    & $Runner -Product $Product -StartYear $Year -EndYear $Year -DryRun
    return
}

Write-Log "=== build_yearly: $Product $Year ==="
Write-Log "output store : $YearlyStore"
Write-Log "free before  : $([math]::Round($freeBefore / 1GB, 1)) GB"

# --- 1. convert the quarters -------------------------------------------
if ($SkipConvert) {
    Write-Log "step 1: skipped (-SkipConvert)"
} else {
    Write-Log "step 1: converting $Year quarters (SliceDays 90)"
    & $Runner -Product $Product -StartYear $Year -EndYear $Year -SliceDays 90 `
        -OutputRoot $OutputRoot -ConvertVenv $ConvertVenv *>&1 |
        Tee-Object -FilePath $Log -Append | Select-String -Pattern 'PEAK_RSS_MB|===|converted|WARNING|error'
    if ($LASTEXITCODE -ne 0) { throw "convert pass failed (exit $LASTEXITCODE); see $Log" }
}

# --- 2. merge ----------------------------------------------------------
# Slice store names are exactly `<Name>_<yyyyMMdd>_<yyyyMMdd>.zarr`, so an
# ordinal name sort is a chronological sort. `merge` canonicalises by
# first timestamp anyway; this keeps the config readable.
#
# The pattern is a regex, not a wildcard: `<Name>_<Year>*_*.zarr` also
# matches hand-made smoke stores like `nsmc_2017_w01.zarr` and
# `nsmc_20170628.zarr`, which belong to a different "dataset" (their
# short_name is per-slice, e.g. `nsmc_smc_2017`) and would make the merge
# refuse -- correctly, but not for a reason this script should be
# provoking. Only the two-8-digit-date form is a quarterly slice.
$SlicePattern = "^$([regex]::Escape($spec.Name))_$Year\d{4}_\d{8}\.zarr$"
$Slices = @(
    Get-ChildItem -Path $OutputRoot -Directory |
        Where-Object { $_.Name -match $SlicePattern } |
        Sort-Object Name | Select-Object -ExpandProperty FullName
)
if ($Slices.Count -lt 2) {
    throw "expected 2+ quarterly stores matching $SlicePattern under $OutputRoot, found $($Slices.Count)"
}
Write-Log "step 2: merging $($Slices.Count) slices"
foreach ($s in $Slices) { Write-Log "    input: $s" }

$chunkHint = (Get-Content $Template -Raw | ConvertFrom-Json).chunk_hint_pixels
$mergeBlob = [ordered]@{
    version            = 1
    inputs             = @($Slices)
    output             = $YearlyStore
    # Omitted for a year whose slices were converted with different
    # presets; here it is explicit so the envelope is self-contained.
    chunk_hint_pixels  = $chunkHint
}
$mergeBlob | ConvertTo-Json -Depth 4 | Set-Content -Path $MergeCfg -Encoding utf8
Write-Log "step 2: merge config -> $MergeCfg"

$mergeArgs = @('-m', 'next_qa4raster_convert', 'merge', '--config', $MergeCfg)
if ($Overwrite) { $mergeArgs += '--overwrite' }

# Resolve + preconditions first, writing nothing. This is Task 78's
# verification command, and it has to run HERE: afterwards the quarters
# are pruned, so a later `--dry-run` has nothing to resolve.
Write-Log "step 2: merge --dry-run (resolve + preconditions, writes nothing)"
& $Py @mergeArgs --dry-run *>&1 | Tee-Object -FilePath $Log -Append |
    Select-String -Pattern 'dry run|input |note:|error'
if ($LASTEXITCODE -ne 0) { throw "merge --dry-run failed (exit $LASTEXITCODE); see $Log" }

Write-Log "step 2: merging"
& $Py @mergeArgs *>&1 | Tee-Object -FilePath $Log -Append | Select-String -Pattern 'merged|error'
if ($LASTEXITCODE -ne 0) { throw "merge failed (exit $LASTEXITCODE); see $Log" }
if (-not (Test-Path $YearlyStore)) { throw "merge reported success but $YearlyStore does not exist" }

# --- 3. verify ---------------------------------------------------------
# The merge already enforced the preconditions (one dataset, one form,
# identical spatial axis, disjoint time axes). What is checked here is the
# outcome: the merged T is the sum of the parts, the store is sparse, and
# it is actually readable by zarr after the rename publish.
Write-Log "step 3: verifying $YearlyStore"
$verify = @"
import json, sys
import zarr
store = sys.argv[1]
group = zarr.open_group(store, mode='r')
names = sorted(group.array_keys())
arr = group['soil_moisture'] if 'soil_moisture' in names else group['sm']
t, n = arr.shape
source = json.load(open(store + '/.q4r/source.json', encoding='utf-8'))
print(json.dumps({
    'T': int(t), 'N': int(n), 'arrays': names, 'dtypes': {k: str(group[k].dtype) for k in names},
    'sparse': 'land_pixel_id' in names,
    'has_land_mask': __import__('os').path.exists(store + '/.q4r/land_mask.json'),
    'short_name': source.get('short_name'), 'merged': source.get('merged'),
    'n_inputs': len(source.get('inputs', [])),
    'time_first': int(group['time'][0]), 'time_last': int(group['time'][-1]),
}, indent=2))
"@
$summary = & $Py -c $verify $YearlyStore
Write-Log "step 3: $($summary -join "`n")"
$info = $summary | ConvertFrom-Json
if ($info.n_inputs -ne $Slices.Count) { throw "merged store records $($info.n_inputs) inputs, expected $($Slices.Count)" }
if (-not $info.sparse) { throw "merged store is not sparse-form (no land_pixel_id)" }
if (-not $info.has_land_mask) { throw "merged store has no .q4r/land_mask.json" }

$sliceT = 0
foreach ($s in $Slices) {
    $sliceT += [int]((& $Py -c "import zarr,sys; print(zarr.open_group(sys.argv[1], mode='r')['time'].shape[0])" $s))
}
Write-Log "step 3: merged T=$($info.T) vs sum of slice T=$sliceT"
if ([int]$info.T -ne $sliceT) { throw "merged T=$($info.T) != sum of slice T=$sliceT" }

# --- 4. prune ----------------------------------------------------------
if ($KeepSlices) {
    Write-Log "step 4: kept $($Slices.Count) slice stores (-KeepSlices)"
} else {
    $freed = 0
    foreach ($s in $Slices) {
        $freed += (Get-ChildItem -Path $s -Recurse -File | Measure-Object -Property Length -Sum).Sum
        Remove-Item -Recurse -Force $s
        Write-Log "step 4: pruned $s"
    }
    Write-Log "step 4: freed $([math]::Round($freed / 1GB, 2)) GB of slices"
}

# --- report ------------------------------------------------------------
$yearlyBytes = (Get-ChildItem -Path $YearlyStore -Recurse -File | Measure-Object -Property Length -Sum).Sum
$freeAfter = (Get-PSDrive -Name ([System.IO.Path]::GetPathRoot($OutputRoot).TrimEnd(':', '\'))).Free
Write-Log "yearly store on disk: $([math]::Round($yearlyBytes / 1GB, 2)) GB"
Write-Log "free after   : $([math]::Round($freeAfter / 1GB, 1)) GB"
Write-Log "delta        : $([math]::Round(($freeBefore - $freeAfter) / 1GB, 2)) GB"
Write-Log "=== done: $YearlyStore ==="
