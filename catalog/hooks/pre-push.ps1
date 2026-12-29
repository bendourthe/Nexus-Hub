<#
.SYNOPSIS
    PowerShell parity for the pre-push git hook (catalog/hooks/pre-push).

.DESCRIPTION
    Refuses a push that would add an oversized file to the remote. Reads git's
    pre-push lines from stdin (local ref, local sha, remote ref, remote sha) and
    checks only the objects the push would ADD: what the pushed refs reach and the
    destination does not have. Before refusing, the destination is asked for its
    refs, so content it already holds passes.

    NEXUS_PUSH_MAX_BLOB_BYTES  per-file limit in bytes (default 10485760, 10 MiB)
    NEXUS_PUSH_ALLOW_LARGE=1   push anyway; the large files are still listed

    Exit 1 refuses the push. Every internal error warns and exits 0 (fails open).
    In a Git LFS repository it then runs `git lfs pre-push`, whose failure also
    refuses the push.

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

# Keep the ids (first word of each line) that exist in this repository.
function Select-NexusPresent {
    param([string[]]$Line)
    $shas = @($Line | ForEach-Object { ($_ -split "\s+")[0] } | Where-Object { $_ -and $_.Trim('0') })
    if ($shas.Count -eq 0) { return }
    $shas | & git cat-file "--batch-check=%(objectname) %(objecttype)" 2>$null |
        Where-Object { $_ -notmatch ' missing$' } | ForEach-Object { $_.Split(' ')[0] }
}

# Ask the destination, once per push, what it advertises. Only that says what it has:
# local tracking refs can describe another URL or a branch it no longer holds.
function Request-NexusDestination {
    if ($null -eq $script:Listed) {
        $prompt = $env:GIT_TERMINAL_PROMPT
        $env:GIT_TERMINAL_PROMPT = "0"
        $tips = @(& git ls-remote $script:Url 2>$null)
        $script:Listed = $LASTEXITCODE -eq 0
        $env:GIT_TERMINAL_PROMPT = $prompt
        if ($script:Listed) { $script:Known = @(Select-NexusPresent -Line $tips) }
    }
    return $script:Listed
}

# rev-list skips only what the boundary commits hold, so a revert, a cherry-pick or a
# tag-only release would be refused for content the destination already has. Before
# refusing, drop every id the history of its commits contains.
function Select-AbsentFromRemote {
    param([string[]]$Id, [string[]]$Old)
    $present = @(@($script:Known) + @(Select-NexusPresent -Line $Old))
    if ($present.Count -eq 0) { return $Id }
    $wanted = New-Object System.Collections.Generic.HashSet[string]
    foreach ($item in $Id) { [void]$wanted.Add($item) }
    # --missing: a partial clone must not download its history to answer this.
    $present | & git rev-list --objects --missing=allow-any --stdin 2>$null | ForEach-Object { [void]$wanted.Remove($_.Split(' ')[0]) }
    if ($LASTEXITCODE -ne 0) { throw "git rev-list failed" }
    return @($Id | Where-Object { $wanted.Contains($_) })
}

# Return "<id><TAB><size><TAB><path>" for every oversized object one ref update reaches
# beyond the commits the destination says it has.
function Get-OversizedObject {
    param([string]$New, [string]$Old, [long]$MaxBytes)
    $null = & git cat-file -e $New 2>$null
    if ($LASTEXITCODE -ne 0) { throw "unknown object" } # --missing would pass over it silently
    # The new tip, minus the destination's commits that exist here. Sent on stdin,
    # because a remote can advertise more refs than fit in one command line.
    $have = @(@($script:Known) + @(Select-NexusPresent -Line $Old))
    $revs = @($New) + @($have | ForEach-Object { "^$_" })

    # --missing=print: a partial clone's absent objects come out as "?<id>", never fetched.
    $objects = @($revs | & git rev-list --objects --missing=print --stdin 2>$null)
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
    $raw = @($revs | & git -c core.quotePath=false log --root -m -r --raw --no-abbrev --no-renames --no-show-signature "--format=" --stdin 2>$null)
    if ($LASTEXITCODE -ne 0) { $raw = @() }
    $found = @{}
    foreach ($entry in $raw) {
        if (-not $entry.StartsWith(":")) { continue }
        $tab = $entry.IndexOf("`t")
        if ($tab -lt 0) { continue }
        $field = $entry.Substring(0, $tab).Split([char[]]' ', [System.StringSplitOptions]::RemoveEmptyEntries)
        if ($field.Count -lt 4 -or -not $size.ContainsKey($field[3])) { continue }
        "{0}`t{1}`t{2}" -f $field[3], $size[$field[3]], $entry.Substring($tab + 1)
        $found[$field[3]] = $true
    }
    foreach ($id in $order) {
        if ($found.ContainsKey($id)) { continue }
        $name = if ($fallback[$id]) { $fallback[$id] } else { "(object $id)" }
        "{0}`t{1}`t{2}" -f $id, $size[$id], $name
    }
}

function Invoke-PushSizeGuard {
    param([string]$Payload)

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

    $allowed = $env:NEXUS_PUSH_ALLOW_LARGE -ceq "1"
    $candidates = New-Object System.Collections.Generic.List[string]
    $olds = New-Object System.Collections.Generic.List[string]
    foreach ($line in $payload.Split("`n")) {
        $line = $line.TrimEnd("`r")
        if (-not $line) { continue }
        $field = $line.Split([char[]]" `t", [System.StringSplitOptions]::RemoveEmptyEntries)
        $idPattern = '^([0-9a-f]{40}|[0-9a-f]{64})\z'
        # The local ref may contain spaces (`:/commit message`, `HEAD@{1 day ago}`),
        # so the three fields after it are read from the end of the line.
        $count = $field.Count
        $newSha = ""; $remoteRef = ""; $oldSha = ""
        if ($count -ge 4) { $newSha = $field[$count - 3]; $remoteRef = $field[$count - 2]; $oldSha = $field[$count - 1] }
        if ($newSha -cnotmatch $idPattern -or $oldSha -cnotmatch $idPattern) {
            Write-NexusMessage "WARNING: size check skipped for an unreadable ref update; push allowed for it."
            continue
        }
        if (-not $newSha.Trim('0')) { continue } # a deletion adds nothing
        # A new ref, or a remote commit we lack, gives no starting point: ask what the
        # destination does have, so only the new part of the history is read.
        if (-not $allowed -and (-not $oldSha.Trim('0') -or -not (Select-NexusPresent -Line $oldSha))) {
            $null = Request-NexusDestination
        }
        try {
            $found = @(Get-OversizedObject -New $newSha -Old $oldSha -MaxBytes $maxBytes)
        } catch {
            Write-NexusMessage "WARNING: size check skipped for $(ConvertTo-NexusVisible $remoteRef) because git could not list its objects; push allowed for it."
            continue
        }
        foreach ($item in $found) { $candidates.Add($item) }
        if ($found.Count -gt 0) { $olds.Add($oldSha) }
    }

    if ($candidates.Count -eq 0) { return 0 }
    # A push the user has already allowed needs no round trip to the destination.
    if (-not $allowed) {
        $ids = @($candidates | ForEach-Object { $_.Split("`t")[0] } | Select-Object -Unique)
        # The candidates are known to be large: if the question cannot be answered, keep them.
        try {
            if (-not (Request-NexusDestination)) { throw "git ls-remote failed" }
            $absent = @(Select-AbsentFromRemote -Id $ids -Old $olds.ToArray())
        } catch {
            Write-NexusMessage "WARNING: could not confirm what the destination already has; treating these files as new."
            $absent = $ids
        }
        $candidates = @($candidates | Where-Object { $absent -ccontains $_.Split("`t")[0] })
    }
    $offenders = New-Object System.Collections.Generic.List[string]
    $seen = New-Object System.Collections.Generic.HashSet[string] ([System.StringComparer]::Ordinal)
    foreach ($item in $candidates) {
        $listed = $item.Substring($item.IndexOf("`t") + 1)
        if ($seen.Add($listed)) { $offenders.Add($listed) }
    }
    if ($offenders.Count -eq 0) { return 0 }
    $limit = "$(Format-NexusSize $maxBytes) ($maxBytes bytes)"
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

# True when Git LFS has worked in this repository or a pushed commit asks for it.
function Test-NexusUsesLfs {
    param([string[]]$Lines)
    $common = & git rev-parse --git-common-dir 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $common) { return $false }
    if (Test-Path -LiteralPath (Join-Path $common "lfs") -PathType Container) { return $true }
    foreach ($line in $Lines) {
        $field = $line.Split([char[]]" `t", [System.StringSplitOptions]::RemoveEmptyEntries)
        if ($field.Count -lt 4) { continue }
        $tip = $field[$field.Count - 3]
        if (-not $tip.Trim('0')) { continue }
        $null = & git grep -q -e 'filter=lfs' $tip -- ':(glob)**/.gitattributes' 2>$null
        if ($LASTEXITCODE -eq 0) { return $true }
    }
    return $false
}

$hookArgs = $args
$script:Url = if ($args.Count -ge 2) { [string]$args[1] } else { "" }
$script:Listed = $null # not asked yet
$script:Known = @()
$utf8 = New-Object System.Text.UTF8Encoding($false)
# git prints paths as raw UTF-8; Windows PowerShell would otherwise use the console code page.
try { [Console]::OutputEncoding = $utf8 } catch { Write-Verbose "console encoding unchanged" }
$OutputEncoding = $utf8

$payload = ""
try {
    $reader = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), $utf8)
    $payload = $reader.ReadToEnd()
} catch {
    Write-NexusMessage "WARNING: size check skipped after an internal error; push allowed."
}

# A hook defect must never block a push: only a refusal or a failed LFS upload does.
$savedReplace = $env:GIT_NO_REPLACE_OBJECTS
$savedLazy = $env:GIT_NO_LAZY_FETCH
try {
    # For the size check only: git-lfs below may need to fetch.
    $env:GIT_NO_REPLACE_OBJECTS = "1"
    $env:GIT_NO_LAZY_FETCH = "1"
    $result = Invoke-PushSizeGuard -Payload $payload
} catch {
    Write-NexusMessage "WARNING: size check skipped after an internal error; push allowed."
    $result = 0
} finally {
    $env:GIT_NO_REPLACE_OBJECTS = $savedReplace
    $env:GIT_NO_LAZY_FETCH = $savedLazy
}
if ([int]$result -ne 0) { exit [int]$result }

# A repository has one pre-push hook, so this one also runs Git LFS's: with this hook
# already present, git-lfs cannot install its own and would upload nothing.
$lines = @($payload.Split("`n") | ForEach-Object { $_.TrimEnd("`r") } | Where-Object { $_ })
if ($lines.Count -eq 0 -or -not (Get-Command git -ErrorAction SilentlyContinue)) { exit 0 }
if (-not (Test-NexusUsesLfs -Lines $lines)) { exit 0 }
if (-not (Get-Command git-lfs -ErrorAction SilentlyContinue)) {
    Write-NexusMessage "WARNING: this repository uses Git LFS but git-lfs was not found, so no LFS content was uploaded."
    exit 0
}
$lines | & git lfs pre-push @hookArgs | Out-Host
exit $LASTEXITCODE
