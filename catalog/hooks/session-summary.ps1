<#
.SYNOPSIS
    PowerShell parity for session-summary.sh.

.DESCRIPTION
    Stop / PreCompact / SessionEnd hook for Nexus-Hub. Two jobs:
      1. Append a one-line entry to $HOME/.claude/session-log.md (mirrors .sh).
      2. Write a compact, project-scoped context digest at
         `.nexus/context/last-session.md` so the next SessionStart can read it.

    On PreCompact only (v4.16.3) the digest also leads with the last request, open tasks
    and unresolved errors through _digest_tiers.py, with the .sh sibling's fail-closed rules.

    The digest is the local-only reverse-engineered subset of ECC's
    memory-persistence pattern (legacy migration source: docs/archive/v2/v2.3/plans/adoption-ecc-cybersec-skills.md
    T007). No network calls; reads/writes are local only.

.NOTES
    Runtime controls (all optional):
      $env:NEXUS_DISABLED_HOOKS = 'session-summary'  skip both jobs
      $env:NEXUS_HOOK_PROFILE   = 'minimal'           skip both jobs
      $env:NEXUS_SESSION_DIGEST = 'off'               skip digest write only
      $env:NEXUS_SESSION_DIGEST_PATH = '<path>'       override digest path (project-relative)
#>

$ErrorActionPreference = "Continue"

$hookName = "session-summary"
$disabled = $env:NEXUS_DISABLED_HOOKS
if ($disabled -and $disabled.Split(',') -contains $hookName) { exit 0 }
if ($env:NEXUS_HOOK_PROFILE -eq "minimal") { exit 0 }

$logFile = Join-Path $HOME ".claude\session-log.md"

# --- Ensure log file exists with headers ---
if (-not (Test-Path $logFile)) {
    $logDir = Split-Path $logFile -Parent
    if (-not (Test-Path $logDir)) {
        New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    }
    @(
        "# Claude Code Session Log",
        "",
        "| Date | Project | Duration | Files Changed |",
        "|------|---------|----------|---------------|"
    ) | Out-File -FilePath $logFile -Encoding utf8
}

# --- Gather data ---
# NEXUS_SESSION_DIGEST_NOW fixes the Generated: timestamp (tests only).
$timestamp = if ($env:NEXUS_SESSION_DIGEST_NOW) { $env:NEXUS_SESSION_DIGEST_NOW } else { Get-Date -Format "yyyy-MM-dd HH:mm" }
$projectRoot = (Get-Location).Path
try {
    $gitTop = (git rev-parse --show-toplevel 2>$null)
    if ($LASTEXITCODE -eq 0 -and $gitTop) { $projectRoot = $gitTop }
} catch {}
$projectName = Split-Path $projectRoot -Leaf

# Try to read duration from stdin JSON.
$duration = "N/A"
try {
    # Hook payloads are UTF-8 whatever the console code page is (WN-37): decode the raw
    # handle and reply through UTF-8 writers rather than calling SetConsoleCP.
    $hookUtf8 = New-Object System.Text.UTF8Encoding($false)
    $stdin = (New-Object System.IO.StreamReader([Console]::OpenStandardInput(), $hookUtf8, $true)).ReadToEnd()
    # Windows PowerShell 5.1 without a console drains the raw handle into [Console]::In.
    if (-not $stdin) { $stdin = [Console]::In.ReadToEnd() }
    $utf8Writer = New-Object System.IO.StreamWriter([Console]::OpenStandardOutput(), $hookUtf8); $utf8Writer.AutoFlush = $true; [Console]::SetOut($utf8Writer)
    $utf8Writer = New-Object System.IO.StreamWriter([Console]::OpenStandardError(), $hookUtf8); $utf8Writer.AutoFlush = $true; [Console]::SetError($utf8Writer)
    if ($stdin) {
        $payload = $stdin | ConvertFrom-Json -ErrorAction Stop
        $parsed = $null
        if ($payload.PSObject.Properties.Name -contains 'session_duration') { $parsed = $payload.session_duration }
        elseif ($payload.PSObject.Properties.Name -contains 'duration') { $parsed = $payload.duration }
        if ($parsed) {
            $duration = "$parsed" -replace '[\r\n|]', ' '
            if ($duration.Length -gt 64) {
                $end = if ([char]::IsHighSurrogate($duration[63])) { 63 } else { 64 }
                $duration = $duration.Substring(0, $end)
            }
        }
    }
} catch {}

# --- Session end: waiting git approvals end with the session (v4.17.4) ---
# Early, because the host gives SessionEnd little time. Fails open and silent; the helper
# acts only on a SessionEnd payload (this hook also runs on Stop and PreCompact).
$guardHome = if ($env:HOME) { $env:HOME } else { $env:USERPROFILE }
$runsDir = if ($env:NEXUS_HUB_RUNS_DIR) { $env:NEXUS_HUB_RUNS_DIR } else { Join-Path $guardHome '.nexus-hub/runs' }
$guardHelper = Join-Path $guardHome '.nexus-hub/scripts/git_guard_grant.py'
if ($stdin -and $stdin.Contains('"SessionEnd"') -and (Test-Path -LiteralPath (Join-Path $runsDir 'git-grants')) -and
    (Test-Path -LiteralPath $guardHelper -PathType Leaf)) {
    foreach ($name in @("python3", "python")) {
        try {
            $info = New-Object System.Diagnostics.ProcessStartInfo
            $info.FileName = $name
            $info.Arguments = '-B "' + $guardHelper + '" forget --hook'
            $info.UseShellExecute = $false
            $info.CreateNoWindow = $true
            $info.RedirectStandardInput = $true
            $info.RedirectStandardOutput = $true
            $info.RedirectStandardError = $true
            $proc = [System.Diagnostics.Process]::Start($info)
            $bytes = (New-Object System.Text.UTF8Encoding($false)).GetBytes($stdin)
            $proc.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
            $proc.StandardInput.BaseStream.Close()
            $null = $proc.StandardOutput.ReadToEnd()
            $null = $proc.StandardError.ReadToEnd()
            $proc.WaitForExit()
            if ($proc.ExitCode -eq 0) { break }
        } catch { continue }
    }
}

# --- Git data ---
$filesChanged = "N/A"
$changedFiles = @()
$inRepo = $false
try {
    $null = git rev-parse --is-inside-work-tree 2>$null
    if ($LASTEXITCODE -eq 0) { $inRepo = $true }
} catch {}

if ($inRepo) {
    $diffStat = git diff --stat HEAD 2>$null | Select-Object -Last 1
    if ($diffStat) {
        $m = [regex]::Match($diffStat, '(\d+)\s+file')
        if ($m.Success) { $filesChanged = $m.Groups[1].Value }
    } else {
        $filesChanged = "0"
    }
    $diffNames = git diff --name-only HEAD 2>$null
    if ($diffNames) { $changedFiles = $diffNames | Select-Object -First 30 }
}

# --- Append entry to global session log ---
"| $timestamp | $projectName | $duration | $filesChanged |" |
    Add-Content -Path $logFile -Encoding utf8

# --- Write project-scoped context digest ---
if ($env:NEXUS_SESSION_DIGEST -eq "off") { exit 0 }

# --- Never write .nexus/ into the home folder or a settings folder (v4.15.28) ---
# One rule, in _project_root.py beside this hook (parity with the .sh). A folder with .git
# is always a project. Without Python, only the home folder itself is recognized.
function Test-NexusNotAProject {
    param([string] $Root)
    if (Test-Path -LiteralPath (Join-Path $Root '.git')) { return $false }
    $helper = Join-Path $PSScriptRoot '_project_root.py'
    if (Test-Path -LiteralPath $helper -PathType Leaf) {
        foreach ($name in @('python3', 'python')) {
            $exe = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
            if (-not $exe) { continue }
            try {
                $info = New-Object System.Diagnostics.ProcessStartInfo
                $info.FileName = $exe.Source
                $info.Arguments = '"' + $helper + '" "' + ($Root -replace '"', '') + '"'
                $info.UseShellExecute = $false
                $info.CreateNoWindow = $true
                $info.RedirectStandardOutput = $true
                $info.RedirectStandardError = $true
                $proc = [System.Diagnostics.Process]::Start($info)
                $null = $proc.StandardOutput.ReadToEnd()
                $null = $proc.StandardError.ReadToEnd()
                $proc.WaitForExit()
                if ($proc.ExitCode -eq 0) { return $false }
                if ($proc.ExitCode -eq 1) { return $true }
            } catch { continue }
        }
    }
    $userHome = if ($env:HOME) { $env:HOME } else { $env:USERPROFILE }
    if (-not $userHome) { return $false }
    try {
        return ([System.IO.Path]::GetFullPath($Root).TrimEnd('\', '/') -ieq [System.IO.Path]::GetFullPath($userHome).TrimEnd('\', '/'))
    } catch { return $false }
}
if (Test-NexusNotAProject -Root $projectRoot) { exit 0 }

$digestRel = if ($env:NEXUS_SESSION_DIGEST_PATH) { $env:NEXUS_SESSION_DIGEST_PATH } else { ".nexus/context/last-session.md" }
$digestPath = Join-Path $projectRoot $digestRel
$digestDir = Split-Path $digestPath -Parent

try {
    if (-not (Test-Path $digestDir)) {
        New-Item -ItemType Directory -Path $digestDir -Force | Out-Null
    }
} catch { exit 0 }

# --- Build git context for the digest ---
# One git line (v4.13.3): the harness already supplies recent commits.
$gitLine = "Git: unavailable"
if ($inRepo) {
    $branch = (git symbolic-ref --short HEAD 2>$null)
    if (-not $branch) { $branch = "detached" }
    $changedCount = @(git status --porcelain 2>$null | Where-Object { $_ -ne "" }).Count
    $gitLine = "Git: $branch, $changedCount changed file(s)"
}

# One plan-state line (v4.13.3 DF-3) from the installed plan_status.py, matching the
# .sh sibling: the first interpreter that can import sys wins, so the WindowsApps
# alias that only opens the Store is skipped.
function Invoke-Utf8Child {
    # Run a program and decode its output as UTF-8, not the console code page (WN-45),
    # without SetConsoleCP. A .cmd/.bat shim runs through cmd.exe; PYTHONUTF8 and
    # PYTHONIOENCODING reach the child only. ExitCode is -1 when it cannot start.
    # cmd.exe re-parses its whole command line and no quoting carries arbitrary text
    # through it (AF-1, AF-2): when an argument or the shim path holds a cmd
    # metacharacter, a double quote or a line break, a same-named .exe/.com later on
    # PATH runs instead, and with none the child is not started (ExitCode -1).
    param([string]$Exe, [string[]]$Arguments, [switch]$MergeStderr)
    $result = [pscustomobject]@{ Lines = @(); ExitCode = -1 }
    $onWindows = [System.Environment]::OSVersion.Platform -eq [System.PlatformID]::Win32NT
    $found = @(Get-Command $Exe -CommandType Application -ErrorAction SilentlyContinue |
        Where-Object { -not $onWindows -or $_.Extension -match '^\.(exe|com|cmd|bat)$' })
    if ($found.Count -eq 0) { return $result }
    $cmd = $found[0]
    if ($onWindows -and $cmd.Extension -match '^\.(cmd|bat)$') {
        $unsafe = @(@($Arguments) + @($cmd.Source) | Where-Object { [string]$_ -match '[&|<>^%!"\r\n]' })
        if ($unsafe.Count -gt 0) {
            $cmd = $found | Where-Object { $_.Extension -match '^\.(exe|com)$' } | Select-Object -First 1
            if (-not $cmd) { return $result }
        }
    }
    $argLine = (@($Arguments) | ForEach-Object {
        if ($_ -and $_ -notmatch '[\s"]') { $_ } else { '"' + (([string]$_ -replace '(\\*)"', '$1$1\"') -replace '(\\+)$', '$1$1') + '"' }
    }) -join ' '
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    if ($onWindows -and $cmd.Extension -match '^\.(cmd|bat)$') {
        $psi.FileName = if ($env:ComSpec) { $env:ComSpec } else { 'cmd.exe' }
        $psi.Arguments = '/d /s /c ""' + $cmd.Source + '" ' + $argLine + '"'
    } else { $psi.FileName = $cmd.Source; $psi.Arguments = $argLine }
    $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = New-Object System.Text.UTF8Encoding($false)
    $psi.StandardErrorEncoding = New-Object System.Text.UTF8Encoding($false)
    $psi.EnvironmentVariables['PYTHONUTF8'] = '1'; $psi.EnvironmentVariables['PYTHONIOENCODING'] = 'utf-8'
    try { $proc = [System.Diagnostics.Process]::Start($psi) } catch { return $result }
    $errTask = $proc.StandardError.ReadToEndAsync()
    $text = $proc.StandardOutput.ReadToEnd()
    $proc.WaitForExit()
    if ($MergeStderr) { $text += $errTask.Result }
    $result.ExitCode = $proc.ExitCode
    if ($text) { $result.Lines = @($text.TrimEnd("`r", "`n") -split "`r?`n") }
    return $result
}

$planLine = "Plan: unavailable"
$homeDir = if ($env:USERPROFILE) { $env:USERPROFILE } else { $HOME }
$planStatus = Join-Path $homeDir ".nexus-hub\scripts\plan_status.py"
if (Test-Path -LiteralPath $planStatus) {
    foreach ($candidate in @("python3", "python")) {
        $command = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $command) { continue }
        & $command.Source -c "import sys" *> $null
        if ($LASTEXITCODE -ne 0) { continue }
        try {
            $planOut = (Invoke-Utf8Child $command.Source @($planStatus, '--digest', '--root', $projectRoot)).Lines | Select-Object -First 1
            if ($planOut -and "$planOut".StartsWith("Plan:")) { $planLine = "$planOut".TrimEnd("`r") }
        } catch {}
        break
    }
}

$headLines = @(
    "# Last session digest",
    "",
    "Generated: $timestamp",
    "Project: $projectName",
    "Duration: $duration",
    ""
)
# The existing sections (tier 4), unchanged.
$lines = New-Object System.Collections.Generic.List[string]
$lines.Add("## Git context")
$lines.Add("")
$lines.Add($gitLine)
$lines.Add("")
$lines.Add("## Plan state")
$lines.Add("")
$lines.Add($planLine)
# NOTE (v3.15.6): this line previously read "- Branch: `$branch`" in a
# double-quoted string, which is broken twice over, because the backtick is
# PowerShell's escape character: `$branch emitted the LITERAL text "$branch"
# instead of the value, and the trailing backtick escaped the closing quote so the
# string never terminated. The result was a parse error that made this entire hook
# non-functional on Windows from v3.11.0 until the v3.15.6 AST gate caught it.
# Single quotes plus concatenation avoids the escape rules entirely and matches
# the .sh sibling's output exactly (a markdown code span around the value).
if ($changedFiles -and $changedFiles.Count -gt 0) {
    $lines.Add("")
    $lines.Add("## Files touched this session")
    $lines.Add("")
    $lines.Add('```')
    foreach ($f in $changedFiles) { $lines.Add($f) }
    $lines.Add('```')
}

$bodyText = $lines -join "`n"

# --- Priority tiers on PreCompact only (v4.16.3) ---
# _digest_tiers.py parses the transcript so no shell does (parity with the .sh). Every
# failure leaves $bodyText as it is, which is today's digest. The last request is kept
# only when git confirms the digest path is ignored; a missing git, a non-repository or
# any non-zero exit means "not ignored" and the request line is omitted (fail closed).
function ConvertTo-NexusArgLine {
    param([string[]]$Arguments)
    (@($Arguments) | ForEach-Object {
        if ($_ -and $_ -notmatch '[\s"]') { $_ } else { '"' + (([string]$_ -replace '(\\*)"', '$1$1\"') -replace '(\\+)$', '$1$1') + '"' }
    }) -join ' '
}
function Invoke-NexusPythonWithInput {
    # Run python with text on standard input; UTF-8 both ways. ExitCode -1 when it cannot start.
    param([string]$Exe, [string[]]$Arguments, [string]$InputText)
    $result = [pscustomobject]@{ Text = ''; ExitCode = -1 }
    try {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $Exe
        $psi.Arguments = ConvertTo-NexusArgLine $Arguments
        $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
        $psi.RedirectStandardInput = $true; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
        $psi.StandardOutputEncoding = New-Object System.Text.UTF8Encoding($false)
        $psi.StandardErrorEncoding = New-Object System.Text.UTF8Encoding($false)
        $psi.EnvironmentVariables['PYTHONUTF8'] = '1'; $psi.EnvironmentVariables['PYTHONIOENCODING'] = 'utf-8'
        $proc = [System.Diagnostics.Process]::Start($psi)
        $outTask = $proc.StandardOutput.ReadToEndAsync()
        $errTask = $proc.StandardError.ReadToEndAsync()
        $bytes = (New-Object System.Text.UTF8Encoding($false)).GetBytes($InputText)
        $proc.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
        $proc.StandardInput.Close()
        $proc.WaitForExit()
        $result.Text = $outTask.Result
        $result.ExitCode = $proc.ExitCode
    } catch {}
    return $result
}
function Test-NexusDigestIgnored {
    param([string]$Root, [string]$AbsPath)
    if (-not (Get-Command git -CommandType Application -ErrorAction SilentlyContinue)) { return $false }
    try {
        $null = git -C $Root rev-parse --is-inside-work-tree 2>$null
        if ($LASTEXITCODE -ne 0) { return $false }
        $null = git -C $Root check-ignore -q -- $AbsPath 2>$null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}
try {
    $helperPath = Join-Path $PSScriptRoot '_digest_tiers.py'
    $tierPy = $null
    if ($stdin -and (Test-Path -LiteralPath $helperPath -PathType Leaf)) {
        foreach ($candidate in @("python3", "python")) {
            $exe = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
            if (-not $exe) { continue }
            & $exe.Source -c "import sys" *> $null
            if ($LASTEXITCODE -eq 0) { $tierPy = $exe.Source; break }
        }
    }
    if ($tierPy) {
        $meta = Invoke-NexusPythonWithInput $tierPy @($helperPath, '--parse-payload') $stdin
        if ($meta.ExitCode -eq 0) {
            $metaLines = @($meta.Text -split "`r?`n")
            $eventName = $metaLines[0]
            $transcriptPath = if ($metaLines.Count -gt 1) { $metaLines[1] } else { '' }
            if ($eventName -eq 'PreCompact' -and $transcriptPath) {
                $absDigest = Join-Path ([System.IO.Path]::GetFullPath($digestDir)) (Split-Path $digestPath -Leaf)
                $maxChars = 8000
                if ($env:NEXUS_SESSION_START_MAX_CHARS -match '^\d+$') { $maxChars = [int]$env:NEXUS_SESSION_START_MAX_CHARS }
                $cap = if ($maxChars -gt 400) { $maxChars - 300 } else { 200 }
                $tierArgs = @($helperPath, '--transcript', $transcriptPath, '--cap', "$cap")
                if (-not (Test-NexusDigestIgnored $projectRoot $absDigest)) {
                    $tierArgs += @('--request-notice', 'session tiers omitted: .nexus/ is not git-ignored')
                }
                $tiered = Invoke-NexusPythonWithInput $tierPy $tierArgs $bodyText
                if ($tiered.ExitCode -eq 0 -and $tiered.Text) { $bodyText = $tiered.Text.TrimEnd("`r", "`n") }
            }
        }
    }
} catch {}

# Atomic write: exclusively created temp file in the same directory, then Move-Item.
# The digest can hold redacted user text; on Windows it keeps the default ACL of the
# user-profile folder it lives under (no extra ACL is applied). On POSIX hosts the temp
# file is made owner-only (0600) before the text is written.
$tmp = "$digestPath.tmp.$PID"
try {
    # BOM-free UTF-8 with the same trailing newline the .sh sibling writes;
    # Out-File -Encoding utf8 emits a BOM on Windows PowerShell 5.1.
    $payloadBytes = (New-Object System.Text.UTF8Encoding($false)).GetBytes((($headLines -join "`n") + "`n" + $bodyText + "`n"))
    $stream = [System.IO.File]::Open($tmp, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write, [System.IO.FileShare]::None)
    try {
        # POSIX hosts: owner-only before any text is written, like the .sh sibling's umask 077.
        # Windows PowerShell 5.1 is always Windows, so this branch never runs there.
        if ([System.Environment]::OSVersion.Platform -eq [System.PlatformID]::Unix) {
            try {
                [System.IO.File]::SetUnixFileMode($tmp, [System.IO.UnixFileMode]'UserRead, UserWrite')
            } catch {
                & chmod 600 $tmp 2>$null
            }
        }
        $stream.Write($payloadBytes, 0, $payloadBytes.Length)
    } finally { $stream.Dispose() }
    Move-Item -Path $tmp -Destination $digestPath -Force
} catch {
    if (Test-Path $tmp) { Remove-Item $tmp -Force -ErrorAction SilentlyContinue }
}

exit 0
