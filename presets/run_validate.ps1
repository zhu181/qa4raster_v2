<#
.SYNOPSIS
    Run `python -m next_qa4raster validate` with peak-RSS + wall-time
    instrumentation and a post-run disk summary.

.DESCRIPTION
    `validate` lives in the root project, not the convert CLI, so this
    wrapper exists separately from run_full_archive.ps1's convert loop.
    It does three things the bare CLI does not:
      * measure the *child* process's peak working set on Windows
        (via psapi.GetProcessMemoryInfo, same trick as the runner's
        convert loop),
      * report wall time of the validate call,
      * report free space on the output root before and after, in case
        the run wrote a partial result.

    The wrapper writes memrun.py to a fresh $TEMP dir and invokes
    `python <memrun.py> next_qa4raster validate <cfg> --output <out>`.
    memrun.py calls `runpy.run_module("next_qa4raster", ...)` so the
    call shape is exactly the same as a hand `python -m next_qa4raster
    validate ...`, with the wrapper around it for the RSS measurement.

.EXAMPLE
    ./run_validate.ps1 -Config presets/validate/nsmc_vs_smap_2017.json
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Config,

    [string]$OutputRoot = 'F:/DATA/zarr',
    [string]$RootVenv,

    # `run_validation` reuses `results/<name>_aligned/` when it exists and
    # only recomputes the metrics. That is a *silent* reuse: if an input
    # store was rebuilt underneath (which happened when the ISMN store was
    # re-converted after the rev O variable-filter fix), the result is
    # computed against the old geometry and looks perfectly valid -- the
    # first re-run after the fix reported 6270/15668 pixels scorable,
    # byte-for-byte the contaminated run's answer, against a store that
    # now has 8079. Always pass this when an input store has changed.
    [switch]$Overwrite
)

$ErrorActionPreference = 'Stop'
$PresetDir = $PSScriptRoot

if (-not $RootVenv) {
    $repoRoot = Split-Path $PresetDir -Parent
    $RootVenv = Join-Path $repoRoot '.venv'
}
$Py = Join-Path $RootVenv 'Scripts/python.exe'
if (-not (Test-Path $Py)) { $Py = Join-Path $RootVenv 'bin/python' }
if (-not (Test-Path $Py)) { throw "No python in root venv at $RootVenv" }

$cfg = Get-Content $Config -Raw | ConvertFrom-Json
$out = $cfg.output
if (-not $out) { throw "Config has no 'output' field: $Config" }

# Where memrun.py and the captured output land.
$TmpDir = Join-Path $env:TEMP "q4r_validate_$(Get-Date -Format 'yyyyMMdd_HHmmss')_$([guid]::NewGuid().ToString('N').Substring(0,8))"
New-Item -ItemType Directory -Force -Path $TmpDir | Out-Null
$MemRun = Join-Path $TmpDir 'memrun.py'
$Log = Join-Path $TmpDir 'validate.log'

# Same wrapper as run_full_archive.ps1's convert loop. The validate
# process is a normal `python -m next_qa4raster validate ...` invocation;
# memrun.py just adds the peak-RSS line on stderr.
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

function Get-FreeGB([string]$Path) {
    $root = ([System.IO.Path]::GetPathRoot($Path)).TrimEnd(':\')
    return [math]::Round((Get-PSDrive $root).Free / 1GB, 2)
}

$freeBefore = Get-FreeGB $out
Write-Host "config : $Config"
Write-Host "output : $out"
Write-Host "free before: $freeBefore GB"
Write-Host "log    : $Log"

$env:PYTHONPATH = (Split-Path $PresetDir -Parent) + '/src'
$OverwriteArgs = @()
if ($Overwrite) { $OverwriteArgs = @('--overwrite') }
$sw = [System.Diagnostics.Stopwatch]::StartNew()
& $Py $MemRun next_qa4raster validate $Config --output $out @OverwriteArgs *>&1 |
    Tee-Object -FilePath $Log | Select-String -Pattern 'PEAK_RSS_MB|run .* complete|Dry-run ok|ERROR|error'
$code = $LASTEXITCODE
$sw.Stop()
$freeAfter = Get-FreeGB $out

Write-Host ("wall   : {0:N1} s" -f $sw.Elapsed.TotalSeconds)
Write-Host "free after : $freeAfter GB"
Write-Host ("delta  : {0:N2} GB" -f ($freeBefore - $freeAfter))
exit $code