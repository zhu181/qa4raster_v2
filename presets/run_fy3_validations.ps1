<#
    Run the per-year FY-3 x ISMN validations that have a converted store.

    Task 86 / 88. Skips any year whose convert store does not exist, so
    the same driver works partway through a campaign: run it, convert the
    missing years, run it again.

    The result zarr is never overwritten by the kernel
    (src/next_qa4raster/pipeline/run_validation.py: the output must not
    already exist), so a store from a superseded run is deleted here
    rather than left to make every later invocation fail. --keep stops
    that, which is what you want when re-running a year whose reference
    has not changed and you only want the exit status.
#>
[CmdletBinding()]
param(
    [string]$Sats = 'b,c,d',
    [switch]$Keep,
    [switch]$ListOnly
)

$ErrorActionPreference = 'Continue'
$CfgDir = Join-Path $PSScriptRoot 'validate/fy3_years'
$Results = 'F:/DATA/zarr/results'

foreach ($s in ($Sats -split ',' | ForEach-Object { $_.Trim().ToLower() } | Where-Object { $_ })) {
    Get-ChildItem $CfgDir -Filter "fy3${s}_ismn_*.json" | Sort-Object Name | ForEach-Object {
        $cfg = $_
        $j = Get-Content $cfg.FullName -Raw | ConvertFrom-Json
        $store = $j.comparisons[0].dataset_zarr -replace '/', '\'
        $out = $j.output -replace '/', '\'
        if (-not (Test-Path $store)) { "  $($cfg.BaseName)  SKIP  no convert store: $store"; return }
        if (Test-Path $out) {
            if ($Keep) { "  $($cfg.BaseName)  SKIP  result exists (--Keep)"; return }
            Remove-Item $out -Recurse -Force
        }
        if ($ListOnly) { "  $($cfg.BaseName)  PENDING"; return }
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $r = & pwsh -NoProfile -File (Join-Path $PSScriptRoot 'run_validate.ps1') -Config $cfg.FullName *>&1
        $sw.Stop()
        $line = $r | Select-String 'complete: (\d+)/(\d+) pixels fully scorable' | Select-Object -Last 1
        if ($line -and $line.Line -match 'complete: (\d+)/(\d+) pixels fully scorable') {
            "  {0,-22} scorable {1,5}/{2,-5} {3,6:N1}s" -f $cfg.BaseName, $Matches[1], $Matches[2], $sw.Elapsed.TotalSeconds
        } else {
            "  {0,-22} FAILED: {1}" -f $cfg.BaseName, (($r | Select-Object -Last 2) -join ' | ')
        }
    }
}
