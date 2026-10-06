<#
.SYNOPSIS
    Batch-convert FY-3 years from generated presets, one at a time, with
    peak-RSS instrumentation and a resumable skip of finished stores.

.DESCRIPTION
    Task 85 (shape ④, FY-3B 2011–2018). Two constraints shape this script:

    * **Serial, not parallel.** Whole-year FY-3B measured 15,696 MB peak
      (Task 85, 2011) against a 31.9 GB box. Two concurrent whole-year
      converts would need 31.4 GB, which is not a margin, it is a guess
      with a pagefile attached. The peak-RSS model in
      docs/performance-envelope.md predicted 22,280 MB and over-predicted
      by 30%, but "less than predicted" is not a licence to run two.

    * **Resumable.** A full year is ~2.04 h, so an interrupted batch is
      expensive to restart. A store that already exists is skipped unless
      -Force is passed, and the skip is logged rather than silent.

.EXAMPLE
    ./presets/run_fy3_years.ps1 -Sat B -Years 2012-2018
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidateSet('B', 'C', 'D')][string]$Sat,
    [Parameter(Mandatory = $true)][string]$Years,
    [switch]$Force,
    [switch]$ListOnly
)

$ErrorActionPreference = 'Stop'
$PresetDir = $PSScriptRoot
$Fy3Dir = Join-Path $PresetDir 'convert/fy3'
$LogDir = Join-Path $PresetDir 'logs'
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Summary = Join-Path $LogDir "fy3$($Sat.ToLower())_$($Years -replace '-','_').log"

function Resolve-YearList([string]$spec) {
    # The two bounds are bound to locals first on purpose. Casting
    # `$Matches[1]` inline -- `[int[]]$Matches[1]..[int]$Matches[2]` --
    # parses as a cast of the *range*, and throws
    # "Unable to cast object of type System.Int32[] to System.IConvertible"
    # the moment the spec is a range rather than a single year.
    if ($spec -match '^(\d{4})-(\d{4})$') {
        $lo = [int]$Matches[1]
        $hi = [int]$Matches[2]
        if ($hi -lt $lo) { throw "Year range is descending: $spec" }
        return @($lo..$hi)
    }
    if ($spec -notmatch '^[\d,\s]+$') { throw "Unparseable year spec: $spec" }
    return @($spec -split ',' | ForEach-Object { [int]$_.Trim() } | Where-Object { $_ })
}

# The local is deliberately NOT named `$years`. PowerShell variable names
# are case-insensitive, so `$years = @(Resolve-YearList $Years)` is
# `$Years = ...` — the parameter, which is typed `[string]`, coerces the
# 7-element array straight back to "2012 2013 2014 2015 2016 2017 2018",
# and every later loop sees one 7-character string. The symptom is a log
# line that looks like a correct year list, which is what made it survive
# three launches.
$yearList = @(Resolve-YearList $Years)
$script:ok = 0; $script:skip = 0; $script:fail = 0

"FY-3$Sat whole-year converts: $($yearList -join ', ')" | Tee-Object -FilePath $Summary
"started $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')`n" | Add-Content $Summary

if ($ListOnly) {
    foreach ($y in $yearList) {
        $cfg = Join-Path $Fy3Dir "fy3$($Sat.ToLower())_mwri_$y.json"
        $state = if (-not (Test-Path $cfg)) { 'NO PRESET' }
                 elseif ((Get-Content $cfg -Raw | ConvertFrom-Json).output -and
                        (Test-Path (Get-Content $cfg -Raw | ConvertFrom-Json).output)) { 'DONE' }
                 else { 'PENDING' }
        "  {0}  {1,-9}  {2}" -f $y, $state, $cfg
    }
    "`nListOnly: no converts run." | Tee-Object -FilePath $Summary -Append
    exit 0
}

foreach ($y in $yearList) {
    $cfg = Join-Path $Fy3Dir "fy3$($Sat.ToLower())_mwri_$y.json"
    if (-not (Test-Path $cfg)) {
        "  $y  SKIP  no preset at $cfg" | Tee-Object -FilePath $Summary -Append
        $script:skip++
        continue
    }
    $out = (Get-Content $cfg -Raw | ConvertFrom-Json).output
    if ((Test-Path $out) -and -not $Force) {
        "  $y  SKIP  store already exists: $out" | Tee-Object -FilePath $Summary -Append
        $script:skip++
        continue
    }

    "  $y  RUN   $out" | Tee-Object -FilePath $Summary -Append
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $log = Join-Path $LogDir "fy3$($Sat.ToLower())_$y.log"
    $res = & pwsh -NoProfile -File (Join-Path $PresetDir 'run_convert.ps1') -Config $cfg *>&1 |
        Tee-Object -FilePath $log
    $sw.Stop()

    $peak = ($res | Select-String 'PEAK_RSS_MB=(\d+\.?\d*)' | Select-Object -Last 1)
    $peakMb = if ($peak) { [double]$peak.Matches[0].Groups[1].Value } else { -1 }
    $code = $res | Select-String 'exit code\s*:\s*(-?\d+)' | Select-Object -Last 1
    $rc = if ($code) { [int]$code.Matches[0].Groups[1].Value } else { -1 }

    $verdict = if ($rc -eq 0) { 'OK  ' } else { 'FAIL' }
    if ($rc -eq 0) { $script:ok++ } else { $script:fail++ }
    "  $y  $verdict  rc=$rc  peak=$([math]::Round($peakMb))MB  $([math]::Round($sw.Elapsed.TotalMinutes,1)) min" |
        Tee-Object -FilePath $Summary -Append
}

"`nDONE  ok=$($script:ok)  skip=$($script:skip)  fail=$($script:fail)  $(Get-Date -Format 'HH:mm:ss')" |
    Tee-Object -FilePath $Summary -Append
if ($script:fail -gt 0) { exit 1 }
exit 0
