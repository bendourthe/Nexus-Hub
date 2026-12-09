<#
.SYNOPSIS
    PowerShell parity for deck-gate.sh.

.DESCRIPTION
    Turn-end slide deck gate - Part of Nexus-Hub (v4.15.25).

    Thin adapter over ~/.nexus-hub/scripts/deck_gate.py. Register it on two events:
      the prompt-submit event  (records the workspace decks once per session)
      the turn-end event       (blocks once per changed, ungraded deck version)
    The core reads which one from the payload's hook_event_name; "baseline" or "stop" as the
    first argument overrides that.
    The decision logic lives in the installed core, never in the working tree. A session that
    touched no deck is never affected. If Python or the core is missing, this hook allows the event.
    Decision record: docs/decisions/implemented/tooling/2026-12-07-slide-deck-turn-end-gate.md

.NOTES
    Runtime controls (checked on EVERY invocation):
      Disable by name:          $env:NEXUS_DISABLED_HOOKS = "deck-gate"
      Skip non-essential hooks: $env:NEXUS_HOOK_PROFILE = "minimal"
#>

$ErrorActionPreference = "Continue"
$hookName = "deck-gate"

$disabled = ($env:NEXUS_DISABLED_HOOKS -split ",") | ForEach-Object { $_.Trim() }
if ($disabled -contains $hookName) { exit 0 }
if ($env:NEXUS_HOOK_PROFILE -eq "minimal") { exit 0 }

# Optional mode; without it the core infers baseline or stop from the payload's hook_event_name.
$mode = if ($args.Count -gt 0) { [string]$args[0] } else { "" }
if ($mode -ne "" -and $mode -ne "baseline" -and $mode -ne "stop") { exit 0 }

$homeDir = if ($env:USERPROFILE) { $env:USERPROFILE } else { $env:HOME }
$core = Join-Path $homeDir ".nexus-hub\scripts\deck_gate.py"
$python = $null
foreach ($candidate in @("python3", "python")) {
    $command = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $command) { continue }
    # Under WindowsApps sits either a Store-installed Python or the alias that only
    # opens the Store; probe it once so the alias is never mistaken for Python.
    if ($command.Source -match 'WindowsApps') {
        & $command.Source -c "import sys" *> $null
        if ($LASTEXITCODE -ne 0) { continue }
    }
    $python = $command.Source
    break
}

# The payload passes through as raw bytes so a console encoding cannot add a byte-order mark.
$inputBytes = [byte[]]@()
if ([Console]::IsInputRedirected) {
    $buffer = New-Object System.IO.MemoryStream
    try { [Console]::OpenStandardInput().CopyTo($buffer) } catch { }
    $inputBytes = $buffer.ToArray()
    if ($inputBytes.Length -eq 0) {
        # Windows PowerShell 5.1 started without a console buffers stdin through its own reader.
        try { $fallbackText = [Console]::In.ReadToEnd() } catch { $fallbackText = "" }
        if ($fallbackText) { $inputBytes = (New-Object System.Text.UTF8Encoding($false)).GetBytes($fallbackText) }
    }
}
if (-not $python -or -not (Test-Path -LiteralPath $core)) { exit 0 }

$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = $python
$psi.Arguments = ('"' + $core + '" ' + $mode).TrimEnd()
$psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
$psi.RedirectStandardInput = $true
$psi.RedirectStandardOutput = $true
$psi.RedirectStandardError = $true
$utf8 = New-Object System.Text.UTF8Encoding($false)
$psi.StandardOutputEncoding = $utf8
$psi.StandardErrorEncoding = $utf8
$psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8"
# The core stays silent when Cursor runs this copy from an imported .claude/hooks registration.
$psi.EnvironmentVariables["NEXUS_DECK_GATE_HOOK_DIR"] = $PSScriptRoot
$proc = [System.Diagnostics.Process]::Start($psi)
try {
    $proc.StandardInput.BaseStream.Write($inputBytes, 0, $inputBytes.Length)
    # Close the raw stream, not a StreamWriter: closing the writer can append a byte-order mark.
    $proc.StandardInput.BaseStream.Flush()
    $proc.StandardInput.BaseStream.Close()
} catch {
    # A core that exits before reading stdin is judged by its exit code below.
}
$out = $proc.StandardOutput.ReadToEnd()
$err = $proc.StandardError.ReadToEnd()
$proc.WaitForExit()
if ($out) { [Console]::Out.Write($out) }
if ($err) { [Console]::Error.Write($err) }  # nexus: hook-msg-exempt relays the installed deck_gate.py core's output verbatim
exit $proc.ExitCode
