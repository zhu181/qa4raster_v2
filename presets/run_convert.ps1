<#
.SYNOPSIS
    Run `python -m next_qa4raster_convert convert` with peak-RSS + wall-time
    instrumentation, for the ISMN all-network re-convert (Task 83).

.DESCRIPTION
    Same peak-RSS trick as `run_validate.ps1` (Task 80) and the convert
    loop inside `run_full_archive.ps1` (Task 79): a generated `memrun.py`
    wraps the module call via `runpy.run_module`, then reports
    `PeakWorkingSetSize` and elapsed wall seconds on stderr.

    Why a separate wrapper rather than `-Mode convert`: `run_full_archive`
    derives a *slice* config from the product table and always injects a
    `network_filter` / time window. Task 83's config is deliberately
    un-sliced (one store, `N` small enough to fit in RAM), so it needs a
    path that takes the config verbatim.

    Task 83 needs two numbers from this run: the peak RSS (acceptance
    criterion: stays near the `T x N x 8` pivot, not the full-archive
    figure) and the wall time (acceptance criterion: recorded).

.EXAMPLE
    ./run_convert.ps1 -Config presets/convert/ismn_all_networks_2010_2024.json
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Config,

    [string]$ConvertVenv,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$PresetDir = $PSScriptRoot

if (-not $ConvertVenv) {
    $repoRoot = Split-Path $PresetDir -Parent
    $ConvertVenv = Join-Path $repoRoot 'tools/convert/.venv'
}
$Py = Join-Path $ConvertVenv 'Scripts/python.exe'
if (-not (Test-Path $Py)) { $Py = Join-Path $ConvertVenv 'bin/python' }
if (-not (Test-Path $Py)) { throw "No python in convert venv at $ConvertVenv" }

$cfg = Get-Content $Config -Raw | ConvertFrom-Json
$out = $cfg.output
if (-not $out) { throw "Config has no 'output' field: $Config" }

$TmpDir = Join-Path $env:TEMP "q4r_convert_$(Get-Date -Format 'yyyyMMdd_HHmmss')_$([guid]::NewGuid().ToString('N').Substring(0,8))"
New-Item -ItemType Directory -Force -Path $TmpDir | Out-Null
$MemRun = Join-Path $TmpDir 'memrun.py'
$Log = Join-Path $TmpDir 'convert.log'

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

$dry = @()
if ($DryRun) { $dry = @('--dry-run') }

$argv = @($MemRun, 'next_qa4raster_convert', 'convert', '--config', $Config) + $dry
& $Py @argv *>&1 | Tee-Object -FilePath $Log
$code = $LASTEXITCODE

Write-Host "exit code   : $code"
Write-Host "output      : $out"
if (Test-Path $out) {
    $bytes = (Get-ChildItem $out -Recurse -File | Measure-Object Length -Sum).Sum
    Write-Host ("store bytes : {0:N2} GB" -f ($bytes / 1GB))
}
Write-Host "log         : $Log"
exit $code
