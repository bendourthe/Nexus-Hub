<#
.SYNOPSIS
    PowerShell parity for the pre-push git hook (catalog/hooks/pre-push).

.DESCRIPTION
    Refuses a push that would add an oversized file to the remote. Reads git's
    pre-push lines from stdin (local ref, local sha, remote ref, remote sha) and
    checks only the objects the push would ADD: what the pushed refs reach and
    neither the remote ref nor any remote-tracking ref already has.

    NEXUS_PUSH_MAX_BLOB_BYTES  per-file limit in bytes (default 10485760, 10 MiB)
    NEXUS_PUSH_ALLOW_LARGE=1   push anyway; the large files are still listed

    Exit 1 refuses the push. Every internal error warns and exits 0 (fails open).

.NOTES
    Git for Windows runs the extensionless pre-push through its bundled sh and never
    runs a .ps1 by itself, so the installers install the bash file. Use this one from
    a hook that calls PowerShell (a hook manager, or a custom .git/hooks/pre-push):
    exec powershell -NoProfile -ExecutionPolicy Bypass -File <path>/pre-push.ps1 "$@"

    Not a security boundary: git push --no-verify skips it.
#>

# Native git writes to stderr on ordinary failures; exit codes are checked instead.
$ErrorActionPreference = "Continue"

$script:DefaultMaxBytes = [long]10485760

# Nexus-Hub source label; echoed values cannot forge a new tagged line.
$script:NexusTag = "[Nexus-Hub: pre-push]"
function ConvertTo-NexusVisible {
    param([string]$Value)
    $sb = New-Object System.Text.StringBuilder
    foreach ($ch in "$Value".ToCharArray()) {
        $code = [int]$ch
        if ($code -eq 9) { [void]$sb.Append('\t') }
        elseif ($code -eq 10) { [void]$sb.Append('\n') }
        elseif ($code -eq 13) { [void]$sb.Append('\r') }
        elseif ($code -lt 32 -or $code -eq 127) { [void]$sb.Append(('\x{0:x2}' -f $code)) }
        else { [void]$sb.Append($ch) }
    }
    return $sb.ToString()
}
function Write-NexusMessage {
    param([string]$Message)
    [Console]::Error.WriteLine("$script:NexusTag $Message")
}

function Format-NexusSize {
    param([long]$Bytes)
    if ($Bytes -ge 1048576) { $unit = "MiB"; $divisor = [long]1048576 }
    elseif ($Bytes -ge 1024) { $unit = "KiB"; $divisor = [long]1024 }
    else { return "$Bytes bytes" }
    $tenths = [long][math]::Floor(($Bytes * 10) / $divisor)
    return "{0}.{1} {2}" -f [long][math]::Floor($tenths / 10), ($tenths % 10), $unit
}

# Return "<size><TAB><path>" for every oversized object one ref update would add.
function Get-OversizedObject {
    param([string]$New, [string]$Old, [long]$MaxBytes)
    $revs = @($New, "--not")
    # A remote sha we do not have locally (the remote moved) is left out, not fatal.
    if ($Old.Trim('0')) {
        $null = & git cat-file -e $Old 2>$null
        if ($LASTEXITCODE -eq 0) { $revs += $Old }
    }
    $revs += "--remotes"

    $objects = @(& git rev-list --objects @revs "--" 2>$null)
    if ($LASTEXITCODE -ne 0) { throw "git rev-list failed" }
    if ($objects.Count -eq 0) { return }
    $listing = @($objects | & git cat-file "--batch-check=%(objecttype) %(objectname) %(objectsize) %(rest)" 2>$null)
    if ($LASTEXITCODE -ne 0) { throw "git cat-file failed" }

    $order = New-Object System.Collections.Generic.List[string]
    $size = @{}
    $fallback = @{}
    foreach ($entry in $listing) {
        $field = $entry.Split([char[]]' ', 4)
        if ($field.Count -lt 3 -or $field[0] -ne "blob" -or [long]$field[2] -le $MaxBytes) { continue }
        $order.Add($field[1])
        $size[$field[1]] = $field[2]
        $fallback[$field[1]] = if ($field.Count -eq 4) { $field[3] } else { "" }
    }
    if ($order.Count -eq 0) { return }

    # rev-list names one path per object; the raw log names every path it is added at.
    $raw = @(& git -c core.quotePath=false log --root -m -r --raw --no-abbrev --no-renames --no-show-signature "--format=" @revs "--" 2>$null)
    if ($LASTEXITCODE -ne 0) { $raw = @() }
    $found = @{}
    foreach ($entry in $raw) {
        if (-not $entry.StartsWith(":")) { continue }
        $tab = $entry.IndexOf("`t")
        if ($tab -lt 0) { continue }
        $field = $entry.Substring(0, $tab).Split([char[]]' ', [System.StringSplitOptions]::RemoveEmptyEntries)
        if ($field.Count -lt 4 -or -not $size.ContainsKey($field[3])) { continue }
        "{0}`t{1}" -f $size[$field[3]], $entry.Substring($tab + 1)
        $found[$field[3]] = $true
    }
    foreach ($id in $order) {
        if ($found.ContainsKey($id)) { continue }
        $name = if ($fallback[$id]) { $fallback[$id] } else { "(object $id)" }
        "{0}`t{1}" -f $size[$id], $name
    }
}

function Invoke-PushSizeGuard {
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    # git prints paths as raw UTF-8; Windows PowerShell would otherwise use the console code page.
    try { [Console]::OutputEncoding = $utf8 } catch { Write-Verbose "console encoding unchanged" }
    $script:OutputEncoding = $utf8
    $env:GIT_NO_REPLACE_OBJECTS = "1"

    $maxBytes = $script:DefaultMaxBytes
    $configured = $env:NEXUS_PUSH_MAX_BLOB_BYTES
    if ($configured) {
        if ($configured -match '^[0-9]{1,15}\z' -and [long]$configured -gt 0) { $maxBytes = [long]$configured }
        else { Write-NexusMessage "WARNING: NEXUS_PUSH_MAX_BLOB_BYTES is not a positive whole number of bytes; using $script:DefaultMaxBytes." }
    }

    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        Write-NexusMessage "WARNING: size check skipped because git was not found; push allowed."
        return 0
    }

    $reader = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), $utf8)
    $payload = $reader.ReadToEnd()

    $offenders = New-Object System.Collections.Generic.List[string]
    $seen = New-Object System.Collections.Generic.HashSet[string] ([System.StringComparer]::Ordinal)
    foreach ($line in $payload.Split("`n")) {
        $line = $line.TrimEnd("`r")
        if (-not $line) { continue }
        $field = $line.Split([char[]]" `t", [System.StringSplitOptions]::RemoveEmptyEntries)
        $idPattern = '^([0-9a-f]{40}|[0-9a-f]{64})\z'
        if ($field.Count -ne 4 -or $field[1] -cnotmatch $idPattern -or $field[3] -cnotmatch $idPattern) {
            Write-NexusMessage "WARNING: size check skipped for an unreadable ref update; push allowed for it."
            continue
        }
        if (-not $field[1].Trim('0')) { continue } # a deletion adds nothing
        try {
            $found = @(Get-OversizedObject -New $field[1] -Old $field[3] -MaxBytes $maxBytes)
        } catch {
            Write-NexusMessage "WARNING: size check skipped for $(ConvertTo-NexusVisible $field[2]) because git could not list its objects; push allowed for it."
            continue
        }
        foreach ($item in $found) { if ($seen.Add($item)) { $offenders.Add($item) } }
    }

    if ($offenders.Count -eq 0) { return 0 }
    $limit = "$(Format-NexusSize $maxBytes) ($maxBytes bytes)"
    $allowed = $env:NEXUS_PUSH_ALLOW_LARGE -ceq "1"
    if ($allowed) { Write-NexusMessage "NEXUS_PUSH_ALLOW_LARGE=1: allowing files larger than the $limit per-file limit:" }
    else { Write-NexusMessage "Push refused: files larger than the $limit per-file limit:" }
    foreach ($item in $offenders) {
        $part = $item.Split([char[]]"`t", 2)
        Write-NexusMessage "  $(ConvertTo-NexusVisible $part[1])  $(Format-NexusSize ([long]$part[0])) ($($part[0]) bytes)"
    }
    if ($allowed) { return 0 }

    Write-NexusMessage "Nothing was pushed. Remove each file from every commit in the push; deleting it in a later commit still pushes it."
    Write-NexusMessage "If the file belongs in the repository, set NEXUS_PUSH_ALLOW_LARGE=1 for one push, or raise the limit with NEXUS_PUSH_MAX_BLOB_BYTES=<bytes>."
    return 1
}

# A hook defect must never block a push: only the deliberate refusal exits non-zero.
try {
    $result = Invoke-PushSizeGuard
    exit [int]$result
} catch {
    Write-NexusMessage "WARNING: size check skipped after an internal error; push allowed."
    exit 0
}
