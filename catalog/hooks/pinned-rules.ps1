<#
.SYNOPSIS
    PowerShell parity for pinned-rules.sh.

.DESCRIPTION
    Pinned Rules - UserPromptSubmit and SessionStart hook for Claude Code.
    Part of Nexus-Hub (v4.16.0). See pinned-rules.sh for the full contract.

    UserPromptSubmit: a prompt starting with `#pin ` (case-insensitive) pins the
    rest of its first line as a rule in a per-session store. A rule matching a
    secret pattern is not stored. SessionStart with source `compact` prints the
    stored rules as plain facts; any other source prints nothing.

    Store: $env:NEXUS_HUB_HOME or ~/.nexus-hub, then state/pins/<session_id>.txt,
    outside any repository. On Windows the directory inherits the user-profile
    ACL; no extra ACL is applied. Pins never leave the machine. Files are written
    as UTF-8 without a BOM (Set-Content -Encoding utf8 would add one on 5.1).

.NOTES
    Disable by name:  $env:NEXUS_DISABLED_HOOKS = "pinned-rules"
    Skip advisory:    $env:NEXUS_HOOK_PROFILE = "minimal"
    Always exits 0: a hook failure must never block the user's prompt.
#>

$ErrorActionPreference = "SilentlyContinue"
$hookName = "pinned-rules"

$disabled = ($env:NEXUS_DISABLED_HOOKS -split ",") | ForEach-Object { $_.Trim() }
if ($disabled -contains $hookName) { exit 0 }
if ($env:NEXUS_HOOK_PROFILE -eq "minimal") { exit 0 }

$maxOutput = 10000
$maxAgeDays = 7
$maxRuleChars = 1000
$utf8 = New-Object System.Text.UTF8Encoding($false)

# Nexus-Hub source label: every message this hook prints starts with the tag.
$script:NexusTag = "[Nexus-Hub: $hookName]"
# Print the tag and the message to stdout (context the agent reads); every
# further line is printed as is. Bytes are written as UTF-8 regardless of the
# console code page, so a non-ASCII rule round-trips.
function Write-NexusMessage {
    param([string]$Message, [string[]]$More = @())
    $text = "$script:NexusTag $Message"
    foreach ($line in $More) { $text += "`n" + $line }
    $bytes = $utf8.GetBytes($text + "`n")
    $stream = [Console]::OpenStandardOutput()
    $stream.Write($bytes, 0, $bytes.Length)
    $stream.Flush()
}

function Remove-StalePins {
    $cutoff = (Get-Date).AddDays(-$maxAgeDays)
    Get-ChildItem -LiteralPath $pinDir -Filter "*.txt" -File | Where-Object { $_.LastWriteTime -lt $cutoff } | Remove-Item -Force
}

# Secret patterns: a copy of SECRET_PATTERNS in secret-scan.sh. Keep in step.
$secretPatterns = @(
    @('AKIA[0-9A-Z]{16}', 'AWS Access Key ID'),
    @('sk-[a-zA-Z0-9]{20,}', 'API key (sk- prefix)'),
    @('sk-ant-[A-Za-z0-9_-]{20,}', 'Anthropic API key'),
    @('AIza[0-9A-Za-z_-]{35}', 'Google API key'),
    @('ghp_[a-zA-Z0-9]{36,}', 'GitHub Personal Access Token'),
    @('gho_[a-zA-Z0-9]{36,}', 'GitHub OAuth Token'),
    @('ghs_[a-zA-Z0-9]{36,}', 'GitHub Server Token'),
    @('ghr_[a-zA-Z0-9]{36,}', 'GitHub Refresh Token'),
    @('xoxb-[0-9a-zA-Z-]{20,}', 'Slack Bot Token'),
    @('xoxp-[0-9a-zA-Z-]{20,}', 'Slack User Token'),
    @('xoxa-[0-9a-zA-Z-]{20,}', 'Slack App Token'),
    @('-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----', 'private key')
)
$assignRe = "(?i)(password|secret|token|api_key|apikey|auth_token|access_token)\s*[:=]\s*[`"'][^`"']{8,}"
$assignUnquotedRe = "(?i)[A-Za-z0-9_]*(key|token|secret|password)[A-Za-z0-9_]*=[^\s`"']{16,}"

function Get-SecretMatch([string]$text) {
    foreach ($entry in $secretPatterns) {
        if ([regex]::IsMatch($text, $entry[0])) { return $entry[1] }
    }
    if ([regex]::IsMatch($text, $assignRe)) { return "password, secret, or token assignment" }
    if ([regex]::IsMatch($text, $assignUnquotedRe)) { return "unquoted key, secret, or token assignment" }
    return $null
}

# Read the payload as UTF-8 regardless of the console code page.
$raw = ""
try {
    if ([Console]::IsInputRedirected) {
        $reader = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), $utf8)
        $raw = $reader.ReadToEnd()
    }
} catch { exit 0 }
if ([string]::IsNullOrWhiteSpace($raw)) { exit 0 }

# Early exit before parsing: only a payload that mentions a pin or a compact
# source can need work.
if (-not [regex]::IsMatch($raw, '(?i)#pin|"compact"')) { exit 0 }

try { $payload = $raw | ConvertFrom-Json } catch { exit 0 }
if ($null -eq $payload) { exit 0 }

function Get-Field([string]$name) {
    $value = $payload.$name
    if ($value -is [string]) { return $value }
    return ""
}

$hookEvent = Get-Field "hook_event_name"
$sessionId = Get-Field "session_id"
if (-not [regex]::IsMatch($sessionId, '\A[A-Za-z0-9_-]+\z')) { exit 0 }

$base = $env:NEXUS_HUB_HOME
if (-not $base) {
    $homeDir = if ($env:USERPROFILE) { $env:USERPROFILE } else { $env:HOME }
    if (-not $homeDir) { exit 0 }
    $base = Join-Path $homeDir ".nexus-hub"
}
$pinDir = Join-Path (Join-Path $base "state") "pins"
$store = Join-Path $pinDir ($sessionId + ".txt")

if ($hookEvent -eq "UserPromptSubmit") {
    $prompt = Get-Field "prompt"
    $lead = $prompt.TrimStart()
    $nl = $lead.IndexOf("`n")
    if ($nl -ge 0) { $lead = $lead.Substring(0, $nl) }
    $lead = $lead.TrimEnd("`r")
    if ($lead -notmatch '^#[Pp][Ii][Nn]\s+(.*)$') { exit 0 }
    $rule = $Matches[1].TrimEnd()
    if (-not $rule) { exit 0 }

    if ($rule.Length -gt $maxRuleChars) {
        Write-NexusMessage "A pin was not saved: the rule is longer than $maxRuleChars characters. Pin a shorter rule."
        exit 0
    }
    $found = Get-SecretMatch $rule
    if ($found) {
        Write-NexusMessage "A pin was not saved: the text matches a secret pattern ($found). Secrets are never stored in the pin store."
        exit 0
    }
    $saved = $false
    try {
        [void][System.IO.Directory]::CreateDirectory($pinDir)
        $bytes = $utf8.GetBytes($rule + "`n")
        $stream = New-Object System.IO.FileStream($store, [System.IO.FileMode]::Append, [System.IO.FileAccess]::Write, [System.IO.FileShare]::ReadWrite)
        try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
        $saved = $true
    } catch { $saved = $false }
    if (-not $saved) {
        Write-NexusMessage "The pin was not saved: the pin store could not be written."
        exit 0
    }
    Remove-StalePins
    Write-NexusMessage "Pinned rule recorded for this session: $rule"
    exit 0
}

if ($hookEvent -eq "SessionStart") {
    if ((Get-Field "source") -ne "compact") { exit 0 }
    if (-not (Test-Path -LiteralPath $store -PathType Leaf)) { exit 0 }
    $seen = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::Ordinal)
    $rules = New-Object System.Collections.Generic.List[string]
    $text = [System.IO.File]::ReadAllText($store, $utf8)
    foreach ($line in ($text -split "`n")) {
        $line = $line.TrimEnd("`r")
        if ($line.Trim().Length -eq 0) { continue }
        if (-not $seen.Add($line)) { continue }
        $rules.Add($line)
    }
    if ($rules.Count -eq 0) { exit 0 }
    $header = "Rules the user pinned earlier in this session, restored after compaction:"
    $size = $script:NexusTag.Length + 1 + $header.Length
    $body = New-Object System.Collections.Generic.List[string]
    $omitted = 0
    foreach ($line in $rules) {
        if (($size + $line.Length + 3 + 90) -gt $maxOutput) { $omitted++ }
        else { $body.Add("- " + $line); $size += $line.Length + 3 }
    }
    if ($omitted -gt 0) {
        $body.Add("- ($omitted more pinned rules omitted to stay within the context size limit)")
    }
    Write-NexusMessage $header $body.ToArray()
    Remove-StalePins
}
exit 0
