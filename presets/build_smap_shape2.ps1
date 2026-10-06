# Build the shape 2 SMAP year stores, one at a time.
#
# Sequential and single-job on purpose: a full SMAP year peaks at
# 23.8 GB RSS on this 31.9 GB box and drove free physical memory to
# 566 MB during the read. Two at once does not fit. With rev Q the
# provenance step is ~43 s instead of 5 562 s, so a year is now bounded
# by the read (485 s) and the write (117 s) rather than by hashing.
#
# Every year is rebuilt, including 2017 and 2018, so all five stores
# carry the same hash_scope. Leaving the first two on the pre-rev-Q
# whole-file schema would mean the campaign's shape 2 slices rest on
# two different provenance guarantees. The data is unchanged.

$ErrorActionPreference = 'Stop'
$years = @(2017, 2018, 2019, 2020, 2021)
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
    $scope = $null
    if (Test-Path "$out\.q4r\source.json") {
        $scope = (Get-Content "$out\.q4r\source.json" -Raw | ConvertFrom-Json).hash_scope
    }
    $t = (Get-Content "$out\.q4r\source.json" -Raw -ErrorAction SilentlyContinue |
          ConvertFrom-Json -ErrorAction SilentlyContinue).n_timesteps

    $summary += [pscustomobject]@{
        year = $y; exit = $code; seconds = [int]$sw.Elapsed.TotalSeconds
        peak_mb = $peak; scope = $scope; timesteps = $t
    }
    Write-Host "=== $y : exit=$code  $([int]$sw.Elapsed.TotalSeconds)s  peak=$peak  scope=$scope  T=$t ==="
}

Write-Host ''
Write-Host 'YEAR EXIT  SECONDS  PEAK_MB  SCOPE          TIMESTEPS'
$summary | Format-Table -AutoSize
$summary | Export-Csv "$logDir\smap_shape2_summary.csv" -NoTypeInformation
Write-Host "summary -> $logDir\smap_shape2_summary.csv"
