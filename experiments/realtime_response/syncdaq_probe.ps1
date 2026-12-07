[CmdletBinding()]
param(
    [string]$Path = 'D:\data',
    [ValidateRange(1,60)][int]$Seconds = 8,
    [switch]$SegmentHeaders
)

$ErrorActionPreference = 'Stop'
$name = Get-Process -Name 'SyncDAQ' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($name -and $name.Path) {
    $v = (Get-Item -LiteralPath $name.Path).VersionInfo.FileVersion
    Write-Host "SyncDAQ PID=$($name.Id) version=$v"
}
$target = Get-Item -LiteralPath $Path
if ($target.PSIsContainer -and $SegmentHeaders) {
    throw 'Use -SegmentHeaders only with one explicitly selected .tdms file.'
}
if (!$target.PSIsContainer -and $target.Extension -ne '.tdms') { throw 'Expected a TDMS file.' }

$cursor = [long]0
$segments = [long]0
$rawSegments = [long]0
for ($i = 0; $i -lt $Seconds; $i++) {
    $items = @(
        if ($target.PSIsContainer) {
            Get-ChildItem -LiteralPath $target.FullName -Filter '*.tdms' -File |
                Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 3
        } else {
            Get-Item -LiteralPath $target.FullName
        }
    )
    if (!$items.Count) { Write-Host 'No TDMS files at this directory level.' }
    foreach ($f in $items) {
        $state = 'metadata_only'
        if ($SegmentHeaders) {
            $stream = $null
            try {
                $stream = [IO.File]::Open($f.FullName,[IO.FileMode]::Open,[IO.FileAccess]::Read,
                    ([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete))
                $limit = $stream.Length
                if ($cursor -gt $limit) { throw 'File shrank. Stop the probe and select the new file.' }
                $r = [IO.BinaryReader]::new($stream)
                # Walk only lead-ins, seeking over data. Cap the per-poll work on long recordings.
                $state = 'waiting_for_complete_segment'
                for ($j = 0; $j -lt 1000 -and $cursor + 28 -le $limit; $j++) {
                    $stream.Position = $cursor
                    if ([Text.Encoding]::ASCII.GetString($r.ReadBytes(4)) -ne 'TDSm') { throw "Bad TDMS tag at $cursor" }
                    $toc = $r.ReadUInt32()
                    $version = $r.ReadUInt32()
                    if ($version -notin 4712,4713 -or ($toc -band 64)) { throw 'Unsupported TDMS header for this probe.' }
                    $next = $r.ReadUInt64()
                    $metadata = $r.ReadUInt64()
                    if ($next -eq [UInt64]::MaxValue -or $next -gt ($limit - $cursor - 28)) { break }
                    if ($metadata -gt $next) { throw "Invalid TDMS size at $cursor" }
                    $end = $cursor + 28 + [long]$next
                    if ($end + 28 -gt $limit) { break }
                    $stream.Position = $end
                    if ([Text.Encoding]::ASCII.GetString($r.ReadBytes(4)) -ne 'TDSm') { throw "Bad next TDMS tag at $end" }
                    $cursor = $end
                    $segments++
                    if (($toc -band 8) -and $next -gt $metadata) { $rawSegments++ }
                    $state = 'complete_headers_visible'
                }
            } catch [IO.IOException] {
                $state = "shared_read_failed: $($_.Exception.Message)"
            } finally {
                if ($stream) { $stream.Dispose() }
            }
        }
        [pscustomobject]@{
            ObservedUtc = [DateTime]::UtcNow.ToString('o')
            File = $f.FullName
            Bytes = $f.Length
            LastWriteUtc = $f.LastWriteTimeUtc.ToString('o')
            State = $state
            ProvenDataSegments = $rawSegments
            ProvenOffset = $cursor
        } | ConvertTo-Json -Compress
    }
    if ($i + 1 -lt $Seconds) { Start-Sleep -Seconds 1 }
}
