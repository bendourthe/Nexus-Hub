<#
.SYNOPSIS
    PowerShell parity for process-ownership-guard.sh.

.DESCRIPTION
    PreToolUse hook that reads a Claude Code JSON payload from stdin, extracts
    tool_input.command, and blocks (exit 2) when the command kills a process
    selected by name, kills a PID it resolved from a name or a port, or kills a
    process group or every process. A literal PID above 1, the session's own
    child ($! or a saved -PassThru process), and a PID read from a file are
    allowed. The rule it backs: catalog/rules/process/dev-server-safety.md.

    Runs for the Bash tool and the PowerShell tool (settings.json matcher
    "Bash|PowerShell"); both send the command as tool_input.command.

    Text that only names a command is not run: heredoc and here-string bodies
    that write a file warn and allow, and a quoted argument with spaces is
    ignored unless a shell executes it (bash -c, powershell, cmd /c, ssh, eval,
    iex, a pipe into a shell) or it holds a command substitution.

.NOTES
    Limitation (read this before trusting it): these are fixed patterns matched
    against the RAW command string, not an argv decomposition. A script file, a
    variable holding the command name, an alias, an encoded command, or an
    unlisted tool evades them. This hook reduces accidents and is
    defense-in-depth, NOT a boundary. See the "Limits and Honest Boundaries"
    section of
    catalog/skills/security-operations/agentic-endpoint-hardening/SKILL.md.

    Time budget: a command is blocked as "could not be checked in time" when its
    runnable part is over 50000 characters, when quote matching passes over more
    than 1000000 characters, or when quotes and parentheses nest past a fixed
    depth, with the same limits as the .sh sibling. Pattern matching also stops
    after 4 seconds in total.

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
if ($command -notmatch 'kill|stop-process|spps|terminate|wmic|fuser|remove-ciminstance|remove-wmiobject') { exit 0 }
$script:IsPwsh = $toolName -ceq 'PowerShell'

# --- Shared pieces (parity with init() in the .sh analyzer) ---
$script:Words = '(pgrep|pidof|lsof|fuser|netstat|ss|ps|tasklist|get-nettcpconnection|get-netudpendpoint|get-process|gps|win32_process|getprocessesbyname|get-ciminstance|gcim|get-wmiobject|gwmi|lookup)'
$script:Lookup = '(^|[^a-z0-9_.$-])' + $script:Words + '($|[^a-z0-9_-])'
$end = '($|[^a-z0-9_-])'
$shells = '(bash|sh|zsh|dash|pwsh|powershell|iex|invoke-expression)'
$script:RunOpen = '(^|[;&|(]|\$\()[ \t]*(sudo([ \t]+-[a-z]+([ \t]+[^- \t;&|<]+)?)*[ \t]+)?([^ \t;&|"'']*/)?(bash|sh|zsh|dash|pwsh|powershell|ssh|iex|invoke-expression)(\.exe)?($|[ \t"''<])'
$script:RunAfter = '[|][ \t]*' + $shells
$script:RunPipe = [regex]('(?i)^[^"'']*[|][ \t]*(sudo[ \t]+)?' + $shells + '($|[ \t])')
$script:RunBefore = [regex]'(?i)(((^|[^a-z0-9_.-])(bash|sh|zsh|dash)(\.exe)?([ \t]+(-o[ \t]+[a-z]+|-[a-z]+|--[a-z-]+))*[ \t]+-[a-z]*c)|((^|[^a-z0-9_.-])(pwsh|powershell)(\.exe)?([ \t]+-[a-z]+([ \t]+[a-z]+)?)*)|(cmd(\.exe)?([ \t]+/[a-z])*[ \t]+//?[ck])|(for[ \t]+/f[^;&|]*[ \t]in[ \t]*\()|((^|[^a-z0-9_-])(eval|iex|invoke-expression)([ \t]+-command)?)|((^|[;&| \t])ssh([ \t]+[^ \t;&|]+)+)|((bash|sh|zsh)([ \t]+-[a-z]+)*[ \t]*<<<)|(scriptblock\]::create\()|((^|[^a-z0-9_.-])su([ \t]+[^ \t;&|]+)*[ \t]+-c)|((^|[^a-z0-9_.-])trap([ \t]+--)?)|((^|[^a-z0-9_.-])watch([ \t]+(-n[ \t]*[0-9.]+|-[a-z-]+))*)|((^|[^a-z0-9_.-])script([ \t]+-[a-z]+)*[ \t]+-[a-z]*c)|((^|[^a-z0-9_.-])flock([ \t]+[^ \t;&|]+)+[ \t]+-c))[ \t]*$'
$wSudo = '(sudo|doas)([ \t]+-[ugc][ \t]+[^ \t;&|]+|[ \t]+-[^ \t;&|]*)*'
$wTime = 'timeout([ \t]+-[^ \t;&|]*)*[ \t]+[0-9]+[smhd]?'
$wWord = '(nohup|command|builtin|exec|time|env|then|do|else|if|while|until|setsid|busybox|stdbuf|parallel|eval|iex|!)([ \t]+-[^ \t;&|]*)*'
$wNice = 'nice([ \t]+-n[ \t]+-?[0-9]+|[ \t]+-[0-9]+)?'
$wCmd = 'cmd(\.exe)?([ \t]+/[a-z])*[ \t]+//?[ck]'
$wPs = '(pwsh|powershell)(\.exe)?([ \t]+-(noprofile|nop|noninteractive|noni|nologo|command|c)|[ \t]+-(executionpolicy|ep)[ \t]+[a-z]+)*'
$wSsh = 'ssh([ \t]+-[a-z]+([ \t]+[^- \t;&|][^ \t;&|]*)?)*[ \t]+[^- \t;&|][^ \t;&|]*'
$wWsl = 'wsl(\.exe)?([ \t]+-d[ \t]+[^ \t;&|]+|[ \t]+(-e|--exec|--))*'
$wEnvCmd = 'env([ \t]+(-u[ \t]+[^ \t;&|]+|-[^ \t;&|]*|[a-z_][a-z0-9_]*=[^ \t;&|]*))*'
$wStart = '(start-process([ \t]+-filepath)?|start([ \t]+""|[ \t]+/[a-z]+)*)'  # nexus: console-window-ok regex text that matches a command, not a launch
$wEnv = '[a-z_][a-z0-9_]*=[^ \t;&|]*'
$wWatch = 'watch([ \t]+(-n[ \t]*[0-9.]+|-[^ \t;&|]*))*'
$wrap = "[ \t]*(($wSudo|$wTime|$wWord|$wNice|$wCmd|$wPs|$wSsh|$wWsl|$wStart|$wEnv|$wWatch|$wEnvCmd)[ \t]+)*"
$sep = '(^|[;&|({`]|\$\(|\)[ \t]*do[ \t]|[ \t]-exec(dir)?[ \t])'
$cmd = $sep + $wrap + '([^ \t;&|({=`]*[/\\])?'
$script:Killers = '(kill|taskkill|stop-process|spps)(\.exe)?'
$xopts = '([ \t]+(-i[ \t]+[^ \t;&|]+|-[^ \t;&|]+([ \t]+([0-9]+|\{\}|''''|""))?))*[ \t]+(sudo[ \t]+)?([^ \t;&|]*/)?'

$script:Writer = [regex]'(>>?[ \t]*|[|][ \t]*tee([ \t]+-a)?[ \t]+|(set-content|add-content|out-file)([ \t]+-(path|filepath|literalpath))?[ \t]+)([^- \t;&|<>()][^ \t;&|<>()]*)'
$script:WorkLimit = 1000000
$script:Work = 0
$script:Nest = 0
$script:Over = $false

$patterns = New-Object System.Collections.Generic.List[object]
function Add-NexusRule { param([string]$Pattern, [string]$Why) $patterns.Add(@{ P = $Pattern; D = $Why }) | Out-Null }
Add-NexusRule ($cmd + '(pkill|killall)(\.exe)?' + $end) 'kills by process name'
Add-NexusRule ($cmd + 'taskkill(\.exe)?[ \t,][^;&|]*[ \t,](//?|-)(im|fi)($|[ \t:,])') 'kills by image name or filter'
Add-NexusRule ($cmd + 'taskkill(\.exe)?[ \t,]+(//?|-)(im|fi)($|[ \t:,])') 'kills by image name or filter'
Add-NexusRule ($cmd + '(stop-process|spps)(\.exe)?[ \t][^;&|]*-(n|na|nam|name|processname)($|[ \t:])') 'kills by process name'
Add-NexusRule ($cmd + 'kill[ \t][^;&|]*-(name|processname)($|[ \t:])') 'kills by process name'
if ($script:IsPwsh) { Add-NexusRule ($cmd + 'kill[ \t][^;&|]*-(n|na|nam)($|[ \t:])') 'kills by process name' }
Add-NexusRule ($cmd + 'kill([ \t]+(-s[ \t]+[a-z0-9]+|-n[ \t]+[0-9]+|-[a-z0-9]+|--))+[ \t]+(-[0-9]+|0|1)($|[ \t;&|)])') 'kills a process group or every process'
Add-NexusRule ($cmd + 'kill[ \t]+(0|1)($|[ \t;&|)])') 'kills a process group or every process'
Add-NexusRule ('(^|[^a-z0-9_-])(get-process|gps)([ \t][^;&|]*)?([|]([^;]*[|])?[ \t]*kill' + $end + '|[|][^;]*((stop-process|spps)' + $end + '|\.kill\(|\.foreach\([ \t]*kill|[{][ \t]*kill' + $end + '|(%|foreach-object|foreach)[ \t]+(-membername[ \t]+)?kill' + $end + '))') 'pipes a process lookup into a kill'
Add-NexusRule '\(lookup\)[^;]*\.(kill\(|foreach\([ \t]*kill)' 'kills the result of a process lookup'
Add-NexusRule '(^|[^a-z0-9_-])(get-process|gps)[^;]*\.foreach\([ \t]*kill' 'kills the result of a process lookup'
Add-NexusRule 'getprocessesbyname[^;]*\.kill\(' 'kills processes found by name'
Add-NexusRule ($cmd + $script:Killers + '[ \t][^;&|]*(\(lookup\)|lookuppid)') 'kills a PID resolved from a name or a port'
Add-NexusRule 'lookuppid[a-z.]*\.(kill\(|foreach\([ \t]*kill)' 'kills a process object taken from a lookup'
Add-NexusRule ('(^|[^a-z0-9_.-])(' + $script:Words + '|lookuppid)([^a-z0-9_;-][^;]*)?[|][ \t]*(stop-process|spps)' + $end) 'pipes a looked-up process into Stop-Process'
Add-NexusRule ($script:Lookup + '[^;]*[|][ \t]*xargs' + $xopts + '(kill|taskkill)' + $end) 'pipes a name or port lookup into xargs kill'
Add-NexusRule ('xargs' + $xopts + '(kill|taskkill)[^;]*<[ \t]*\(lookup\)') 'feeds a name or port lookup to xargs kill'
Add-NexusRule ('(^|[^a-z0-9_-])xargs' + $xopts + '(pkill|killall)' + $end) 'kills by process name through xargs'
Add-NexusRule ($cmd + 'fuser(\.exe)?[ \t]([^;&|]*[ \t])?(-[a-z]*k[a-z]*|--kill)($|[ \t])') 'kills whatever holds a port or file'
Add-NexusRule ($cmd + '((npx|pnpx|bunx|yarn([ \t]+dlx)?|pnpm([ \t]+(dlx|exec))?|bun([ \t]+x)?|npm[ \t]+exec)([ \t]+-[^ \t]*)*[ \t]+)?(kill-port|fkill|fkill-cli)(@[^ \t;&|]*)?($|[ \t;&|)])') 'kills by port or name with a helper package'
Add-NexusRule ($cmd + 'wmic(\.exe)?[ \t][^;&|]*process[^;&|]*[ \t](delete|call[ \t]+terminate)' + $end) 'terminates processes selected by a WMI query'
Add-NexusRule ('(invoke-cimmethod|invoke-wmimethod)[^;]*[ \t]terminate' + $end) 'terminates processes through WMI'
Add-NexusRule 'win32_process[^;]*\.terminate\(' 'terminates processes through WMI'
Add-NexusRule '(win32_process|\(lookup\))[^;]*[|][^;]*(remove-ciminstance|remove-wmiobject)' 'terminates processes through WMI'
Add-NexusRule ($cmd + $script:Killers + '[ \t][^;&|]*\$[{"a-z_].*[ \t]done[ \t]*<[ \t<$"]*\(lookup\)') 'kills a PID resolved from a name or a port'
# No trailing boundary after the lookup word: it could consume the ) before `do`.
Add-NexusRule ('(^|[^a-z0-9_.$-])' + $script:Words + '.*' + $cmd + $script:Killers + '[ \t][^;&|]*(\$_|%%?[a-z])') 'kills a PID resolved earlier from a name or a port'

# A heredoc or here-string opens only in code, not inside a quoted string or a
# comment. The quote state carries from line to line.
$script:OpenStops = [regex]'[\\`''"#()<$]'
$script:HeredocWord = [regex]'\G<<-?[ \t]*["'']?([A-Za-z_][A-Za-z0-9_.-]*)["'']?'
function Find-NexusOpener {
    param([string] $Line)
    $found = $null
    $i = 0
    while ($i -lt $Line.Length) {
        $m = $script:OpenStops.Match($Line, $i)
        if (-not $m.Success) { break }
        $i = $m.Index
        $c = $Line[$i]
        $top = if ($script:State.Count) { $script:State.Peek() } else { [char]' ' }
        if ($top -ceq [char]"'") { if ($c -ceq [char]"'") { [void]$script:State.Pop() }; $i++; continue }
        if (($c -ceq [char]'\' -and -not $script:IsPwsh) -or ($c -ceq [char]'`' -and $script:IsPwsh)) { $i += 2; continue }
        if ($top -ceq [char]'"') {
            if ($c -ceq [char]'"') { [void]$script:State.Pop() }
            elseif ($c -ceq [char]'$' -and $i + 1 -lt $Line.Length -and $Line[$i + 1] -ceq [char]'(') { $script:State.Push([char]'('); $i++ }
            $i++
            continue
        }
        $before = if ($i -gt 0) { $Line[$i - 1] } else { [char]0 }
        if ($c -ceq [char]'#' -and ($i -eq 0 -or $before -ceq [char]' ' -or $before -ceq [char]"`t" -or $before -ceq [char]';')) { break }
        if ($c -ceq [char]"'" -or $c -ceq [char]'"') {
            if ($before -ceq [char]'@' -and $Line.Substring($i + 1).Trim().Length -eq 0) { return @{ Kind = 'herestring'; Delim = [string]$c + '@' } }
            $script:State.Push($c)
        } elseif ($c -ceq [char]'(') { $script:State.Push($c) }
        elseif ($c -ceq [char]')' -and $top -ceq [char]'(') { [void]$script:State.Pop() }
        elseif ($c -ceq [char]'<' -and $before -cne [char]'<' -and $i + 2 -lt $Line.Length -and $Line[$i + 1] -ceq [char]'<' -and $Line[$i + 2] -cne [char]'<') {
            $word = $script:HeredocWord.Match($Line, $i)
            if ($word.Success) {
                $found = @{ Kind = 'heredoc'; Delim = $word.Groups[1].Value }
                $i += $word.Length
                continue
            }
        }
        $i++
    }
    return $found
}

# --- Heredoc and here-string bodies (parity with split_bodies) ---
function Split-NexusBodies {
    param([string] $Text)
    $scan = New-Object System.Text.StringBuilder
    $bodies = New-Object System.Text.StringBuilder
    $pending = New-Object System.Text.StringBuilder
    $body = ''
    $delim = ''
    $keep = $false
    $script:State = New-Object System.Collections.Generic.Stack[char]
    $openers = $Text -match '<<|@["'']'
    foreach ($line in $Text.Split("`n")) {
        if ($body) {
            $t = $line.TrimStart(' ', "`t")
            if ($body -ceq 'heredoc' -and $t -ceq $delim) {
                if ($keep) { [void]$scan.Append($pending) } else { [void]$bodies.Append($pending) }
                [void]$pending.Clear(); $body = ''; continue
            }
            if ($body -ceq 'herestring' -and $t.StartsWith($delim, [System.StringComparison]::Ordinal)) {
                if ($keep -or $t.Substring(2) -match $script:RunAfter) { [void]$scan.Append($pending) } else { [void]$bodies.Append($pending) }
                [void]$pending.Clear(); $body = ''
                [void]$scan.Append($t.Substring(2)).Append("`n")
                continue
            }
            [void]$pending.Append($line).Append("`n")
            continue
        }
        [void]$scan.Append($line).Append("`n")
        $keep = $line -match $script:RunOpen
        if (-not $openers) { continue }
        $open = Find-NexusOpener $line
        if ($open) { $body = $open.Kind; $delim = $open.Delim }
    }
    [void]$scan.Append($pending)
    return @{ Scan = $scan.ToString().TrimEnd("`n"); Bodies = $bodies.ToString().TrimEnd("`n") }
}

# --- Quoted text and comments (parity with mask) ---
$script:DqStops = [regex]'["\\`$]'
$script:ParenStops = [regex]'[\\''"()]'
$script:MaskStops = [regex]'[\\#''"`]'

function Find-NexusQuoteEnd {
    param([string] $S, [int] $From)
    $i = $From
    while ($i -lt $S.Length) {
        $m = $script:DqStops.Match($S, $i)
        if (-not $m.Success) { return -1 }
        $script:Work += $m.Index - $i + 1
        if ($script:Work -gt $script:WorkLimit) { $script:Over = $true; return -1 }
        $i = $m.Index
        $c = $S[$i]
        if ($c -ceq [char]'\' -and -not $script:IsPwsh) { $i += 2; continue }
        if ($c -ceq [char]'`' -and $script:IsPwsh) { $i += 2; continue }
        if ($c -ceq [char]'$' -and $i + 1 -lt $S.Length -and $S[$i + 1] -ceq [char]'(') {
            $i = Find-NexusParenEnd $S ($i + 1)
            if ($i -lt 0) { return -1 }
            $i++
            continue
        }
        if ($c -ceq [char]'"') { return $i }
        $i++
    }
    return -1
}

function Find-NexusParenEnd {
    param([string] $S, [int] $From)
    if ($script:Nest -ge 40) { $script:Over = $true; return -1 }
    $script:Nest++
    $end = Find-NexusParenBody $S $From
    $script:Nest--
    return $end
}

function Find-NexusParenBody {
    param([string] $S, [int] $From)
    $depth = 0
    $i = $From
    while ($i -lt $S.Length) {
        $m = $script:ParenStops.Match($S, $i)
        if (-not $m.Success) { return -1 }
        $script:Work += $m.Index - $i + 1
        if ($script:Work -gt $script:WorkLimit) { $script:Over = $true; return -1 }
        $i = $m.Index
        $c = $S[$i]
        if ($c -ceq [char]'\' -and -not $script:IsPwsh) { $i += 2; continue }
        if ($c -ceq [char]"'") { $i = $S.IndexOf("'", $i + 1); if ($i -lt 0) { return -1 }; $i++; continue }
        if ($c -ceq [char]'"') { $i = Find-NexusQuoteEnd $S ($i + 1); if ($i -lt 0) { return -1 }; $i++; continue }
        if ($c -ceq [char]'(') { $depth++ }
        elseif ($c -ceq [char]')') { $depth--; if ($depth -eq 0) { return $i } }
        $i++
    }
    return -1
}

function Get-NexusSubstitutions {
    param([string] $S, [int] $Level)
    $out = New-Object System.Text.StringBuilder
    $i = 0
    while ($i -lt $S.Length) {
        $m = $script:DqStops.Match($S, $i)
        if (-not $m.Success) { break }
        $i = $m.Index
        $c = $S[$i]
        if ($c -ceq [char]'\' -and -not $script:IsPwsh) { $i += 2; continue }
        if ($c -ceq [char]'`') {
            if ($script:IsPwsh) { $i += 2; continue }
            $e = $S.IndexOf('`', $i + 1)
            if ($e -ge 0) { [void]$out.Append('`').Append((Hide-NexusText $S.Substring($i + 1, $e - $i - 1) ($Level + 1))).Append('` '); $i = $e }
            $i++
            continue
        }
        if ($c -ceq [char]'$' -and $i + 1 -lt $S.Length -and $S[$i + 1] -ceq [char]'(') {
            $e = Find-NexusParenEnd $S ($i + 1)
            # A closed string never holds an unclosed substitution; if one does, the rest is raw.
            if ($e -lt 0) { [void]$out.Append(' ').Append($S.Substring($i)); break }
            [void]$out.Append('$(').Append((Hide-NexusText $S.Substring($i + 2, $e - $i - 2) ($Level + 1))).Append(') '); $i = $e
        }
        $i++
    }
    return $out.ToString()
}

function Get-NexusQuoted {
    param([string] $Content, [char] $Quote, [string] $Before, [string] $After, [int] $Level)
    if ($Before -match 'start-process([ \t]+-filepath)?[ \t]+(pwsh|powershell|cmd|bash|sh|wsl)(\.exe)?([ \t][^;|]*)?$') {  # nexus: console-window-ok regex text that matches a command, not a launch
        $plain = $Content.ToLowerInvariant() -replace '^([ \t]*(-noprofile|-nop|-noninteractive|-noni|-nologo|-command|-c|/c|/k)([ \t]+|$))+', ''
        if ($plain -cnotmatch '[ \t]') { return ' ' + $plain + ' ' }
        return ' ; ' + (Hide-NexusText $plain ($Level + 1)) + ' ; '
    }
    if ($script:RunBefore.IsMatch($Before) -or $script:RunPipe.IsMatch($After)) {
        $plain = $Content
        if ($Quote -ceq [char]'"') { if ($script:IsPwsh) { $plain = $plain.Replace('`', '') } else { $plain = $plain.Replace('\"', '"') } }
        return ' ; ' + (Hide-NexusText $plain ($Level + 1)) + ' ; '
    }
    if ($Before -match 'start-process[^;|]*$') { return ' ' + $Content + ' ' }
    if ($Content -and $Content -cnotmatch '[ \t\n"''()|;&<>`#]') { return $Content }
    if ($Quote -ceq [char]'"') {
        $subs = Get-NexusSubstitutions $Content $Level
        if ($subs) { return $subs }
        return '""'
    }
    return "''"
}

function Hide-NexusText {
    param([string] $S, [int] $Level = 0)
    if ($Level -gt 6) { return $S }
    $out = New-Object System.Text.StringBuilder
    $pos = 0
    while ($pos -lt $S.Length) {
        $m = $script:MaskStops.Match($S, $pos)
        if (-not $m.Success) { break }
        $i = $m.Index
        [void]$out.Append($S, $pos, $i - $pos)
        $c = $S[$i]
        $pos = $i + 1
        if ($c -ceq [char]'\') {
            if ($script:IsPwsh) { [void]$out.Append($c); continue }
            if ($pos -lt $S.Length) {
                # An escaped separator is literal text, not a new command.
                if ('|;&`'.IndexOf($S[$pos]) -ge 0) { [void]$out.Append('_') }
                else { [void]$out.Append($c).Append($S[$pos]) }
                $pos++
            } else {
                [void]$out.Append($c)
            }
            continue
        }
        # A PowerShell backtick escapes one character: it never opens a quote or a command.
        if ($c -ceq [char]'`') {
            if (-not $script:IsPwsh -or $pos -ge $S.Length -or $S[$pos] -ceq [char]"`n") { [void]$out.Append($c); continue }
            if ('|;&`"''(){}'.IndexOf($S[$pos]) -ge 0) { [void]$out.Append('_') } else { [void]$out.Append($S[$pos]) }
            $pos++
            continue
        }
        if ($c -ceq [char]'#') {
            if ($i -eq 0 -or ' ' + "`t`n;" -cmatch [regex]::Escape([string]$S[$i - 1])) {
                $e = $S.IndexOf("`n", $pos)
                $pos = if ($e -lt 0) { $S.Length } else { $e }
            } else {
                [void]$out.Append($c)
            }
            continue
        }
        $e = if ($c -ceq [char]"'") { $S.IndexOf("'", $pos) } else { Find-NexusQuoteEnd $S $pos }
        if ($e -lt 0) { $pos = $i; break }
        $start = [Math]::Max(0, $out.Length - 400)
        $before = $out.ToString($start, $out.Length - $start)
        $after = $S.Substring($e + 1, [Math]::Min(200, $S.Length - $e - 1))
        $cut = $after.IndexOfAny([char[]]";`n")
        if ($cut -ge 0) { $after = $after.Substring(0, $cut) }
        [void]$out.Append((Get-NexusQuoted $S.Substring($pos, $e - $pos) $c $before $after $Level))
        $pos = $e + 1
    }
    if ($pos -lt $S.Length) { [void]$out.Append($S, $pos, $S.Length - $pos) }
    return $out.ToString()
}

# --- One line of ;-separated segments, in lower case (parity with join_lines) ---
function Join-NexusLines {
    param([string] $Text)
    $s = $Text.Replace('\' + "`n", ' ').Replace('`' + "`n", ' ')
    $joined = New-Object System.Text.StringBuilder
    foreach ($line in $s.Split("`n")) {
        [void]$joined.Append($line)
        if ($line -match '([|]|&&)[ \t]*$') { [void]$joined.Append(' ') } else { [void]$joined.Append(' ; ') }
    }
    $s = $joined.ToString()
    if ($s.EndsWith(' ; ')) { $s = $s.Substring(0, $s.Length - 3) }
    $s = $s.ToLowerInvariant()
    # Discarding output writes nothing that a later command could read.
    $s = $s -replace '[0-9&]?>>?[ \t]*/dev/null', ' '
    $s = $s -replace '[0-9&]?>>?[ \t]*\$null', ' '
    $s = $s -replace '[0-9]>&[0-9]', ' ' -replace '>&[0-9]', ' '
    # A separator is its own word however the line is written.
    return $s -replace '(;|&&|[|][|])', ' $1 '
}

# Replace each match, keeping a leading separator the match consumed.
function Edit-NexusWord {
    param([string] $Text, [string] $Pattern, [string] $With)
    $replacement = $With
    return [regex]::Replace($Text, $Pattern, [System.Text.RegularExpressions.MatchEvaluator] {
            param($match)
            $head = $match.Value.Substring(0, 1)
            if ($head -cmatch '[a-z]') { return $replacement }
            return $head + $replacement
        })
}

# Parentheses and backticks that hold a lookup collapse to (lookup).
function Set-NexusLookupMarks {
    param([string] $S)
    $stops = [regex]'[()`]'
    $stack = New-Object System.Collections.Generic.Stack[System.Text.StringBuilder]
    $buf = New-Object System.Text.StringBuilder
    $pos = 0
    while ($pos -lt $S.Length) {
        $m = $stops.Match($S, $pos)
        if (-not $m.Success) { break }
        $i = $m.Index
        [void]$buf.Append($S, $pos, $i - $pos)
        $c = $S[$i]
        $pos = $i + 1
        if ($c -ceq [char]'(') {
            if ($stack.Count -ge 100) { $script:Over = $true; return $S }
            $stack.Push($buf); $buf = New-Object System.Text.StringBuilder; continue
        }
        if ($c -ceq [char]')' -and $stack.Count -gt 0) {
            $inner = $buf.ToString()
            $buf = $stack.Pop()
            if ($inner -cmatch $script:Lookup -and $inner -cnotmatch '^[ \t]*(cat|get-content|gc)[ \t][^|<;]*$') { [void]$buf.Append('(lookup)') } else { [void]$buf.Append('(').Append($inner).Append(')') }
            continue
        }
        if ($c -ceq [char]'`' -and -not $script:IsPwsh) {
            $e = $S.IndexOf('`', $pos)
            if ($e -ge 0) {
                $inner = $S.Substring($pos, $e - $pos)
                if ($inner -cmatch $script:Lookup) { [void]$buf.Append('(lookup)') } else { [void]$buf.Append('`').Append($inner).Append('`') }
                $pos = $e + 1
                continue
            }
        }
        [void]$buf.Append($c)
    }
    if ($pos -lt $S.Length) { [void]$buf.Append($S, $pos, $S.Length - $pos) }
    while ($stack.Count -gt 0) {
        $inner = $buf.ToString()
        $buf = $stack.Pop()
        [void]$buf.Append('(').Append($inner)
    }
    return $buf.ToString()
}

# --- Variables: only the latest assignment counts (parity with track) ---
function Test-NexusSeparator {
    param([string] $Token)
    return ($Token -ceq ';' -or $Token -ceq '&&' -or $Token -ceq '||')
}

function Get-NexusSegmentRest {
    param([string[]] $Parts, [int] $From, [string] $First)
    $rhs = New-Object System.Text.StringBuilder $First
    for ($k = $From; $k -lt $Parts.Length -and -not (Test-NexusSeparator $Parts[$k]); $k++) {
        [void]$rhs.Append(' ').Append($Parts[$k])
    }
    return $rhs.ToString().TrimStart()
}

# Files that a command with a lookup writes.
function Get-NexusLookupFiles {
    param([string] $Text)
    $files = New-Object System.Collections.Generic.HashSet[string]
    foreach ($segment in $Text.Split(';')) {
        if ($segment -cnotmatch $script:Lookup) { continue }
        foreach ($m in $script:Writer.Matches($segment)) {
            $name = $m.Groups[6].Value
            if ($name.Length -gt 1) { [void]$files.Add($name) }
            if ($files.Count -gt 50) { $script:Over = $true; return , $files }
        }
    }
    return , $files
}

# The whole name: log is not named by logs/server.pid.
function Test-NexusNamesFile {
    param([string] $Text, [System.Collections.Generic.HashSet[string]] $Files)
    foreach ($file in $Files) {
        if ($Text -cmatch ('(^|[^a-z0-9_-])' + [regex]::Escape($file) + '($|[^a-z0-9_./-])')) { return $true }
    }
    return $false
}

# Variables the session child or a lookup filled read as ownpid or lookuppid.
function Get-NexusUses {
    param([string] $Text, [hashtable] $Kind)
    if ($Text.IndexOf('$') -lt 0) { return $Text }
    return $script:Variable.Replace($Text, [System.Text.RegularExpressions.MatchEvaluator] {
            param($match)
            $state = $Kind[$match.Groups[1].Value]
            if ($state -ceq 'own') { return 'ownpid' }
            if ($state -ceq 'taint') { return 'lookuppid' }
            return $match.Value
        })
}
$script:Variable = [regex]'\$[{]?([a-z_][a-z0-9_]*)(\[[@*0-9]*\])?[}]?'

# A copy of a variable carries what that variable holds.
function Set-NexusKind {
    param([hashtable] $Kind, [string] $Name, [string] $Rhs, [System.Collections.Generic.HashSet[string]] $Files)
    $value = Get-NexusUses $Rhs $Kind
    $words = $value -replace '\((cat|get-content|gc)[ \t][^()|<;]*\)', '(file)'
    if ($Rhs -cmatch '^[ \t]*(\$!|start-process)') { $Kind[$Name] = 'own' }  # nexus: console-window-ok regex text that matches a command, not a launch
    elseif ($words -cmatch $script:Lookup -or $words -cmatch 'lookuppid' -or (Test-NexusNamesFile $value $Files)) { $Kind[$Name] = 'taint' }
    elseif ($value -cmatch '^[ \t]*ownpid') { $Kind[$Name] = 'own' }
    else { $Kind[$Name] = 'other' }
}

function Resolve-NexusVariables {
    param([string] $Text)
    $kind = @{}
    foreach ($m in [regex]::Matches($Text, 'foreach[ \t]*\([ \t]*\$([a-z_][a-z0-9_]*)[ \t]+in[ \t]([^{;]*)')) {
        if ($m.Groups[2].Value -cmatch $script:Lookup) { $kind[$m.Groups[1].Value] = 'taint' }
    }
    $files = Get-NexusLookupFiles $Text
    $s = Set-NexusLookupMarks $Text
    [string[]] $parts = $s -split '[ \t]+'
    $out = New-Object System.Text.StringBuilder
    $seen = $false
    for ($i = 0; $i -lt $parts.Length; $i++) {
        $part = $parts[$i]
        if (Test-NexusSeparator $part) { $seen = $false }
        if ($part -cmatch $script:Lookup) { $seen = $true }
        $next = if ($i + 1 -lt $parts.Length) { $parts[$i + 1] } else { '' }
        if ($part -cmatch '^[({]*\$?[a-z_][a-z0-9_]*[+]?=') {
            $head = $Matches[0]
            $name = $head -replace '[^a-z0-9_]', ''
            Set-NexusKind $kind $name (Get-NexusSegmentRest $parts ($i + 1) $part.Substring($head.Length)) $files
        } elseif ($part -cmatch '^\$[a-z_][a-z0-9_]*$' -and $next -cmatch '^=($|[^=])') {
            Set-NexusKind $kind $part.Substring(1) (Get-NexusSegmentRest $parts ($i + 2) $next.Substring(1)) $files
            [void]$out.Append(' ').Append($part)
            continue
        } elseif ($part -ceq 'for' -and $i + 2 -lt $parts.Length -and $parts[$i + 2] -ceq 'in') {
            Set-NexusKind $kind $next (Get-NexusSegmentRest $parts ($i + 3) '') $files
        } elseif ($part -ceq 'read' -or $part -ceq 'mapfile' -or $part -ceq 'readarray') {
            $k = $i + 1
            while ($k -lt $parts.Length -and $parts[$k].StartsWith('-')) { $k++ }
            if ($k -lt $parts.Length) {
                $name = $parts[$k] -replace '[^a-z0-9_]', ''
                $rhs = Get-NexusUses (Get-NexusSegmentRest $parts ($k + 1) '') $kind
                if ($name -and ($seen -or $rhs -cmatch $script:Lookup -or $rhs -cmatch 'lookuppid' -or (Test-NexusNamesFile $rhs $files))) { $kind[$name] = 'taint' }
            }
        }
        $part = Get-NexusUses $part $kind
        [void]$out.Append(' ').Append($part)
    }
    if ($out.Length -gt 0) { return $out.ToString(1, $out.Length - 1) }
    return ''
}

# A file a lookup wrote, named again by a kill, carries the looked-up PIDs.
function Test-NexusKillNames {
    param([string] $Segment, [System.Collections.Generic.HashSet[string]] $Files)
    if ($Segment -cnotmatch ('(^|[^a-z0-9_-])' + $script:Killers + '($|[^a-z0-9_-])')) { return $false }
    return (Test-NexusNamesFile $Segment $Files)
}

function Test-NexusViaFile {
    param([string] $Text)
    $files = New-Object System.Collections.Generic.HashSet[string]
    foreach ($segment in $Text.Split(';')) {
        if (Test-NexusKillNames $segment $files) { return $true }
        if ($segment -cnotmatch $script:Lookup) { continue }
        foreach ($m in $script:Writer.Matches($segment)) {
            $name = $m.Groups[6].Value
            if ($name.Length -gt 1) { [void]$files.Add($name) }
            if ($files.Count -gt 50) { $script:Over = $true; return $false }
            if (Test-NexusKillNames $segment.Substring($m.Index + $m.Length) $files) { return $true }
        }
    }
    return $false
}

# A match that runs out of time blocks (fail closed).
function Get-NexusVerdict {
    param([string] $Text, [switch] $Prose)
    $script:Work = 0; $script:Nest = 0; $script:Over = $false
    # Written content is prose, where an apostrophe is not a quote.
    $t = Join-NexusLines $(if ($Prose) { $Text } else { Hide-NexusText $Text })
    if ($script:IsPwsh) { $t = Edit-NexusWord $t '(^|[;&|({][ \t]*)ps[ \t]' 'get-process ' }
    $t = $t -replace 'get-process[ \t]+-id([ \t]|:)', 'get-processbyid ' -replace 'gps[ \t]+-id([ \t]|:)', 'get-processbyid '
    $t = $t + ' '
    $t = $t -replace 'pkill[ \t]+(-0|-l|--help|--version)[ \t]', 'probe-check '
    $t = $t -replace 'killall[ \t]+(-0|-l|--help|--version)[ \t]', 'probe-check '
    $t = $t -replace 'kill[ \t]+(-0|-l|--help|--version)[ \t]', 'probe-check '
    $t = Edit-NexusWord $t '(^|[^a-z0-9_-])ps([ \t]+-o[ \t]+[^ \t;&|]+)?[ \t]+-p[ \t]+[^ \t;&|]+' 'psbyid'
    $t = Edit-NexusWord $t '(^|[^a-z0-9_-])(command[ \t]+-v|which|type)[ \t]+(pkill|killall|taskkill|fuser|kill)' 'lookup-name'
    $t = Resolve-NexusVariables $t
    # A parent the session owns: its child, itself, a PID above 1, or a variable
    # that no lookup set.
    $t = [regex]::Replace($t, 'pkill[ \t]+(-(sig)?(term|kill|hup|int|quit|usr1|usr2|[0-9]+)[ \t]+)*-p[ \t]+(ownpid|\$\$|\$!|\$[{]?[a-z_][a-z0-9_]*[}]?|[2-9]|[1-9][0-9]+)(?=[ \t]*($|[;&|]))', 'pkill-children ')
    if ($script:Over) { return 'could not be checked in time' }
    # A PID read out of a file is not a looked-up value; Test-NexusViaFile covers the rest.
    $ruled = $t -replace '\((get-content|gc|cat)[ \t][^()|]*\)', '(file)'
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    foreach ($entry in $patterns) {
        $left = 4000 - $clock.ElapsedMilliseconds
        if ($left -le 0) { return 'could not be checked in time' }
        try {
            if ([regex]::IsMatch($ruled, $entry.P, [System.Text.RegularExpressions.RegexOptions]::None, [TimeSpan]::FromMilliseconds($left))) { return $entry.D }
        } catch [System.Text.RegularExpressions.RegexMatchTimeoutException] {
            return 'could not be checked in time'
        }
    }
    if (Test-NexusViaFile $t) { return 'kills PIDs a lookup wrote to a file' }
    if ($script:Over) { return 'could not be checked in time' }
    return $null
}

$parts = Split-NexusBodies $command
# Length in characters (code points): the .sh sibling counts the same.
$characters = $parts.Scan.Length - [regex]::Matches($parts.Scan, '[\uDC00-\uDFFF]').Count
if ($characters -gt 50000) { $match = 'could not be checked in time' }
else { $match = Get-NexusVerdict $parts.Scan }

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
    $bodyMatch = Get-NexusVerdict $parts.Bodies -Prose
    if ($bodyMatch) {
        Write-NexusMessage "NOTE: written file content names a command that $bodyMatch. It is not run here, so the write is allowed."
    }
}
exit 0
