# Copies the SMAP QA stores to F: before the raw is retired.
# Per ADR-0047, these stores are the sole copy once F:\DATA\smap is
# deleted. This makes an independent second copy on a different volume
# first. Re-runnable: robocopy /MIR syncs an existing destination.
$src = "D:\1_Sources\next_qa4raster\tasks\_task131_stores"
$dst = "F:\DATA\smap_qa_stores"
New-Item -ItemType Directory -Force -Path $dst | Out-Null
# /MIR mirror, /R:2 retry twice, exclude the .zarr rebuild duplicate's
# nothing special; copy everything then prune via /MIR.
robocopy $src $dst /MIR /R:2 /W:1 /NFL /NDL /NP /NJH /NJS
$rc = $LASTEXITCODE
Write-Output "robocopy exit: $rc  (0-7 = success, >=8 = failure)"
# Robocopy exit codes 0-7 are success; 1 = files copied. Verify size.
$srcSize = (Get-ChildItem $src -Recurse -File | Measure-Object Length -Sum).Sum
$dstSize = (Get-ChildItem $dst -Recurse -File | Measure-Object Length -Sum).Sum
Write-Output ("src: {0:N2} GiB" -f ($srcSize/1GB))
Write-Output ("dst: {0:N2} GiB" -f ($dstSize/1GB))
if ([math]::Abs($srcSize - $dstSize) -lt 1MB) { Write-Output "MATCH" } else { Write-Output "MISMATCH" }
