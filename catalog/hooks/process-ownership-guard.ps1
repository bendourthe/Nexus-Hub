<#
.SYNOPSIS
    PowerShell parity for process-ownership-guard.sh.

.DESCRIPTION
    PreToolUse hook that reads a Claude Code JSON payload from stdin, extracts
    tool_input.command, and blocks (exit 2) when the command kills a process
    selected by name, or kills a PID it resolved from a name or a port. A
    literal PID, the session's own child ($! or a saved -PassThru process), and a
    PID read from a file are allowed. The rule it backs:
    catalog/rules/process/dev-server-safety.md.

    Runs for the Bash tool and the PowerShell tool (settings.json matcher
    "Bash|PowerShell"); both send the command as tool_input.command.

    Text that only names a command is not run: heredoc and here-string bodies
    that write a file warn and allow, and a quoted argument with spaces is
    ignored unless a shell executes it (bash -c, powershell, cmd /c, ssh) or it
    holds a command substitution.

.NOTES
    Limitation (read this before trusting it): these are fixed patterns matched
    against the RAW command string, not an argv decomposition. A script file, a
    variable holding the command name, an alias, or an unlisted tool evades them.
    This hook reduces accidents and is defense-in-depth, NOT a boundary. See the
    "Limits and Honest Boundaries" section of
    catalog/skills/security-operations/agentic-endpoint-hardening/SKILL.md.

    Disable for a session: NEXUS_DISABLED_HOOKS=process-ownership-guard
    Skip non-essential hooks: NEXUS_HOOK_PROFILE=minimal
    Full access (permission_mode "bypassPermissions") warns and allows, per
    docs/policy/permission-mode-contract.md.
#>

# Never fail loudly on internal errors.
$ErrorActionPreference = "Continue"

$hookName = "process-ownership-guard"
$disabled = $env:NEXUS_DISABLED_HOOKS
if ($disabled -and ($disabled.Split(',') -ccontains $hookName)) { exit 0 }
if ($env:NEXUS_HOOK_PROFILE -ceq "minimal") { exit 0 }

# Nexus-Hub source label; echoed values cannot forge a new tagged line.
$script:NexusTag = "[Nexus-Hub: process-ownership-guard]"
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

# --- Read JSON from stdin ---
if (-not [Console]::IsInputRedirected) { exit 0 }
# Hook payloads are UTF-8 whatever the console code page is: decode the raw handle.
$hookUtf8 = New-Object System.Text.UTF8Encoding($false)
$raw = (New-Object System.IO.StreamReader([Console]::OpenStandardInput(), $hookUtf8, $true)).ReadToEnd()
# Windows PowerShell 5.1 without a console drains the raw handle into [Console]::In.
if (-not $raw) { $raw = [Console]::In.ReadToEnd() }
$utf8Writer = New-Object System.IO.StreamWriter([Console]::OpenStandardError(), $hookUtf8); $utf8Writer.AutoFlush = $true; [Console]::SetError($utf8Writer)
if (-not $raw) { exit 0 }

$command = $null
$toolName = $null
$hostMode = $null
try {
    $payload = $raw | ConvertFrom-Json -ErrorAction Stop
    if ($payload -is [pscustomobject]) {
        if ($payload.tool_input -and $payload.tool_input.command -is [string]) { $command = $payload.tool_input.command }
        if ($payload.tool_name -is [string]) { $toolName = $payload.tool_name }
        if ($payload.permission_mode -is [string]) { $hostMode = $payload.permission_mode }
    }
} catch {
    exit 0
}
if (-not $command) { exit 0 }
$command = $command -replace "`r", ''
# Every pattern needs one of these words, so most commands stop here.
if ($command -notmatch 'kill|stop-process|spps|terminate|wmic|fuser') { exit 0 }
$isPwsh = $toolName -ceq 'PowerShell'

# --- Heredoc and here-string bodies (parity with _split_bodies) ---
function Split-NexusBodies {
    param([string] $Text)
    $heredocRe = '(^|[^<])<<-?\s*["'']?([A-Za-z_][A-Za-z0-9_.-]*)["'']?'
    $hereStringRe = '@["'']\s*$'
    $runRe = '(?i)(^|[;&|(]|\$\()\s*(sudo\s+)?([^\s;&|"'']*/)?(bash|sh|zsh|dash|pwsh|powershell|ssh|iex|invoke-expression)(\.exe)?([\s"'']|$)'
    $scan = New-Object System.Collections.Generic.List[string]
    $bodies = New-Object System.Collections.Generic.List[string]
    $pending = New-Object System.Collections.Generic.List[string]
    $body = $null
    $delim = $null
    $keep = $false
    foreach ($line in ($Text -split "`n")) {
        if ($body) {
            $trimmed = $line.TrimStart()
            if ($body -ceq 'heredoc' -and $trimmed -ceq $delim) { $body = $null; $bodies.AddRange($pending); $pending.Clear(); continue }
            if ($body -ceq 'herestring' -and $trimmed.StartsWith($delim, [System.StringComparison]::Ordinal)) {
                $body = $null
                $bodies.AddRange($pending)
                $pending.Clear()
                $scan.Add($trimmed.Substring(2)) | Out-Null
                continue
            }
            if ($keep) { $scan.Add($line) | Out-Null } else { $pending.Add($line) | Out-Null }
            continue
        }
        $scan.Add($line) | Out-Null
        $keep = [regex]::IsMatch($line, $runRe)
        $m = [regex]::Match($line, $heredocRe)
        if ($m.Success) {
            $delim = $m.Groups[2].Value
            $body = 'heredoc'
        } elseif ([regex]::IsMatch($line, $hereStringRe)) {
            $delim = if ($line.Contains("@'")) { "'@" } else { '"@' }
            $body = 'herestring'
        }
    }
    # An opener whose terminator never appears was not a heredoc.
    $scan.AddRange($pending)
    return @{ Scan = ($scan -join "`n"); Bodies = ($bodies -join "`n") }
}

# --- Quoted text and comments (parity with _mask_quotes) ---
function Hide-NexusQuoted {
    param([string] $Text)
    $next = [regex]'["''#\\]'
    $options = [System.Text.RegularExpressions.RegexOptions]::Singleline
    $doubleQuoted = New-Object regex('\G((?:[^"\\]|\\.)*)"', $options)
    if ($isPwsh) { $doubleQuoted = [regex]'\G([^"]*)"' }
    $plain = '^[A-Za-z0-9_./\\:@%+=,~${}-]+$'
    $substitution = [regex]'\$\([^()]*(\([^()]*\))?[^()]*\)|`[^`]*`'
    $runRe = [regex]'(?i)(((^|[^A-Za-z0-9_.-])(bash|sh|zsh|dash)(\.exe)?(\s+-[A-Za-z]+)*\s+-[A-Za-z]*c)|((^|[^A-Za-z0-9_.-])(pwsh|powershell)(\.exe)?(\s+-[A-Za-z]+(\s+[A-Za-z]+)?)*)|(cmd(\.exe)?(\s+/[a-z])*\s+//?[ck])|(for\s+/f[^;&|]*\sin\s*\()|((^|[^A-Za-z0-9_-])(eval|iex|invoke-expression))|((^|[;&|\s])ssh(\s+[^\s;&|]+)+))\s*$'
    # A quoted bare variable is unquoted first, so it survives inside a quoted
    # substitution such as "$(lsof -ti:"$PORT")".
    $Text = [regex]::Replace($Text, '"(\$\{?[A-Za-z_][A-Za-z0-9_]*(\[[@*0-9]*\])?\}?)"', '$1')
    $out = New-Object System.Text.StringBuilder
    $pos = 0
    while ($pos -lt $Text.Length) {
        $m = $next.Match($Text, $pos)
        if (-not $m.Success) { break }
        [void]$out.Append($Text.Substring($pos, $m.Index - $pos))
        $ch = $m.Value
        $pos = $m.Index + 1
        if ($ch -ceq '\') {
            if ($isPwsh) { [void]$out.Append($ch); continue }
            if ($pos -lt $Text.Length) {
                # An escaped separator is literal text, not a new command.
                if ('|;&`'.IndexOf($Text[$pos]) -ge 0) { [void]$out.Append('_') }
                else { [void]$out.Append($ch); [void]$out.Append($Text[$pos]) }
                $pos++
            } else {
                [void]$out.Append($ch)
            }
            continue
        }
        if ($ch -ceq '#') {
            if ($out.Length -eq 0 -or [char]::IsWhiteSpace($out[$out.Length - 1]) -or $out[$out.Length - 1] -eq ';') {
                $end = $Text.IndexOf("`n", $pos)
                $pos = if ($end -lt 0) { $Text.Length } else { $end }
            } else {
                [void]$out.Append($ch)
            }
            continue
        }
        if ($ch -ceq "'") {
            $end = $Text.IndexOf("'", $pos)
            if ($end -lt 0) { [void]$out.Append($ch); continue }
            $content = $Text.Substring($pos, $end - $pos)
            $pos = $end + 1
        } else {
            $dm = $doubleQuoted.Match($Text, $pos)
            if (-not $dm.Success) { [void]$out.Append($ch); continue }
            $content = $dm.Groups[1].Value
            $pos = $dm.Index + $dm.Length
        }
        if ($content -cmatch $plain) {
            [void]$out.Append($content)
        } elseif ($runRe.IsMatch($out.ToString())) {
            [void]$out.Append(" ; $content ; ")
        } elseif ($ch -ceq '"') {
            # Escaped backticks and dollars are literal; in PowerShell every backtick is.
            if ($isPwsh) { $content = $content.Replace('`', '') }
            else { $content = $content.Replace('\`', '').Replace('\$', '') }
            $subs = ''
            foreach ($s in $substitution.Matches($content)) { $subs += $s.Value + ' ' }
            if ($subs) { [void]$out.Append($subs) } else { [void]$out.Append('""') }
        } else {
            [void]$out.Append("''")
        }
    }
    if ($pos -lt $Text.Length) { [void]$out.Append($Text.Substring($pos)) }
    return $out.ToString()
}

# --- One line of ;-separated segments (parity with _join) ---
function Join-NexusLines {
    param([string] $Text)
    # A trailing backslash (bash) or backtick (PowerShell) continues the line.
    $s = $Text.Replace('\' + "`n", ' ').Replace('`' + "`n", ' ')
    # A trailing pipe or && continues the segment.
    $joined = New-Object System.Text.StringBuilder
    foreach ($line in ($s -split "`n")) {
        [void]$joined.Append($line)
        if ($line -match '(\||&&)\s*$') { [void]$joined.Append(' ') } else { [void]$joined.Append(' ; ') }
    }
    $s = $joined.ToString()
    if ($s.EndsWith(' ; ')) { $s = $s.Substring(0, $s.Length - 3) }
    $s = $s.Replace('2>&1', ' ').Replace('1>&2', ' ').Replace('>&2', ' ')
    # Forms that select nothing, or only the session's own process.
    $s = [regex]::Replace($s, '(?i)(^|[^A-Za-z0-9_-])(get-process|gps)\s+-id(?=[\s:]|$)', '$1Get-ProcessById')
    $s = [regex]::Replace($s, '(?i)(^|[^A-Za-z0-9_-])(kill|pkill|killall)\s+(-0|-l|--help|--version)(?=\s|$)', '$1$2-check')
    $s = [regex]::Replace($s, '(?i)(^|[^A-Za-z0-9_-])ps(\s+-o\s+[^\s;&|]+)?\s+-p\s+[^\s;&|]+', '$1psbyid')
    $s = [regex]::Replace($s, '(?i)(^|[^A-Za-z0-9_-])(command\s+-v|which|type)\s+(pkill|killall|taskkill|fuser|kill)(?![A-Za-z0-9_-])', '$1lookup-name ')
    $s = [regex]::Replace($s, '(?i)(^|[^A-Za-z0-9_-])pkill\s+(-[0-9]+\s+)?-P\s+[^\s;&|]+(?=\s*($|[;&|]))', '$1pkill-children')
    foreach ($m in [regex]::Matches($s, '(?i)(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(\$!|start-process)')) {  # nexus: console-window-ok regex text that matches a command, not a launch
        $s = [regex]::Replace($s, '(?i)\$\{?' + $m.Groups[1].Value + '\}?(?![A-Za-z0-9_])', 'OWNPID')
    }
    return $s
}

# --- Patterns (parity with PATTERNS) ---
$sep = '(^|[;&|({`]|\$\(|\)\s*do\s)'
$wSudo = '(sudo|doas)(\s+-[ugC]\s+[^\s;&|]+|\s+-[^\s;&|]*)*'
$wTime = 'timeout(\s+-[^\s;&|]*)*\s+[0-9]+[smhd]?'
$wWord = '(nohup|command|builtin|exec|time|env|then|do|else|if|while|until|setsid|!)(\s+-[^\s;&|]*)*'
$wNice = 'nice(\s+-n\s+-?[0-9]+|\s+-[0-9]+)?'
$wCmd = 'cmd(\.exe)?(\s+/[a-z])*\s+//?[ck]'
$wPs = '(pwsh|powershell)(\.exe)?(\s+-(noprofile|nop|noninteractive|noni|nologo|command|c)|\s+-(executionpolicy|ep)\s+[A-Za-z]+)*'
$wSsh = 'ssh(\s+-[A-Za-z]+(\s+[^-\s;&|][^\s;&|]*)?)*\s+[^-\s;&|][^\s;&|]*'
$wWsl = 'wsl(\.exe)?(\s+-d\s+[^\s;&|]+|\s+--)*'
$wEnv = '[A-Za-z_][A-Za-z0-9_]*=[^\s;&|]*'
$wrap = "\s*(($wSudo|$wTime|$wWord|$wNice|$wCmd|$wPs|$wSsh|$wWsl|$wEnv)\s+)*"
$cmd = $sep + $wrap + '([^\s;&|({=]*[/\\])?'
$end = '([^A-Za-z0-9_-]|$)'
$names = '(pgrep|pidof|lsof|fuser|netstat|ss|ps|tasklist|get-nettcpconnection|get-netudpendpoint|get-process|gps|get-ciminstance|gcim|get-wmiobject|gwmi)'
$lookup = '(^|[^A-Za-z0-9_.$-])(pgrep|pidof|lsof|fuser|netstat|ss|ps|tasklist|get-nettcpconnection|get-netudpendpoint|get-process|gps|win32_process|getprocessesbyname)' + $end
$killers = '(kill|taskkill|stop-process|spps)(\.exe)?'
$inside = '(\$\(|`|\()\s*\(?\s*(sudo(\s+-[^\s;&|]+)*\s+)?([^\s;&|()]*/)?' + $names + $end

$patterns = @(
    @{ P = $cmd + '(pkill|killall)(\.exe)?' + $end; D = 'kills by process name' }
    @{ P = $cmd + 'taskkill(\.exe)?\s[^;&|]*(//?|-)(im|fi)([\s:]|$)'; D = 'kills by image name or filter' }
    @{ P = $cmd + '(stop-process|spps)(\.exe)?\s[^;&|]*-(n|na|nam|name|processname)([\s:]|$)'; D = 'kills by process name' }
    @{ P = $cmd + 'kill\s[^;&|]*-(name|processname)([\s:]|$)'; D = 'kills by process name' }
    @{ P = '(^|[^A-Za-z0-9_-])(get-process|gps)(\s[^;&|]*)?(\|([^;]*\|)?\s*kill' + $end + '|\|[^;]*((stop-process|spps)' + $end + '|\.kill\(|\{\s*kill' + $end + '|(%|foreach-object|foreach)\s+(-membername\s+)?kill' + $end + '))'; D = 'pipes a process lookup into a kill' }
    @{ P = $lookup + '[^;]*\)\.kill\('; D = 'kills the result of a process lookup' }
    @{ P = 'getprocessesbyname[^;]*\.kill\('; D = 'kills processes found by name' }
    @{ P = $cmd + $killers + '\s[^;&|]*' + $inside; D = 'kills a PID resolved from a name or a port' }
    @{ P = $lookup + '[^;]*\|\s*xargs(\s+-[^\s;&|]+(\s+([0-9]+|\{\}|''''|""))?)*\s+(sudo\s+)?([^\s;&|]*/)?(kill|taskkill)' + $end; D = 'pipes a name or port lookup into xargs kill' }
    @{ P = $lookup + '[^;]*[^0-9&>]>\s*[^&\s].*' + $cmd + $killers + '\s[^;&|]*\$\('; D = 'kills PIDs a lookup wrote to a file' }
    @{ P = $cmd + 'fuser(\.exe)?\s([^;&|]*\s)?(-[a-z]*k[a-z]*|--kill)(\s|$)'; D = 'kills whatever holds a port or file' }
    @{ P = $cmd + '((npx|pnpx|bunx|yarn(\s+dlx)?|pnpm(\s+(dlx|exec))?|bun(\s+x)?|npm\s+exec)(\s+-\S*)*\s+)?(kill-port|fkill|fkill-cli)(@[^\s;&|]*)?([\s;&|)]|$)'; D = 'kills by port or name with a helper package' }
    @{ P = $cmd + 'wmic(\.exe)?\s[^;&|]*process[^;&|]*\s(delete|call\s+terminate)' + $end; D = 'terminates processes selected by a WMI query' }
    @{ P = '(invoke-cimmethod|invoke-wmimethod)[^;]*\sterminate' + $end; D = 'terminates processes through WMI' }
    @{ P = 'win32_process[^;]*\.terminate\('; D = 'terminates processes through WMI' }
    @{ P = $lookup + '.*' + $cmd + $killers + '\s[^;&|]*(\$[A-Za-z_{]|%%?[A-Za-z])'; D = 'kills a PID resolved earlier from a name or a port' }
    @{ P = $lookup + '.*\|\s*(stop-process|spps)' + $end; D = 'pipes a looked-up process into Stop-Process' }
    @{ P = $lookup + '.*\$[A-Za-z_][A-Za-z0-9_]*\.kill\('; D = 'kills a process object taken from a lookup' }
)

# A match that runs out of time blocks (fail closed).
function Find-NexusMatch {
    param([string] $Text)
    if (-not $Text) { return $null }
    $timeout = [TimeSpan]::FromSeconds(2)
    $options = [System.Text.RegularExpressions.RegexOptions]::IgnoreCase
    foreach ($entry in $patterns) {
        try {
            if ([regex]::IsMatch($Text, $entry.P, $options, $timeout)) { return $entry.D }
        } catch [System.Text.RegularExpressions.RegexMatchTimeoutException] {
            return 'could not be checked in time'
        }
    }
    return $null
}

$parts = Split-NexusBodies $command
$match = Find-NexusMatch (Join-NexusLines (Hide-NexusQuoted $parts.Scan.TrimEnd("`n")))

$shown = $command
if ($shown.Length -gt 200) { $shown = $shown.Substring(0, 200) + '...' }

if ($match) {
    if ($hostMode -ceq 'bypassPermissions') {
        Write-NexusMessage "NOTE: full-access mode, so the command is allowed although it $match."
        exit 0
    }
    Write-NexusMessage "BLOCKED: '$(ConvertTo-NexusVisible $shown)' $match. Terminate only a PID this session started, or one you established as this project's (rules/process/dev-server-safety.md), and name it literally. If the user wants this command, they can run it in their own terminal."
    exit 2
}

# The note about written content is advisory, so a large body is not scanned.
if ($parts.Bodies -and $parts.Bodies.Length -le 6000) {
    $bodyMatch = Find-NexusMatch (Join-NexusLines $parts.Bodies)
    if ($bodyMatch) {
        Write-NexusMessage "NOTE: written file content names a command that $bodyMatch. It is not run here, so the write is allowed."
    }
}
exit 0
