<#
.SYNOPSIS
    PowerShell parity for secret-scan.sh.

.DESCRIPTION
    PreToolUse hook (Write, Edit) that scans the content being written for
    credential-shaped material and BLOCKS (exit 2) when it finds any. Exits 0 when
    the content is clean.

    Detected patterns (same set as the .sh sibling):
      AWS access keys     (AKIA...)
      OpenAI/Stripe keys  (sk-...)
      GitHub tokens       (ghp_..., gho_..., ghs_..., ghr_...)
      Slack tokens        (xoxb-..., xoxp-..., xoxa-...)
      Private keys        (BEGIN RSA / EC / PKCS#8 / OPENSSH PRIVATE KEY)
      Generic secrets     (password/secret/token assignments with 8+ char values)

.NOTES
    This hook BLOCKS, so it mirrors the .sh sibling's contract exactly: the same
    pattern set, the same false-positive exclusions, the same stderr report shape,
    and the same exit 2. Do not soften it without changing the .sh in lockstep.

    PowerShell parses JSON natively, so this version always scans. The bash
    version uses `jq`, falls back to Python 3 without it (v4.13.6, AR-02; it
    previously allowed every write on a host without jq), and blocks when it has
    neither, a case that cannot arise here.

    It reports only the CATEGORY of each finding, never the matched value, so the
    hook's own output cannot become the leak.
#>

$ErrorActionPreference = "Continue"

# Read Settings on every invocation. Only an exact JSON false disables a guard.
function Test-NexusGuardrailDisabled {
    param([string]$Key)
    $guardHome = if ($env:HOME) { $env:HOME } else { $env:USERPROFILE }
    if (-not $guardHome) { return $false }
    try {
        $guardFile = Join-Path $guardHome '.nexus-hub/guardrails.json'
        if (-not (Test-Path -LiteralPath $guardFile -PathType Leaf)) { return $false }
        # PowerShell 7 unwraps a one-element JSON array into its object, so require a top-level object first.
        $guardText = (Get-Content -LiteralPath $guardFile -Raw -ErrorAction Stop).TrimStart([char]0xFEFF, ' ', "`t", "`r", "`n")
        if (-not $guardText.StartsWith('{')) { return $false }
        $guardSettings = $guardText | ConvertFrom-Json -ErrorAction Stop
        if ($guardSettings -isnot [pscustomobject]) { return $false }
        $guardProperty = $guardSettings.PSObject.Properties | Where-Object { $_.Name -ceq $Key } | Select-Object -First 1
        return ($null -ne $guardProperty -and $guardProperty.Value -is [bool] -and -not $guardProperty.Value)
    } catch { return $false }
}
if (Test-NexusGuardrailDisabled -Key "scan_secrets") { exit 0 }

# --- Nexus-Hub source label (v4.14.8) ---
# Every message this hook prints starts with the tag, so a reader can tell a
# Nexus-Hub message from a harness message. The hook name in the tag is the
# NEXUS_DISABLED_HOOKS value. Decision record:
# docs/decisions/implemented/tooling/2026-10-30-hook-messages-name-nexus-hub.md
$script:NexusTag = "[Nexus-Hub: secret-scan]"
# Make CR, LF, ESC and the other C0 control characters in an echoed value
# visible, so a file name or command cannot start a forged tagged line.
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
# Print the tag and the message to stderr; every further line is printed as is.
function Write-NexusMessage {
    param([string]$Message, [string[]]$More = @())
    [Console]::Error.WriteLine("$script:NexusTag $Message")
    foreach ($line in $More) { [Console]::Error.WriteLine($line) }
}

# --- Read JSON from stdin ---
if (-not [Console]::IsInputRedirected) { exit 0 }
# Hook payloads are UTF-8 whatever the console code page is (WN-37): decode the raw
# handle and reply through UTF-8 writers rather than calling SetConsoleCP.
$hookUtf8 = New-Object System.Text.UTF8Encoding($false)
$raw = (New-Object System.IO.StreamReader([Console]::OpenStandardInput(), $hookUtf8, $true)).ReadToEnd()
# Windows PowerShell 5.1 without a console drains the raw handle into [Console]::In.
if (-not $raw) { $raw = [Console]::In.ReadToEnd() }
# Nexus Settings guard switches apply in every host permission mode.
$utf8Writer = New-Object System.IO.StreamWriter([Console]::OpenStandardOutput(), $hookUtf8); $utf8Writer.AutoFlush = $true; [Console]::SetOut($utf8Writer)
$utf8Writer = New-Object System.IO.StreamWriter([Console]::OpenStandardError(), $hookUtf8); $utf8Writer.AutoFlush = $true; [Console]::SetError($utf8Writer)
if (-not $raw) { exit 0 }

$filePath = $null
$content = $null
try {
    $payload = $raw | ConvertFrom-Json
    if ($payload -and $payload.tool_input) {
        $names = $payload.tool_input.PSObject.Properties.Name
        if ($names -contains 'file_path') { $filePath = $payload.tool_input.file_path }
        elseif ($names -contains 'path') { $filePath = $payload.tool_input.path }
        if ($names -contains 'content') { $content = $payload.tool_input.content }
        elseif ($names -contains 'new_string') { $content = $payload.tool_input.new_string }
    }
} catch {
    # Malformed payload: allow rather than block on a parsing artifact.
    exit 0
}

# If there is no content to scan, allow.
if ([string]::IsNullOrEmpty($content)) { exit 0 }

if (-not $filePath) { $filePath = "unknown" }
$fileName = try { Split-Path $filePath -Leaf } catch { $filePath }

# --- Secret patterns (regex -> human-readable category) ---
$secretPatterns = @(
    @{ Pattern = 'AKIA[0-9A-Z]{16}';                     Desc = 'AWS Access Key ID' }
    @{ Pattern = 'sk-[a-zA-Z0-9]{20,}';                  Desc = 'API key (OpenAI/Stripe-style sk- prefix)' }
    @{ Pattern = 'sk-ant-[A-Za-z0-9_-]{20,}';            Desc = 'Anthropic API key' }
    @{ Pattern = 'AIza[0-9A-Za-z_-]{35}';                Desc = 'Google API key' }
    @{ Pattern = 'ghp_[a-zA-Z0-9]{36,}';                Desc = 'GitHub Personal Access Token' }
    @{ Pattern = 'gho_[a-zA-Z0-9]{36,}';                 Desc = 'GitHub OAuth Token' }
    @{ Pattern = 'ghs_[a-zA-Z0-9]{36,}';                 Desc = 'GitHub Server Token' }
    @{ Pattern = 'ghr_[a-zA-Z0-9]{36,}';                 Desc = 'GitHub Refresh Token' }
    @{ Pattern = 'xoxb-[0-9a-zA-Z-]{20,}';               Desc = 'Slack Bot Token' }
    @{ Pattern = 'xoxp-[0-9a-zA-Z-]{20,}';               Desc = 'Slack User Token' }
    @{ Pattern = 'xoxa-[0-9a-zA-Z-]{20,}';               Desc = 'Slack App Token' }
    @{ Pattern = '-----BEGIN RSA PRIVATE KEY-----';      Desc = 'RSA Private Key' }
    @{ Pattern = '-----BEGIN EC PRIVATE KEY-----';       Desc = 'EC Private Key' }
    @{ Pattern = '-----BEGIN PRIVATE KEY-----';          Desc = 'Private Key (PKCS#8)' }
    @{ Pattern = '-----BEGIN OPENSSH PRIVATE KEY-----';  Desc = 'OpenSSH Private Key' }
)

$found = New-Object System.Collections.Generic.List[string]

foreach ($entry in $secretPatterns) {
    # -cmatch keeps the case sensitivity of the .sh sibling's `grep -E`.
    if ($content -cmatch $entry.Pattern) { $found.Add($entry.Desc) }
}

# --- Hardcoded password/secret/token assignments in config-like content ---
# Matches: password = "value", secret: 'value', TOKEN="value" (8+ char values).
$assignRe = '(password|secret|token|api_key|apikey|auth_token|access_token)\s*[:=]\s*["''][^"'']{8,}'
$fpRe = '(your[-_]|example|placeholder|changeme|xxx|process\.env|os\.environ|\$\{|\$\()'
if ($content -imatch $assignRe) {
    # Re-find the first matching LINE so the false-positive filter is applied to
    # the same text the .sh sibling checks, not to the whole document.
    $matchLine = ($content -split "`n" | Where-Object { $_ -imatch $assignRe } | Select-Object -First 1)
    if ($matchLine -and -not ($matchLine -imatch $fpRe)) {
        $found.Add('Hardcoded password/secret/token assignment')
    }
}

# Unquoted dotenv-style form: API_KEY=abcdef1234567890xyz (no space after "=", 16+ value characters).
$unquotedRe = '[A-Za-z0-9_]*(key|token|secret|password)[A-Za-z0-9_]*=[^\s"'']{16,}'
if ($content -imatch $unquotedRe) {
    $matchLine = ($content -split "`n" | Where-Object { $_ -imatch $unquotedRe } | Select-Object -First 1)
    if ($matchLine -and -not ($matchLine -imatch $fpRe)) {
        $found.Add('Hardcoded unquoted key/secret/token assignment')
    }
}

# --- Report findings ---
if ($found.Count -gt 0) {
    $more = @($found | ForEach-Object { "  - $_" }) + @("Remove secrets and use environment variables or a secrets manager instead.")
    Write-NexusMessage "BLOCKED: Potential secrets detected in $(ConvertTo-NexusVisible $fileName):" $more
    exit 2
}

# Content is clean.
exit 0
