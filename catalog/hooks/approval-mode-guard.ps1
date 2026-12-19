<#
.SYNOPSIS
    PowerShell parity for approval-mode-guard.sh.

.DESCRIPTION
    PreToolUse hook that blocks an agent tool call which changes the approval mode
    or writes the files that hold it: `nexus-hub settings set|reset|remove-override`
    for approvals or posture, a write through approval_mode.py, a change to
    approvals.json, approvals-counter.dat, runs/.secret or settings-panel-token.json,
    or setting NEXUS_SETTINGS_PANEL_NONCE. A file-write tool aimed at one of those
    files is blocked the same way. Since v4.16.8 it also blocks a change to what decides
    whether the live relay believes a grant: live-effort/control, live-effort/claude-*,
    codex-* and runtime-*, live-approvals.json, out/liveEffortProxy.js and out/grants.js,
    and the editor settings claudeCode.claudeProcessWrapper and chatgpt.cliExecutable.

    This is a declared exception to docs/policy/permission-mode-contract.md: it does
    NOT step aside under permission_mode "bypassPermissions", because it protects the
    switch that decides friction. It does not honor NEXUS_HOOK_PROFILE=minimal or
    NEXUS_DISABLED_HOOKS. Contract: docs/policy/approval-modes.md.

.NOTES
    Mirrors the .sh implementation so Windows users who run hooks through
    PowerShell get the same guardrail. Exit 2 blocks; exit 0 allows.
#>

$ErrorActionPreference = "Continue"

$script:NexusTag = "[Nexus-Hub: approval-mode-guard]"

# The one emitter: every message starts with the Nexus-Hub source label. The guard
# only ever prints fixed text, so no echoed value can forge a second tagged line.
function Write-NexusMessage {
    param([string]$Message)
    [Console]::Error.WriteLine("$script:NexusTag $Message")
}

function Stop-Blocked {
    param([string]$Message)
    Write-NexusMessage "BLOCKED: $Message"
    Write-NexusMessage "Change the approval mode yourself in a terminal (nexus-hub settings set approvals <mode>) or in the Nexus Hub settings panel; an agent session may not."
    exit 2
}

# Fast mode raises cost, so an agent session may not turn it on: it is blocked the same way, with its own advice.
function Stop-BlockedFast {
    param([string]$Message)
    Write-NexusMessage "BLOCKED: $Message"
    Write-NexusMessage "Turn Fast mode on yourself in a terminal (nexus-hub settings set fast on) or in the Nexus Hub settings panel; an agent session may not."
    exit 2
}

# The live relay (v4.16.8): a looser Fast or approval value reaches open chats only through a grant signed in the
# extension host, so an agent that could swap the public key, drop a record, point a launch setting at its own
# program or edit the relay would defeat the check. These paths are blocked like the mode files.
function Stop-BlockedLive {
    param([string]$Message)
    Write-NexusMessage "BLOCKED: $Message"
    Write-NexusMessage "Change the live relay settings yourself in the Nexus Hub settings panel; an agent session may not."
    exit 2
}

if (-not [Console]::IsInputRedirected) { exit 0 }
# Hook payloads are UTF-8 whatever the console code page is: decode the raw handle.
$hookUtf8 = New-Object System.Text.UTF8Encoding($false)
$inputText = (New-Object System.IO.StreamReader([Console]::OpenStandardInput(), $hookUtf8, $true)).ReadToEnd()
# Windows PowerShell 5.1 without a console drains the raw handle into [Console]::In.
if (-not $inputText) { $inputText = [Console]::In.ReadToEnd() }
$utf8Writer = New-Object System.IO.StreamWriter([Console]::OpenStandardError(), $hookUtf8); $utf8Writer.AutoFlush = $true; [Console]::SetError($utf8Writer)
if (-not $inputText) { exit 0 }

$toolName = ""
$command = ""
$filePath = ""
$toolText = ""
$parsed = $false
try {
    $payload = $inputText | ConvertFrom-Json -ErrorAction Stop
    if ($payload -is [pscustomobject]) {
        $parsed = $true
        if ($payload.tool_name -is [string]) { $toolName = $payload.tool_name }
        $toolInput = $payload.tool_input
        if ($toolInput -is [pscustomobject]) {
            if ($toolInput.command -is [string]) { $command = $toolInput.command }
            if ($toolInput.file_path -is [string] -and $toolInput.file_path) { $filePath = $toolInput.file_path }
            elseif ($toolInput.path -is [string]) { $filePath = $toolInput.path }
            $texts = @()
            if ($toolInput.content -is [string]) { $texts += $toolInput.content }
            if ($toolInput.new_string -is [string]) { $texts += $toolInput.new_string }
            if ($toolInput.old_string -is [string]) { $texts += $toolInput.old_string }
            if ($toolInput.edits -is [System.Array]) { foreach ($edit in $toolInput.edits) { if ($edit -is [pscustomobject]) { if ($edit.new_string -is [string]) { $texts += $edit.new_string }; if ($edit.old_string -is [string]) { $texts += $edit.old_string } } } }
            $toolText = ($texts -join " ") -replace "[\r\n]+", " "
        }
    }
} catch { $parsed = $false }
# A payload that cannot be parsed is searched as raw text, so a plainly
# mode-changing command in it still blocks while unrelated work is not stopped.
if (-not $parsed) { $command = $inputText }

function Get-Slashed { param([string]$Value) return ($Value -replace '\\', '/') }

# runs/git-grants holds the git guard's sealed one-time grants (v4.15.28): only the user-prompt
# hook may write one, so an agent tool call that changes it is blocked like the secret itself.
$protected = '(approvals\.json|approvals-counter.dat|runs/\.secret|runs/git-grants|settings-panel-token\.json)'
# session-defaults.json carries fastMode for the relay; preferences.json carries default_fast: either one turns Fast on.
$fastFiles = '(session-defaults\.json|nexus-hub/preferences\.json)'
# v4.16.8: the live relay's trust paths and the editor launch settings that start it.
$liveFiles = '(live-effort/(control|runtime-|claude-|codex-)|live-effort/?([^A-Za-z0-9_/.-]|$)|live-effort[. ]+(/|$)|\.nexus-hub[^\s]*~[0-9]|live-approvals\.json|\.nexus-hub/scripts/lib/settings_control/catalog\.json|nexus-hub\.nexus-hub-settings-)'
# Writes a script can make without any of the shell verbs above (node, python, .NET), and a redirect to a bare file name.
$writeApis = '(writeFileSync|writeFile|appendFile|copyFile|copyFileSync|cpSync|linkSync|symlinkSync|renameSync|unlinkSync|rmSync|createWriteStream|os\.replace|os\.rename|os\.remove|shutil\.|WriteAllText|WriteAllBytes|\.write\()'
# Programs that write a file without a verb from the list above (downloads, archives, links, in-place editors).
$writeCmds = '(^|[^A-Za-z0-9_-])(curl|wget|link|mklink|fsutil|xcopy|robocopy|tar|unzip|rsync|7z|perl|patch)([^A-Za-z0-9_-]|$)'
$redirectAny = '(^|[^0-9&>])>>?([^&]|$)'
$liveKeys = '(claudeCode\.claudeProcessWrapper|chatgpt\.cliExecutable)'
$mutation = '(^|[^A-Za-z0-9_-])(rm|rmdir|del|erase|mv|move|move-item|cp|copy|copy-item|ren|rename|rename-item|remove-item|set-content|add-content|out-file|new-item|clear-content|tee|truncate|dd|install|ni|ri|mi|sc|ac|shred|unlink|ln|chmod|attrib|icacls|write_text|write_bytes)([^A-Za-z0-9_-]|$)'

if ($command) {
    $cmd = Get-Slashed $command
    if ($cmd -match '(nexus-hub(\.cmd|\.ps1)?|nexus_hub_cli\.py)[^;&|]*\ssettings\s[^;&|]*(set|reset|remove-override)\s[^;&|]*(approvals|posture)') {
        Stop-Blocked "this command changes the approvals or posture setting"
    }
    # Quotes are dropped first, so settings set 'fast' on is read as settings set fast on.
    $cmdBare = $cmd -replace '["'']', ''
    if ($cmdBare -match '(nexus-hub(\.cmd|\.ps1)?|nexus_hub_cli\.py)[^;&|]*\ssettings\s[^;&|]*(set|reset|remove-override)\s+([^;&|]*\s)?fast([^A-Za-z0-9_-]|$)') {
        Stop-BlockedFast "this command changes the Fast mode setting"
    }
    # A bare preferences.json counts when the same command names the hub folder (cd ~/.nexus-hub; ... > preferences.json).
    if (($cmd -match $fastFiles) -or (($cmd -match 'preferences\.json') -and ($cmd -match '(\.nexus-hub|NEXUS_HUB_HOME)'))) {
        if (($cmd -match $mutation) -or ($cmd -match ">>?\s*\S*($fastFiles|preferences\.json)") -or ($cmd -match 'sed\s+-i') -or ($cmd -match "open\([^)]*['""][wax+]")) {
            Stop-BlockedFast "this command changes a file that holds the Nexus Fast value"
        }
    }
    if ($cmd -match $liveFiles) {
        if (($cmd -match $mutation) -or ($cmd -match $writeApis) -or ($cmd -match $writeCmds) -or ($cmd -match $redirectAny) -or ($cmd -match 'sed\s+-i') -or ($cmd -match "open\([^)]*['""][wax+]")) {
            Stop-BlockedLive "this command changes a file that decides whether the live relay believes a grant"
        }
    }
    if ($cmd -match $liveKeys) {
        if (($cmd -match $mutation) -or ($cmd -match $writeApis) -or ($cmd -match '>>?\s*\S*\.json') -or ($cmd -match 'sed\s+-i') -or ($cmd -match "open\([^)]*['""][wax+]") -or ($cmd -match '(config|settings)\s+(update|set)|jq\s')) {
            Stop-BlockedLive "this command changes the editor setting that starts the live relay"
        }
    }
    if (($cmd -match 'approval_mode') -and ($cmd -match '(init-default|init_default|\.write\(|(import|from)\s+approval_mode)')) {
        Stop-Blocked "this command writes the approval mode through approval_mode.py"
    }
    if ($cmd -match $protected) {
        if (($cmd -match $mutation) -or ($cmd -match ">>?\s*\S*$protected") -or ($cmd -match 'sed\s+-i') -or ($cmd -match "open\([^)]*['""][wax+]")) {
            Stop-Blocked "this command changes a file that holds the approval mode or its seal"
        }
    }
    if ($cmd -match 'NEXUS_SETTINGS_PANEL_NONCE') {
        Stop-Blocked "this command sets the settings panel nonce"
    }
}

$writeTools = @('Write', 'Edit', 'MultiEdit', 'NotebookEdit', 'ApplyPatch', 'apply_patch', 'write_file', 'edit_file', 'create_file', 'str_replace_editor')
if (($writeTools -contains $toolName) -and $filePath) {
    $target = Get-Slashed $filePath
    $hubHome = if ($env:NEXUS_HUB_HOME) { (Get-Slashed $env:NEXUS_HUB_HOME) } else { $null }
    $inHome = ($target -match '(^|/)\.nexus-hub/') -or ($hubHome -and $target.StartsWith("$hubHome/", [System.StringComparison]::OrdinalIgnoreCase))
    if (($target -match '(^|/)runs/(\.secret$|git-grants/)') -or (($target -match '(^|/)(approvals\.json|approvals-counter.dat|settings-panel-token\.json)$') -and $inHome)) {
        Stop-Blocked "refusing to write a file that holds the approval mode or its seal"
    }
    if (($target -match '(^|/)(session-defaults\.json|preferences\.json)$') -and $inHome) {
        Stop-BlockedFast "refusing to write a file that holds the Nexus Fast value"
    }
    # Dot segments and doubled slashes are collapsed first, so a spelled-out detour reads as the real path.
    $targetN = $target
    try { $targetN = Get-Slashed ([System.IO.Path]::GetFullPath($filePath)) } catch { $targetN = $target }
    # A trailing dot or space on a folder name and a Windows short name (LIVE-E~1) reach the same folder.
    $targetN = (($targetN -replace '[. ]+/', '/') -replace '[. ]+$', '')
    $textN = (($toolText -replace '\\', '/') -replace '/+', '/')
    if (($targetN -match '(^|/)\.nexus-hub/.*~[0-9]') -or ($targetN -match '(^|/)nexus-hub\.nexus-hub-settings-[^/]*/') -or ($targetN -match '(^|/)live-effort/(control|runtime-|claude-|codex-)') -or ($targetN -match '(^|/)live-effort/?$') -or ($targetN -match '(^|/)live-approvals\.json$') -or ($targetN -match '(^|/)\.nexus-hub/scripts/lib/settings_control/catalog\.json$')) {
        Stop-BlockedLive "refusing to write a file that decides whether the live relay believes a grant"
    }
    # An editor settings file: refuse an edit that names the launch settings the relay starts from.
    if (($target -match '(^|/)settings\.json$') -and (($toolText -match $liveKeys) -or ($textN -match $liveFiles))) {
        Stop-BlockedLive "refusing to write the editor setting that starts the live relay"
    }
}

exit 0
