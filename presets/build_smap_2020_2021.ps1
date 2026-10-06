# Rebuild the two shape 2 years that did not complete.
#
# 2017, 2018 and 2019 are already built and correct (exit 0,
# hash_scope=read_members). 2020 was killed mid-hash: one truncated
# source file (2020.01.04, 186 MB of 667 MB) downgraded the whole year
# to whole_file hashing -- 241.51 GB, 12 h. 2021 never started.
#
# SPEC-convert.md rev R excludes unreadable files from the hash walk and
# records them in `unreadable_files`, so 2020 should now take ~11 min.
#
# Sequential, one at a time: a full SMAP year peaks at 24-28 GB RSS on
# this 31.9 GB box.

$ErrorActionPreference = 'Stop'
$years = @(2020, 2021)
$logDir = 'F:\DATA\zarr'
$summary = @()

foreach ($y in $years) {
    $cfg  = "presets\convert\smap\smap_spl3smpe_$y.json"
    $log  = "$logDir\smap_$y`_convert.log"
    $out  = "F:\DATA\zarr\smap_spl3smpe_$y.zarr"

    Write-Host "=== $y : starting $(Get-Date -Format 'HH:mm:ss') ==="
    if (Test-Path $out) { Remove-Item $out -Recurse -Force }
    if (Test-Path $log) { Remove-Item $log -Force }

    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    pwsh -NoProfile -File presets\run_convert.ps1 -Config $cfg *>&1 |
        Tee-Object -FilePath $log | Out-Null
    $code = $LASTEXITCODE
    $sw.Stop()

    $peak = (Select-String -Path $log -Pattern 'PEAK_RSS_MB=(\d+)' |
             Select-Object -Last 1).Matches.Groups[1].Value
    $scope = $null; $t = $null; $unread = 0
    if (Test-Path "$out\.q4r\source.json") {
        $j = Get-Content "$out\.q4r\source.json" -Raw | ConvertFrom-Json
        $scope = $j.hash_scope
        $t     = $j.n_timesteps
        $unread = @($j.unreadable_files).Count
    }
    $summary += [pscustomobject]@{
        year = $y; exit = $code; seconds = [int]$sw.Elapsed.TotalSeconds
        peak_mb = $peak; scope = $scope; timesteps = $t; unreadable = $unread
    }
    Write-Host "=== $y : exit=$code  $([int]$sw.Elapsed.TotalSeconds)s  peak=$peak  scope=$scope  T=$t  unreadable=$unread ==="
}

Write-Host ''
Write-Host 'YEAR EXIT  SECONDS  PEAK_MB  SCOPE          TIMESTEPS  UNREADABLE'
$summary | Format-Table -AutoSize
$summary | Export-Csv "$logDir\smap_2020_2021_summary.csv" -NoTypeInformation
Write-Host "summary -> $logDir\smap_2020_2021_summary.csv"
