# Nexus-Hub Universal Installer V10 (Windows)
# Installs AI Skills Globally OR to a Workspace with Safe Overwrite and Modern UI
#
# Supported flags (v2.2.0+):
#   -Enterprise   Opt in to the standalone Gemini CLI install path. After
#                 2026-06-18 (per the 2026-05-21 Google Developers Blog
#                 announcement), Gemini CLI stops serving free / Google AI Pro
#                 / Ultra / GitHub-installed users; this switch is the only way
#                 to keep the integration after that date (requires a paid
#                 Gemini API key). Default: Gemini CLI is skipped and listed
#                 once in the grouped NOT DETECTED section; Antigravity CLI
#                 still installs (it covers the same functionality via the
#                 antigravity2 integration).
#   -Help         Show usage and exit.
[CmdletBinding()]
param(
    [switch]$Enterprise,
    [switch]$Help,
    [string]$PrintConfig,
    [switch]$Check,
    [string]$Branch,
    # v3.7.0 / Phase 2 -- no-prompt install controls.
    [string]$Workspace,        # install into a single project dir; default = global
    [string]$Platforms,        # comma-separated integration keys; default = all
    [switch]$Yes,              # non-interactive: never prompt, refresh managed files
    [switch]$Force,            # overwrite existing managed files without asking
    # v3.15.6 / AC5 -- opt-in hardened permission posture. Absent (the default)
    # keeps the convenience default (allow-only auto-approve, no prompts) exactly
    # as it was; present ALSO merges the deny/ask overlay from
    # configs/permissions/claude-permissions-strict.json.
    [switch]$StrictPermissions,
    # v4.15.4 -- leave the user PATH unchanged (the installer otherwise adds
    # ~\.nexus-hub\bin so the `nexus-hub` command works in new terminals).
    [switch]$NoModifyPath,
    # v3.16.1 -- install-selection selectors. Contract:
    # docs/archives/v3/v3.16/development/install-selection-contract.md
    # Absent (the default) installs the full catalog, exactly as before.
    # Bound as -Profile for lockstep with the Bash --profile flag, but stored in
    # $InstallProfile: $Profile is a PowerShell AUTOMATIC variable (the path to
    # the user's profile script), and a parameter of that name shadows it inside
    # the script. The alias keeps the user-facing spelling identical across both
    # installers without the shadowing.
    [Alias("Profile")]
    [string]$InstallProfile,   # one profile id
    [string]$Modules,          # comma-separated capability module ids
    [string]$Bundles,          # comma-separated role bundle ids
    # v4.13.3 -- span-bound consent to remove text an older install left outside
    # the managed markers. Each value is a 64-hex token copied from the previous
    # install report; -Yes never implies it.
    [string[]]$RemoveLegacyInstructions,
    [Parameter(Position = 0)]
    [string]$Subcommand,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$SubcommandArgs
)

if ($Help) {
    @"
Usage:
  pwsh scripts/installer.ps1 [-Workspace PATH] [-Platforms LIST] [-Yes]
                             [-Profile ID] [-Modules LIST] [-Bundles LIST]
                             [-Force] [-Enterprise] [-StrictPermissions]
                             [-NoModifyPath] [-Help]
  pwsh scripts/installer.ps1 init [-Target PATH] [-DryRun]
  pwsh scripts/installer.ps1 -PrintConfig <integration-key>
  pwsh scripts/installer.ps1 -Check
  pwsh scripts/installer.ps1 -Branch <name> [-Enterprise]

By default the installer runs with NO prompts: a global install across ALL
supported platforms (absent platforms skip-with-note). Existing managed files
that you have customized are detected and you are asked ONCE whether to
overwrite them; with -Yes / -Force (or any non-interactive / piped run) they
are refreshed to the latest version automatically.

Subcommands:
  init          Bootstrap project-local surfaces (Cursor rules, Claude
                settings.json stub) from a global install. Walks every
                registered integration that defines wire_project_surfaces()
                and writes the corresponding files. Defaults Target to the
                current directory.

Read-only modes (no disk writes):
  -PrintConfig <key>  Dump the Markdown readout of what the given integration
                      would install.
  -Check              Dry-run every integration and exit non-zero if any action
                      would create / update / remove a file. Useful in CI.

Options:
  -StrictPermissions
                Install the OPT-IN hardened Claude Code permission posture in
                addition to the read-only auto-approve list: deny/ask entries for
                the execution-trigger config surfaces (version-control hooks and
                config, interpreter paths, harness and editor config) from
                configs/permissions/claude-permissions-strict.json. Without this
                switch the install is unchanged (allow-only, no prompts). A
                deliberate posture split: convenience by default, hardened on
                request.
  -NoModifyPath Do not add ~\.nexus-hub\bin to your user PATH. By default the
                installer adds it once so 'nexus-hub upgrade' works in any new
                terminal; with this switch it only prints the line to add.
                Setting NEXUS_HUB_NO_MODIFY_PATH=1 has the same effect. The
                installer also skips the change on its own when USERPROFILE
                is not the account's real profile folder (a sandboxed or
                test home), because the user PATH is shared by the account.
  -Workspace <path>  Install into a single project directory instead of the
                default global (all-projects) scope.
  -Platforms <list>  Install only the given comma-separated integration keys
                instead of all platforms. Valid keys: claude, codex, gemini,
                antigravity2, gemini-cli, copilot, cursor, opencode, nexus-ai,
                aider, windsurf, kimi, qwen, openclaw.
  -Profile <id> Install one profile instead of the whole catalog: minimal,
                core, or full. Default (no selector) is full.
  -Modules <list>  Install the given comma-separated capability modules.
  -Bundles <list>  Install the given comma-separated role bundles.
                Selectors combine by union: -Profile core -Modules ai-engineering
                installs both. -Profile full cannot be combined with others.
                Hooks, rules, templates, and settings install under EVERY
                selection; only skills and their dependent commands and agents
                are filtered. Selectors need Python; a full install does not.
  -Yes          Non-interactive: never prompt, and refresh existing managed
                files to the latest version (also implied when stdin is not a
                TTY, e.g. a piped irm|iex install).
  -Force        Overwrite existing managed files with the Nexus-Hub version
                without asking (implies -Yes for prompting).
  -RemoveLegacyInstructions <token>[,<token>]
                Remove text an older install left outside the managed markers.
                Each 64-hex token comes from the previous install report and
                binds that exact file state. -Yes never removes anything; a
                verified backup is kept first.
  -Enterprise   Install the standalone Gemini CLI integration. Requires a paid
                Gemini API key. After 2026-06-18 (per the 2026-05-21 Google
                Developers Blog announcement), Gemini CLI stops serving free /
                Google AI Pro / Ultra / GitHub-installed users; this switch is
                the only way to keep the integration after that date.
                Default (without -Enterprise): Gemini CLI is skipped and listed
                under NOT DETECTED; Antigravity CLI still installs.
  -Branch <name>  Install the catalog from a pushed branch instead of the
                current checkout. Shallow-clones the repo at <name> into a
                deterministic cache directory (~/.nexus-hub/branches/<name>/),
                then runs the install from that checkout -- the user's working
                copy is never touched. Combine with -Check to print the resolved
                cache path and clone source without cloning (a probe).
  -Help         Show this help and exit.
"@ | Write-Host
    exit 0
}

$ErrorActionPreference = "Stop"

# Map an arbitrary git branch name to a filesystem-safe cache token (the
# PowerShell sibling of installer.sh's sanitize_branch_name): every character
# outside [A-Za-z0-9._-] becomes '-', parent-dir tokens are neutralized, and a
# leading dot/dash is stripped so the result is never a hidden dir or a path-
# traversal vector.
function Get-SanitizedBranchName {
    param([string]$Raw)
    $s = ($Raw -replace '[^A-Za-z0-9._-]', '-')
    $s = $s -replace '\.\.', '-'
    $s = $s -replace '^[-.]', ''
    if ([string]::IsNullOrEmpty($s)) { $s = 'branch' }
    return $s
}

# --- Version ---
# Single source of truth for the installer banner version label.
# Keep in sync with .claude-plugin/plugin.json and CHANGELOG.md.
$script:NexusHubVersion = "4.16.15"

$Host.UI.RawUI.WindowTitle = "Nexus-Hub Installer"
$script:InstallerTitle = "Nexus-Hub Installer"
function Restore-Title { $Host.UI.RawUI.WindowTitle = $script:InstallerTitle }

# --- Modern Folder Picker (C# P-Invoke) ---
$folderPickerCode = @'
using System;
using System.Runtime.InteropServices;
using System.Runtime.CompilerServices;

namespace ModernFolderPicker
{
    public class FileOpenDialog
    {
        [DllImport("shell32.dll")]
        private static extern int SHCreateItemFromParsingName([MarshalAs(UnmanagedType.LPWStr)] string pszPath, IntPtr pbc, [MarshalAs(UnmanagedType.LPStruct)] Guid riid, out IShellItem ppv);

        [DllImport("user32.dll")]
        private static extern IntPtr GetActiveWindow();

        private const uint FOS_PICKFOLDERS = 0x00000020;
        private const uint FOS_FORCEFILESYSTEM = 0x00000040;

        public static string ShowDialog()
        {
            var dialog = (IFileOpenDialog)new FileOpenDialogImpl();
            dialog.SetOptions(FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM);

            try
            {
                dialog.Show(GetActiveWindow());
                IShellItem item;
                dialog.GetResult(out item);
                string path;
                item.GetDisplayName(SIGDN.SIGDN_FILESYSPATH, out path);
                return path;
            }
            catch { return null; }
        }

        [ComImport, Guid("DC1C5A9C-E88A-4dde-A5A1-60F82A20AEF7")]
        private class FileOpenDialogImpl { }

        [ComImport, Guid("d57c7288-d4ad-4768-be02-9d969532d960"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        private interface IFileOpenDialog
        {
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void Show([In] IntPtr parent);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void SetFileTypes([In] uint cFileTypes, [In] IntPtr rgFilter);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void SetFileTypeIndex([In] uint iFileType);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void GetFileTypeIndex(out uint piFileType);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void Advise([In] IntPtr pfde, out uint pdwCookie);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void Unadvise([In] uint dwCookie);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void SetOptions([In] uint fos);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void GetOptions(out uint fos);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void SetDefaultFolder([In] IShellItem psi);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void SetFolder([In] IShellItem psi);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void GetFolder(out IShellItem ppsi);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void GetCurrentSelection(out IShellItem ppsi);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void SetFileName([In, MarshalAs(UnmanagedType.LPWStr)] string pszName);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void GetFileName([MarshalAs(UnmanagedType.LPWStr)] out string pszName);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void SetTitle([In, MarshalAs(UnmanagedType.LPWStr)] string pszTitle);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void SetOkButtonLabel([In, MarshalAs(UnmanagedType.LPWStr)] string pszText);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void SetFileNameLabel([In, MarshalAs(UnmanagedType.LPWStr)] string pszLabel);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void GetResult(out IShellItem ppsi);
        }

        [ComImport, Guid("43826d1e-e718-42ee-bc55-a1e261c37bfe"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        private interface IShellItem
        {
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void BindToHandler([In] IntPtr pbc, [In] ref Guid bhid, [In] ref Guid riid, out IntPtr ppv);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void GetParent(out IShellItem ppsi);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void GetDisplayName([In] SIGDN sigdnName, [MarshalAs(UnmanagedType.LPWStr)] out string ppszName);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void GetAttributes([In] uint sfgaoMask, out uint psfgaoAttribs);
            [MethodImpl(MethodImplOptions.InternalCall, MethodCodeType = MethodCodeType.Runtime)]
            void Compare([In] IShellItem psi, [In] uint hint, out int piOrder);
        }

        private enum SIGDN : uint
        {
            SIGDN_FILESYSPATH = 0x80058000,
        }
    }
}
'@

try {
    Add-Type -TypeDefinition $folderPickerCode
}
catch { }

# --- Formatting Helpers ---
#
# Modernized in v2.1.0: dropped the 120-char banner / dash rule style in favor
# of lightweight typographical accents that read cleanly in narrow and wide
# terminals alike. Function names are preserved so call sites and smoke tests
# do not need to change.

function Write-CenteredBanner {
    param(
        [string]$Text,
        [string]$Color = "Cyan",
        [string]$BorderChar = "-"  # accepted for backwards compat; not used
    )
    Restore-Title
    Write-Host ""
    Write-Host "▶ $Text" -ForegroundColor $Color
}

function Write-SubSectionBanner {
    param(
        [string]$Text,
        [string]$Color = "Yellow"
    )
    Restore-Title
    Write-Host ""
    Write-Host "  · $Text" -ForegroundColor $Color
}

function Get-ProviderColor {
    param([string]$Provider)
    $color = switch ($Provider) {
        # Provider-level headers (v2.1.0+)
        "ANTHROPIC"       { "DarkYellow" }
        "OPENAI"          { "DarkMagenta" }
        "GOOGLE"          { "Blue" }
        "MICROSOFT"       { "DarkCyan" }
        "ANYSPHERE"       { "Magenta" }
        "OPENCODE"        { "Cyan" }
        "AIDER"           { "Green" }
        "WINDSURF"        { "DarkGreen" }
        "KIMI"            { "Red" }
        "QWEN"            { "DarkRed" }
        "OPENCLAW"        { "Yellow" }
        "NEXUS"           { "DarkBlue" }
        Default           { "White" }
    }
    return $color
}

function Write-Header {
    param([string]$Provider)
    $color = Get-ProviderColor -Provider $Provider
    Write-Host ""
    Write-Host "  ▸ $Provider" -ForegroundColor $color
}

function Write-Item {
    param(
        [string]$Message,
        [string]$Color = "White",
        [int]$Indent = 2
    )
    $spaces = " " * $Indent
    Write-Host "${spaces}$Message" -ForegroundColor $Color
}

# --- Per-platform install checklist (v3.14.5 Phase 2) ---
#
# The registry runner emits a structured per-surface summary
# (runner.py --summary-json); the installer renders it as a fixed-order
# checklist so every platform reads identically, and collects platforms whose
# tool was not detected into one "NOT DETECTED" group instead of a colored
# header plus a caveat line per platform.

# Canonical surface order + display labels (matches the bash installer).
$script:ChecklistSurfaces = @(
    @{ Key = "instruction"; Label = "Core Files" },
    @{ Key = "skills";      Label = "Skills" },
    @{ Key = "commands";    Label = "Commands" },
    @{ Key = "agents";      Label = "Agents" },
    @{ Key = "rules";       Label = "Rules" },
    @{ Key = "hooks";       Label = "Hooks" },
    @{ Key = "settings";    Label = "Core Settings" }
)

# Platforms whose tool was not detected on this machine (grouped at run end).
$script:UndetectedPlatforms = @()

function Reset-UndetectedPlatforms { $script:UndetectedPlatforms = @() }

function Add-UndetectedPlatform {
    param([string]$Name, [string]$Reason = "not detected", [string]$Remedy = "")
    $script:UndetectedPlatforms += [pscustomobject]@{ Name = $Name; Reason = $Reason; Remedy = $Remedy }
}

function Resolve-UndetectedReason {
    # Why a platform delivered no surface, and how to recover (v4.14.7). Mirrors
    # render_platform_from_summary in the bash installer; the runner's summary
    # carries the detection evidence and a one-line remedy.
    param($PlatformSummary)
    $reason = "not detected"
    $remedy = ""
    if ($PlatformSummary -and $PlatformSummary.notes -and (@($PlatformSummary.notes).Count -gt 0) -and -not ($PlatformSummary.detected -eq $false)) {
        $reason = "no surface at this scope"
    }
    if ($PlatformSummary -and $PlatformSummary.evidence) {
        $reason = "not detected: $($PlatformSummary.evidence)"
        if ($PlatformSummary.remedy) { $remedy = [string]$PlatformSummary.remedy }
    }
    return [pscustomobject]@{ Reason = $reason; Remedy = $remedy }
}

function Write-ChecklistRow {
    param(
        [string]$Label,
        [string]$State,          # "ok" | "warn"
        [string]$Detail = ""
    )
    $mark = if ($State -eq "ok") { [char]0x2713 } else { "!" }
    $color = if ($State -eq "ok") { "Green" } else { "Yellow" }
    $col = ("{0}:" -f $Label).PadRight(16)
    Write-Host ("    [{0}] {1} {2}" -f $mark, $col, $Detail) -ForegroundColor $color
}

function Write-PlatformChecklist {
    # Render a registry platform's summary object as the fixed-order checklist.
    param($PlatformSummary)
    foreach ($s in $script:ChecklistSurfaces) {
        $entry = $null
        if ($PlatformSummary.surfaces -and $PlatformSummary.surfaces.PSObject.Properties[$s.Key]) {
            $entry = $PlatformSummary.surfaces.($s.Key)
        }
        if ($null -eq $entry) { continue }
        if ($entry.status -eq "installed") {
            Write-ChecklistRow -Label $s.Label -State "ok" -Detail $entry.path
        }
        else {
            $reason = if ($entry.reason) { $entry.reason } else { "install reported an issue" }
            Write-ChecklistRow -Label $s.Label -State "warn" -Detail $reason
        }
    }
}

function Write-UndetectedGroup {
    # Print the single grouped section for platforms not found on this machine.
    if ($script:UndetectedPlatforms.Count -eq 0) { return }
    Write-Host ""
    Write-Host "  > NOT DETECTED (skipped)" -ForegroundColor DarkGray
    foreach ($p in $script:UndetectedPlatforms) {
        Write-Host ("    - {0} ({1})" -f $p.Name, $p.Reason) -ForegroundColor DarkGray
        if ($p.Remedy) { Write-Host ("      {0}" -f $p.Remedy) -ForegroundColor DarkGray }
    }
}

function Read-Prompt {
    param(
        [string]$Message,
        [int]$Indent = 2
    )
    $spaces = " " * $Indent
    Write-Host "${spaces}${Message}: " -NoNewline -ForegroundColor "Yellow"
    return Read-Host
}

# --- Interaction Helpers ---

# Map a user-supplied integration key (the --platforms vocabulary) to the
# internal PS platform keys the per-provider install blocks gate on. GEMINI is
# the Gemini IDE (full registry mirror as of v3.11.0); Antigravity 2.0 is a
# separate ANTIGRAVITY2 key. (Antigravity 1.0 has no reachable install block.)
$script:IntegrationKeyToPlatforms = [ordered]@{
    "claude"       = @("CLAUDE")
    "codex"        = @("CODEX")
    "gemini"       = @("GEMINI")
    "antigravity2" = @("ANTIGRAVITY2")
    "gemini-cli"   = @("GEMINI_CLI")
    "copilot"      = @("COPILOT")
    "cursor"       = @("CURSOR")
    "opencode"     = @("OPENCODE")
    "nexus-ai"     = @("NEXUS_AI")
    "aider"        = @("AIDER")
    "windsurf"     = @("WINDSURF")
    "kimi"         = @("KIMI")
    "qwen"         = @("QWEN")
    "openclaw"     = @("OPENCLAW")
}

# Resolve the set of internal platform keys to install (v3.7.0 / Phase 2). With
# no -Platforms argument every platform is selected (the no-prompt default);
# otherwise the comma-separated integration keys are validated and expanded.
# Exits non-zero on an unknown key.
function Resolve-Platforms {
    param([string]$PlatformsArg)

    $allPlatforms = @()
    foreach ($k in $script:IntegrationKeyToPlatforms.Keys) {
        $allPlatforms += $script:IntegrationKeyToPlatforms[$k]
    }

    if ([string]::IsNullOrWhiteSpace($PlatformsArg)) { return $allPlatforms }

    $selected = @()
    foreach ($token in $PlatformsArg.Split(',')) {
        $key = $token.Trim().ToLower()
        if ([string]::IsNullOrWhiteSpace($key)) { continue }
        if ($script:IntegrationKeyToPlatforms.Contains($key)) {
            $selected += $script:IntegrationKeyToPlatforms[$key]
        }
        else {
            Write-Host "Unknown platform key: '$key'" -ForegroundColor Red
            Write-Host ("Valid keys: " + ($script:IntegrationKeyToPlatforms.Keys -join ", ")) -ForegroundColor Red
            exit 2
        }
    }
    if ($selected.Count -eq 0) {
        Write-Host "-Platforms produced an empty platform set" -ForegroundColor Red
        exit 2
    }
    return $selected
}

# --- File Operations ---

# Writes an object as JSON in UTF-8 *without* a BOM. Windows PowerShell 5.1's
# Set-Content / Out-File -Encoding UTF8 prepend a BOM, which is invalid per the
# JSON spec and breaks strict JSON.parse consumers such as the Claude Code VS Code
# extension ("Unexpected token ... is not valid JSON"). .NET WriteAllText with
# UTF8Encoding($false) is BOM-less on both Windows PowerShell 5.1 and PowerShell 7+.
function Write-JsonFile {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)]$Object,
        [int]$Depth = 100
    )
    $json = $Object | ConvertTo-Json -Depth $Depth
    [System.IO.File]::WriteAllText($Path, $json, (New-Object System.Text.UTF8Encoding($false)))
}


function Read-JsonDocument {
    param([string]$Path)
    $raw = [IO.File]::ReadAllText($Path, [Text.Encoding]::UTF8)
    if ($PSVersionTable.PSVersion.Major -ge 6) {
        if ((Get-Command ConvertFrom-Json).Parameters.ContainsKey('DateKind')) {
            return ,(ConvertFrom-Json -InputObject $raw -AsHashtable -NoEnumerate -Depth 100 -DateKind String)
        }
        # Older Core shells have no DateKind switch. Use their bundled parser
        # without date inference, preserving exact property names and array shape.
        function Convert-JsonTokenValue {
            param($Token)
            if ($Token -is [Newtonsoft.Json.Linq.JObject]) {
                $value = [Collections.Specialized.OrderedDictionary]::new([StringComparer]::Ordinal)
                foreach ($property in $Token.Properties()) { $value[$property.get_Name()] = Convert-JsonTokenValue ($property.get_Value()) }
                return ,$value
            }
            if ($Token -is [Newtonsoft.Json.Linq.JArray]) {
                $value = [Collections.Generic.List[object]]::new()
                foreach ($child in $Token.Children()) { $value.Add((Convert-JsonTokenValue $child)) }
                return ,($value.ToArray())
            }
            return ,($Token.get_Value())
        }
        $reader = [Newtonsoft.Json.JsonTextReader]::new([IO.StringReader]::new($raw))
        $reader.DateParseHandling = [Newtonsoft.Json.DateParseHandling]::None
        $reader.MaxDepth = 100
        try {
            $token = [Newtonsoft.Json.Linq.JToken]::ReadFrom($reader)
            if ($reader.Read()) { throw 'unexpected content after JSON document' }
            return ,(Convert-JsonTokenValue $token)
        } finally { $reader.Close() }
    }
    # JavaScriptSerializer recognizes escaped Microsoft date strings. Normalize
    # only actual JSON slash escapes so opaque string values remain strings.
    $raw = [regex]::Replace($raw, '(?<!\\)\\+/', {
        param($match)
        if (($match.Length - 1) % 2 -eq 1) { return $match.Value.Substring(1) }
        return $match.Value
    })
    Add-Type -AssemblyName System.Web.Extensions
    $reader = New-Object System.Web.Script.Serialization.JavaScriptSerializer
    $reader.MaxJsonLength = [int]::MaxValue
    $reader.RecursionLimit = 100
    return ,($reader.DeserializeObject($raw))
}

# Copy a single managed file with conflict-only overwrite semantics (v3.7.0 /
# Phase 2). The $Confirm parameter is retained for call-site signature
# compatibility but no longer gates a prompt: conflict handling is uniform and
# driven by $script:OverwriteMode.
#
#   - source missing                -> skip-with-note
#   - destination missing           -> create
#   - destination identical to src  -> nothing to do (idempotent, silent)
#   - destination differs:
#       OverwriteMode "ALL" (refresh)        -> overwrite now
#       otherwise (interactive "CONFLICT")   -> record conflict + KEEP; the
#         single end-of-run Resolve-Conflicts prompt decides whether to overwrite
# Return the uppercase hex SHA-256 of a file, using .NET directly.
#
# This deliberately does NOT use Get-FileHash. That cmdlet lives in the
# Microsoft.PowerShell.Utility module, and on GitHub's windows-latest image a
# Windows PowerShell 5.1 session running this script raised
# CommandNotFoundException for it -- while Write-Host and the rest of Utility
# worked, and while the same script under pwsh 7 on the same image was fine.
#
# The trigger is subtle enough to be worth recording: Safe-Copy only hashes when
# the destination ALREADY exists, so on a fresh install every call short-circuits
# and the cmdlet is never invoked. The install-smoke job therefore passed for
# releases while this line was unreachable; it only fired once a job installed
# twice into the same HOME, which the v3.16.1 parity suite is the first to do.
#
# The exact cause of the missing cmdlet was not reproducible off that image
# (an empty PSModulePath and a simulated pwsh-7 PSModulePath both resolve
# Get-FileHash correctly on a local 5.1). It does not need to be: this is the
# SECOND time the cmdlet has failed on a 5.1 runner image in this repo -- see
# catalog/hooks/provenance-ledger.ps1, where v3.15.6 hit the same thing and
# reached for the same .NET stream. Two independent sightings make it a property
# of the environment, not a one-off.
#
# Since the dependency buys nothing -- .NET's SHA256 is available in every
# edition with no module resolution at all -- it is removed rather than tuned
# around. Do not reintroduce it.
function Get-FileSha256 {
    param([string]$Path)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $stream = [System.IO.File]::OpenRead($Path)
        try {
            return [System.BitConverter]::ToString($sha.ComputeHash($stream)).Replace("-", "")
        } finally {
            $stream.Dispose()
        }
    } finally {
        $sha.Dispose()
    }
}

# Fingerprints of the files the previous install shipped (v4.15.18), read from
# ~/.nexus-hub/MANIFEST.sha256 before this run replaces it. A managed file that
# still equals the previous release's copy was never edited by the user, so
# refreshing it needs no confirmation; only a real edit is a conflict. Lockstep
# with load_previous_manifest / is_previously_shipped in installer.sh.
$script:PreviousManifest = $null
$script:PreviousManifestRoot = $null

function Initialize-PreviousManifest {
    param([string]$ManifestPath, [string]$RepoRoot)
    $script:PreviousManifest = @{}
    $script:PreviousManifestRoot = [System.IO.Path]::GetFullPath($RepoRoot).TrimEnd('\', '/')
    if (-not (Test-Path -LiteralPath $ManifestPath)) { return }
    foreach ($line in [System.IO.File]::ReadAllLines($ManifestPath)) {
        if ($line -match '^([0-9a-fA-F]{64})  (.+)$') {
            $script:PreviousManifest[$Matches[2]] = $Matches[1]
        }
    }
}

function Test-PreviouslyShipped {
    param([string]$Source, [string]$DestinationHash)
    if ($null -eq $script:PreviousManifest) { return $false }
    $full = [System.IO.Path]::GetFullPath($Source)
    $prefix = $script:PreviousManifestRoot + [System.IO.Path]::DirectorySeparatorChar
    if (-not $full.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) { return $false }
    $rel = $full.Substring($prefix.Length).Replace('\', '/')
    # The manifest is regenerated for every release and is never edited by hand.
    if ($rel -eq 'MANIFEST.sha256') { return $true }
    $shipped = $script:PreviousManifest[$rel]
    return ($null -ne $shipped) -and ($shipped -eq $DestinationHash)
}

function Safe-Copy {
    param(
        [string]$Source,
        [string]$Destination,
        [boolean]$Confirm = $false,
        [string]$CustomMessage
    )
    $null = $Confirm  # retained for call-site compatibility; intentionally unused

    if (-not (Test-Path $Source)) {
        Write-Item -Message "Skip: Source not found ($(Split-Path $Source -Leaf))" -Color "DarkGray"
        return
    }

    if (Test-Path $Destination) {
        $srcHash = Get-FileSha256 -Path $Source
        $dstHash = Get-FileSha256 -Path $Destination
        if ($srcHash -eq $dstHash) {
            # Already current -- nothing to write.
            return
        }
        if ($script:OverwriteMode -ne "ALL" -and -not (Test-PreviouslyShipped -Source $Source -DestinationHash $dstHash)) {
            # Interactive conflict: a managed file the user may have customized
            # differs from the catalog version. Keep it and defer to the single
            # end-of-run confirmation in Resolve-Conflicts. A file that still
            # equals the previous release's copy is refreshed without asking.
            $script:ConflictSrcs += $Source
            $script:ConflictDsts += $Destination
            Write-Item -Message "Differs (kept; pending confirmation): $Destination" -Color "Yellow"
            return
        }
    }

    try {
        if (Test-Path $Destination) { Remove-Item $Destination -Force -ErrorAction Stop }
        Copy-Item -Path $Source -Destination $Destination -Force -ErrorAction Stop

        if (-not [string]::IsNullOrEmpty($CustomMessage)) {
            Write-Item -Message $CustomMessage -Color "DarkGreen"
        }
        else {
            Write-Item -Message "✓ Installed to $Destination" -Color "DarkGreen"
        }
    }
    catch {
        Write-Item -Message "ERROR: Could not write file. Is it open?" -Color "Red"
        Write-Item -Message $_.Exception.Message -Color "Red" -Indent 2
    }
}

# Resolve any conflicts accumulated by Safe-Copy during an interactive install
# (v3.7.0 / Phase 2). Conflicts are only recorded when OverwriteMode is not
# "ALL", so this prints the list, asks ONCE, and on confirmation overwrites the
# kept files. The non-interactive / -Yes / -Force path reaches here with an
# empty list (no-op).
function Resolve-Conflicts {
    $count = $script:ConflictDsts.Count
    if ($count -eq 0) { return }

    Write-SubSectionBanner -Text "Existing customizations detected"
    Write-Item -Message "$count managed file(s) on disk differ from the Nexus-Hub version:" -Color "Yellow"
    for ($i = 0; $i -lt $count; $i++) {
        Write-Item -Message "- $($script:ConflictDsts[$i])" -Color "DarkYellow"
    }

    $resp = Read-Prompt "Overwrite these with the Nexus-Hub version? [y/N]"
    if ($resp -match "^[Yy]") {
        for ($i = 0; $i -lt $count; $i++) {
            $dst = $script:ConflictDsts[$i]
            $src = $script:ConflictSrcs[$i]
            try {
                $parent = Split-Path $dst -Parent
                if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
                Copy-Item -Path $src -Destination $dst -Force -ErrorAction Stop
                Write-Item -Message "✓ Refreshed $dst" -Color "DarkGreen"
            }
            catch {
                Write-Item -Message "ERROR: Could not write $dst. Is it open?" -Color "Red"
            }
        }
    }
    else {
        Write-Item -Message "Kept your $count customized file(s). Re-run with -Yes (or -Force) to refresh them." -Color "Gray"
    }
}

# Recursively copies an entire folder tree from $Source to $Destination via robocopy /MIR.
#
# Per-skill bundled resources (scripts/, references/, assets/) under
# catalog\skills\<cat>\<name>\ are copied recursively as part of the parent
# skill folder copy - robocopy /MIR mirrors arbitrary subdirectory depth.
# This is the auto-distribution behavior documented in AGENTS.md
# "Per-skill Bundled Resources"; no per-skill explicit-name copy step is
# needed for skill-bundled content. Lockstep parity with the bash installer's
# safe_folder_copy (rsync -a / cp -R).
function Safe-Folder-Copy {
    param(
        [string]$Source,
        [string]$Destination,
        [string]$CustomMessage
    )
    if (-not (Test-Path $Source)) {
        Write-Item -Message "Skip: Source folder not found ($(Split-Path $Source -Leaf))" -Color "DarkGray"
        return
    }
    if (-not (Test-Path $Destination)) {
        New-Item -ItemType Directory -Force -Path $Destination | Out-Null
    }

    # Catalog trees are Nexus-owned content meant to be refreshed on every
    # install/upgrade, so they no longer prompt (v3.7.0 / Phase 2). The resolved
    # OverwriteMode picks the sync mode:
    #   "ALL" (refresh)  -> robocopy /MIR: refresh files AND remove stale ones
    #                       (the non-interactive / -Yes / -Force / bootstrap path).
    #   otherwise        -> robocopy /E: add/update files but keep any extras the
    #                       user added (never destructive, no prompt).
    if ($script:OverwriteMode -eq "ALL") {
        Write-Item -Message "Syncing (old files not in source will be removed)..." -Color "DarkGray"
        & robocopy $Source $Destination /MIR /NFL /NDL /NJH /NJS | Out-Null
    }
    else {
        Write-Item -Message "Merging (adding/updating files, keeping extras)..." -Color "DarkGray"
        & robocopy $Source $Destination /E /NFL /NDL /NJH /NJS | Out-Null
    }
    Restore-Title

    if (-not [string]::IsNullOrEmpty($CustomMessage)) {
        Write-Item -Message $CustomMessage -Color "DarkGreen"
    }
    else {
        Write-Item -Message "✓ Installed to $Destination" -Color "DarkGreen"
    }
}

# Install the skills catalog FLATTENED to the one-level layout Claude Code
# requires. Claude discovers skills exactly one level deep
# (<dir>\skills\<name>\SKILL.md), so the catalog's <category>\ tier must be
# dropped (this honors scripts\lib\integrations\claude.py's
# flatten_skills_layout: True; Codex / Gemini already flatten via the registry
# adapter). A verbatim category-nested copy leaves every SKILL.md at
# <dir>\skills\<category>\<name>\, which Claude cannot see. We stage a flattened
# copy in a temp dir, then hand it to Safe-Folder-Copy, reusing its refresh
# (robocopy /MIR prune) and merge semantics unchanged - so a prior
# category-nested layout and any upstream-removed skill are pruned in refresh
# mode, with strict parity to the bash installer's flatten_skills_into.
function Flatten-SkillsInto {
    param(
        [string]$Source,       # catalog\skills
        [string]$Destination,  # <claude>\skills
        [string]$CustomMessage
    )
    if (-not (Test-Path $Source)) {
        Write-Item -Message "Skip: Source folder not found ($(Split-Path $Source -Leaf))" -Color "DarkGray"
        return
    }
    $staging = Join-Path ([System.IO.Path]::GetTempPath()) ("nexus-skills-" + [System.Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Force -Path $staging | Out-Null
    try {
        Get-ChildItem -Path $Source -Directory | ForEach-Object {          # category
            Get-ChildItem -Path $_.FullName -Directory | ForEach-Object {  # skill
                Copy-Item -Path $_.FullName -Destination (Join-Path $staging $_.Name) -Recurse -Force
            }
        }
        # Drop any category directories left by a PRIOR category-nested install so
        # the undiscoverable <dir>\skills\<category>\ layout never lingers. In
        # refresh mode robocopy /MIR already prunes them; this also covers merge
        # mode (catalog category names are never skill names).
        if (Test-Path $Destination) {
            Get-ChildItem -Path $Source -Directory | ForEach-Object {
                $stale = Join-Path $Destination $_.Name
                if (Test-Path $stale) { Remove-Item -Recurse -Force -Path $stale -ErrorAction SilentlyContinue }
            }
        }
        Safe-Folder-Copy -Source $staging -Destination $Destination -CustomMessage $CustomMessage
    }
    finally {
        Remove-Item -Recurse -Force -Path $staging -ErrorAction SilentlyContinue
    }
}

# --- Hook Installation ---

function Convert-ClaudeHookCommandsForWindows {
    param(
        [string]$SettingsFile,
        [string]$RepoRoot,
        [string]$Scope
    )

    if (-not (Test-Path -LiteralPath $SettingsFile)) { return }
    $python = Resolve-PythonExecutable
    if (-not $python) { throw "Python is required to migrate Claude hook commands for Cursor compatibility" }
    $compat = Join-Path $RepoRoot "catalog\hooks\cursor-hook-compat.py"
    & $python $compat --rewrite-settings $SettingsFile --catalog-hooks-dir (Join-Path $RepoRoot "catalog\hooks") --host windows --scope $Scope.ToLowerInvariant()
    if ($LASTEXITCODE -ne 0) { throw "Could not migrate Claude hook commands for Windows" }
}

function Install-ClaudeHookFiles {
    param(
        [string]$RepoRoot,
        [string]$TargetClaudeDir,
        [string]$Scope
    )

    $sourceDir = Join-Path $RepoRoot "catalog\hooks"
    $hooksDir = Join-Path $TargetClaudeDir "hooks"
    if (-not (Test-Path $hooksDir)) { New-Item -ItemType Directory -Force -Path $hooksDir | Out-Null }

    foreach ($pattern in @("*.ps1", "*.py")) {
        foreach ($source in @(Get-ChildItem -LiteralPath $sourceDir -Filter $pattern -File)) {
            Safe-Copy -Source $source.FullName -Destination (Join-Path $hooksDir $source.Name) -Confirm:$true -CustomMessage "✓ $Scope hook installed: $($source.Name)"
        }
    }
}

function Get-ManagedHookStem {
    param([object]$Hook)
    if ($null -eq $Hook) { return '' }
    $command = if ($Hook -is [Collections.IDictionary]) { $Hook['command'] } else { $Hook.command }
    if (-not $command) { return '' }
    $matches = [regex]::Matches([string]$command, '(?<stem>[A-Za-z0-9_-]+)\.(?:sh|ps1|py)')
    if ($matches.Count -gt 0) { return $matches[$matches.Count - 1].Groups['stem'].Value }
    return [string]$command
}

# Retired managed hooks (completion-gate Stop handler, removed from the defaults
# 2026-10-28). Only a handler whose command points at a hooks directory entry named
# completion-gate is Nexus-Hub-owned; user hooks stay.
function Test-RetiredManagedHook {
    param([object]$Hook)
    if ($null -eq $Hook) { return $false }
    $command = if ($Hook -is [Collections.IDictionary]) { $Hook['command'] } else { $Hook.command }
    if ($command -isnot [string]) { return $false }
    return [regex]::IsMatch($command, '[/\\]hooks[/\\]completion-gate\.(?:sh|ps1)')
}

function Remove-RetiredManagedHooks {
    param([Parameter(Mandatory = $true)][Collections.IDictionary]$ExistingJson)
    $hooks = $ExistingJson['hooks']
    if ($hooks -isnot [Collections.IDictionary]) { return }
    foreach ($eventName in @($hooks.Keys)) {
        # The JSON reader unrolls a one-element array, so normalize with @() as the
        # merge above does instead of testing for [array].
        $rawEntries = $hooks[$eventName]
        if ($null -eq $rawEntries -or $rawEntries -is [string]) { continue }
        $entries = @($rawEntries)
        $touched = $false
        $kept = @()
        foreach ($entry in $entries) {
            $handlers = if ($entry -is [Collections.IDictionary]) { @($entry['hooks']) } else { @() }
            if (@($handlers | Where-Object { Test-RetiredManagedHook -Hook $_ }).Count -gt 0) {
                $touched = $true
                $left = @($handlers | Where-Object { -not (Test-RetiredManagedHook -Hook $_) })
                if ($left.Count -eq 0) { continue }
                $entry['hooks'] = $left
            }
            $kept += ,$entry
        }
        if ($touched) {
            if ($kept.Count -eq 0) { $hooks.Remove($eventName) } else { $hooks[$eventName] = $kept }
        }
    }
}

function Merge-ManagedClaudeHooks {
    param(
        [Parameter(Mandatory = $true)][Collections.IDictionary]$ExistingJson,
        [Parameter(Mandatory = $true)][Collections.IDictionary]$TemplateJson
    )
    $hooksSlot = @($ExistingJson.GetEnumerator() | Where-Object { $_.Key -ceq 'hooks' })
    if ($hooksSlot.Count -eq 0 -or $null -eq $existingJson['hooks']) {
        $ExistingJson['hooks'] = [Collections.Specialized.OrderedDictionary]::new([StringComparer]::Ordinal)
    } elseif ($ExistingJson['hooks'] -isnot [Collections.IDictionary]) { throw 'existing hooks must be an object' }

    foreach ($event in $TemplateJson['hooks'].GetEnumerator()) {
        $eventName = [string]$event.Key
        $eventSlot = @($ExistingJson['hooks'].GetEnumerator() | Where-Object { $_.Key -ceq $eventName })
        if ($eventSlot.Count -eq 0) {
            $ExistingJson['hooks'][$eventName] = @($event.Value)
            continue
        }
        if ($ExistingJson['hooks'][$eventName] -isnot [array]) { throw 'existing hook events must be arrays' }
        $existingEntries = @($ExistingJson['hooks'][$eventName])
        foreach ($templateEntry in @($event.Value)) {
            $templateMatcher = [string]$templateEntry['matcher']
            foreach ($templateHook in @($templateEntry['hooks'])) {
                $templateType = [string]$templateHook['type']
                $templateStem = Get-ManagedHookStem -Hook $templateHook
                $alreadyInstalled = $false
                foreach ($existingEntry in $existingEntries) {
                    if ([string]$existingEntry['matcher'] -ne $templateMatcher) { continue }
                    foreach ($existingHook in @($existingEntry['hooks'])) {
                        if ([string]$existingHook['type'] -eq $templateType -and (Get-ManagedHookStem -Hook $existingHook) -eq $templateStem) {
                            $alreadyInstalled = $true
                            break
                        }
                    }
                    if ($alreadyInstalled) { break }
                }
                if (-not $alreadyInstalled) {
                    $newEntry = [Collections.Specialized.OrderedDictionary]::new([StringComparer]::Ordinal)
                    foreach ($property in $templateEntry.GetEnumerator()) {
                        if ($property.Key -cne 'hooks') { $newEntry[$property.Key] = $property.Value }
                    }
                    $newEntry['hooks'] = @($templateHook)
                    $existingEntries += ,$newEntry
                }
            }
        }
        $ExistingJson['hooks'][$eventName] = $existingEntries
    }
    Remove-RetiredManagedHooks -ExistingJson $ExistingJson
    return ,$ExistingJson
}

function Install-GitGuardrails {
    param(
        [string]$RepoRoot,
        [string]$TargetClaudeDir,
        [string]$Scope  # "Global" or "Workspace"
    )
    $script:NexusCoreSettingsCreatedPath = $null

    # Copy every PowerShell/Python hook referenced by the full settings template,
    # including private helper modules sourced by registered hooks.
    Install-ClaudeHookFiles -RepoRoot $RepoRoot -TargetClaudeDir $TargetClaudeDir -Scope $Scope

    # Preserve the legacy explicit copies for compatibility with narrowly staged
    # source bundles while the full catalog copy above owns normal installations.
    $hooksDir = Join-Path $TargetClaudeDir "hooks"
    if (-not (Test-Path -LiteralPath $hooksDir)) { New-Item -ItemType Directory -Force -Path $hooksDir | Out-Null }
    Safe-Copy -Source "$RepoRoot\catalog\hooks\git-guardrails.sh" -Destination (Join-Path $hooksDir "git-guardrails.sh") -Confirm:$true -CustomMessage "✓ $Scope git guardrails hook installed at: $hooksDir"

    # compress-output.sh is the other PreToolUse Bash hook; it ships alongside
    # git-guardrails because the settings.json merge below pulls the whole
    # PreToolUse array (which now includes it). It is opt-in / default-off
    # (inert unless NEXUS_CONTEXT_COMPRESS=1), so copying the file is harmless.
    Safe-Copy -Source "$RepoRoot\catalog\hooks\compress-output.sh" -Destination (Join-Path $hooksDir "compress-output.sh") -Confirm:$true -CustomMessage "✓ $Scope output-compression hook installed at: $hooksDir"

    # Merge hook config into settings.json
    $settingsFile = Join-Path $TargetClaudeDir "settings.json"
    $templateFile = Join-Path $RepoRoot "catalog/hooks/settings.json"

    if (-not (Test-Path -LiteralPath $templateFile)) {
        Write-Item -Message "Skip: Hook template not found" -Color "DarkGray"
        return
    }

    $templateJson = Read-JsonDocument $templateFile

    if (Test-Path -LiteralPath $settingsFile) {
        try {
            $existingJson = Read-JsonDocument $settingsFile
        if ($existingJson -isnot [Collections.IDictionary]) { throw 'settings root must be an object' }
            $existingJson = Merge-ManagedClaudeHooks -ExistingJson $existingJson -TemplateJson $templateJson
            Write-JsonFile -Path $settingsFile -Object $existingJson
            Convert-ClaudeHookCommandsForWindows -SettingsFile $settingsFile -RepoRoot $RepoRoot -Scope $Scope
            Write-Item -Message "✓ $Scope settings.json reconciled with managed hooks" -Color "DarkGreen"
        }
        catch {
            Write-Item -Message "Warning: Could not merge into existing settings.json ($($_.Exception.Message))" -Color "Yellow"
            Write-Item -Message "  You may need to manually add the hook config" -Color "Yellow"
        }
    }
    else {
        # No existing settings.json: write the host-converted template rather than
        # copying its POSIX commands verbatim.
        Write-JsonFile -Path $settingsFile -Object $templateJson
        Convert-ClaudeHookCommandsForWindows -SettingsFile $settingsFile -RepoRoot $RepoRoot -Scope $Scope
        $script:NexusCoreSettingsCreatedPath = $settingsFile
        Write-Item -Message "✓ $Scope settings.json created with git guardrails hook" -Color "DarkGreen"
    }
}

function Install-UsageDisplay {
    param(
        [string]$RepoRoot,
        [string]$TargetClaudeDir,
        [string]$Scope  # "Global" or "Workspace"
    )

    # Copy hook script
    $hooksDir = Join-Path $TargetClaudeDir "hooks"
    if (-not (Test-Path -LiteralPath $hooksDir)) { New-Item -ItemType Directory -Force -Path $hooksDir | Out-Null }
    Safe-Copy -Source "$RepoRoot\catalog\hooks\usage-display.sh" -Destination (Join-Path $hooksDir "usage-display.sh") -Confirm:$true -CustomMessage "✓ $Scope usage display hook installed at: $hooksDir"

    # Merge Stop hook config into settings.json
    $settingsFile = Join-Path $TargetClaudeDir "settings.json"
    $templateFile = Join-Path $RepoRoot "catalog/hooks/settings.json"

    if (-not (Test-Path -LiteralPath $templateFile)) {
        Write-Item -Message "Skip: Hook template not found" -Color "DarkGray"
        return
    }

    if (-not (Test-Path -LiteralPath $settingsFile)) {
        # No existing settings.json; install_git_guardrails will create it from the
        # template (which now includes both PreToolUse and Stop hooks).
        return
    }

    $templateJson = Read-JsonDocument $templateFile

    try {
        $existingJson = Read-JsonDocument $settingsFile
        if ($existingJson -isnot [Collections.IDictionary]) { throw 'settings root must be an object' }
        $hooksSlot = @($existingJson.GetEnumerator() | Where-Object { $_.Key -ceq 'hooks' })
        if ($hooksSlot.Count -eq 0 -or $null -eq $existingJson['hooks']) { $existingJson['hooks'] = [Collections.Specialized.OrderedDictionary]::new([StringComparer]::Ordinal) }
        elseif ($existingJson['hooks'] -isnot [Collections.IDictionary]) { throw 'existing hooks must be an object' }

        # Check if usage-display already installed
        $alreadyInstalled = $false
        if ($existingJson['hooks'] -and $existingJson['hooks']['Stop']) {
            foreach ($hookEntry in $existingJson['hooks']['Stop']) {
                foreach ($h in $hookEntry['hooks']) {
                    if ($h['command'] -and $h['command'] -like "*usage-display*") {
                        $alreadyInstalled = $true
                        break
                    }
                }
            }
        }

        if ($alreadyInstalled) {
            Write-Item -Message "✓ Usage display hook already configured in settings.json" -Color "DarkGreen"
        }
        else {
            # Add hooks key if missing
            if (-not $existingJson['hooks']) {
                $existingJson['hooks']['Stop'] = $templateJson['hooks']['Stop']
            }
            else {
                if (-not $existingJson['hooks']['Stop']) {
                    $existingJson['hooks']['Stop'] = $templateJson['hooks']['Stop']
                }
                else {
                    # Append our hook entry to existing Stop array
                    $existingArray = @($existingJson['hooks']['Stop'])
                    $existingArray += $templateJson['hooks']['Stop']
                    $existingJson['hooks']['Stop'] = $existingArray
                }
            }

            Write-JsonFile -Path $settingsFile -Object $existingJson
            Convert-ClaudeHookCommandsForWindows -SettingsFile $settingsFile -RepoRoot $RepoRoot -Scope $Scope
            Write-Item -Message "✓ $Scope settings.json updated with usage display hook" -Color "DarkGreen"
        }
    }
    catch {
        Write-Item -Message "Warning: Could not merge usage display hook into settings.json ($($_.Exception.Message))" -Color "Yellow"
        Write-Item -Message "  You may need to manually add the Stop hook config" -Color "Yellow"
    }
}

function Install-RequireDescription {
    param(
        [string]$RepoRoot,
        [string]$TargetClaudeDir,
        [string]$Scope  # "Global" or "Workspace"
    )

    # Copy hook scripts
    $hooksDir = Join-Path $TargetClaudeDir "hooks"
    if (-not (Test-Path -LiteralPath $hooksDir)) { New-Item -ItemType Directory -Force -Path $hooksDir | Out-Null }
    Safe-Copy -Source "$RepoRoot\catalog\hooks\require-description.sh" -Destination (Join-Path $hooksDir "require-description.sh") -Confirm:$true -CustomMessage "✓ $Scope require-description hook installed at: $hooksDir"
    Safe-Copy -Source "$RepoRoot\catalog\hooks\format-bash-description.py" -Destination (Join-Path $hooksDir "format-bash-description.py") -Confirm:$true -CustomMessage "✓ $Scope format-bash-description hook installed at: $hooksDir"
    Safe-Copy -Source "$RepoRoot\catalog\hooks\require-powershell-description.sh" -Destination (Join-Path $hooksDir "require-powershell-description.sh") -Confirm:$true -CustomMessage "✓ $Scope require-powershell-description hook installed at: $hooksDir"
    Safe-Copy -Source "$RepoRoot\catalog\hooks\format-powershell-description.py" -Destination (Join-Path $hooksDir "format-powershell-description.py") -Confirm:$true -CustomMessage "✓ $Scope format-powershell-description hook installed at: $hooksDir"

    # Merge hook config into settings.json
    $settingsFile = Join-Path $TargetClaudeDir "settings.json"

    if (-not (Test-Path -LiteralPath $settingsFile)) {
        # Install-GitGuardrails will create it from the template (which includes both Bash and PowerShell description hooks)
        return
    }

    try {
        $existingJson = Read-JsonDocument $settingsFile
        if ($existingJson -isnot [Collections.IDictionary]) { throw 'settings root must be an object' }
        $hooksSlot = @($existingJson.GetEnumerator() | Where-Object { $_.Key -ceq 'hooks' })
        if ($hooksSlot.Count -eq 0 -or $null -eq $existingJson['hooks']) { $existingJson['hooks'] = [Collections.Specialized.OrderedDictionary]::new([StringComparer]::Ordinal) }
        elseif ($existingJson['hooks'] -isnot [Collections.IDictionary]) { throw 'existing hooks must be an object' }

        # Check Bash and PowerShell hooks separately so that an existing
        # install with only the Bash hook still picks up the PowerShell pair.
        $bashInstalled = $false
        $powershellInstalled = $false
        if ($existingJson['hooks'] -and $existingJson['hooks']['PreToolUse']) {
            foreach ($hookEntry in $existingJson['hooks']['PreToolUse']) {
                foreach ($h in $hookEntry['hooks']) {
                    if ($h['command']) {
                        if ($h['command'] -like "*require-powershell-description*") {
                            $powershellInstalled = $true
                        }
                        elseif ($h['command'] -like "*require-description*") {
                            $bashInstalled = $true
                        }
                    }
                }
            }
        }

        $hookPath = if ($Scope -eq "Global") { "~/.claude/hooks" } else { ".claude/hooks" }
        $entriesToAdd = @()

        if ($bashInstalled) {
            Write-Item -Message "✓ Require-description (Bash) hook already configured in settings.json" -Color "DarkGreen"
        }
        else {
            $entriesToAdd += [PSCustomObject]@{
                matcher = "Bash"
                hooks   = @(
                    [PSCustomObject]@{
                        type    = "command"
                        command = "powershell -NoProfile -ExecutionPolicy Bypass -File `"$hookPath/require-description.ps1`""
                    }
                )
            }
        }

        if ($powershellInstalled) {
            Write-Item -Message "✓ Description hooks (PowerShell) already configured in settings.json" -Color "DarkGreen"
        }
        else {
            $entriesToAdd += [PSCustomObject]@{
                matcher = "PowerShell"
                hooks   = @(
                    [PSCustomObject]@{
                        type    = "command"
                        command = "python $hookPath/format-powershell-description.py"
                    }
                )
            }
            $entriesToAdd += [PSCustomObject]@{
                matcher = "PowerShell"
                hooks   = @(
                    [PSCustomObject]@{
                        type    = "command"
                        command = "powershell -NoProfile -ExecutionPolicy Bypass -File `"$hookPath/require-powershell-description.ps1`""
                    }
                )
            }
        }

        if ($entriesToAdd.Count -gt 0) {
            if (-not $existingJson['hooks']) {
                $existingJson['hooks']['PreToolUse'] = @($entriesToAdd)
            }
            else {
                if (-not $existingJson['hooks']['PreToolUse']) {
                    $existingJson['hooks']['PreToolUse'] = @($entriesToAdd)
                }
                else {
                    $existingArray = @($existingJson['hooks']['PreToolUse'])
                    $existingArray += $entriesToAdd
                    $existingJson['hooks']['PreToolUse'] = $existingArray
                }
            }

            Write-JsonFile -Path $settingsFile -Object $existingJson
            $added = ($entriesToAdd | ForEach-Object { $_.matcher }) -join ", "
            Write-Item -Message "✓ $Scope settings.json updated with description hooks ($added)" -Color "DarkGreen"
        }
        Convert-ClaudeHookCommandsForWindows -SettingsFile $settingsFile -RepoRoot $RepoRoot -Scope $Scope
    }
    catch {
        Write-Item -Message "Warning: Could not merge description hooks into settings.json ($($_.Exception.Message))" -Color "Yellow"
        Write-Item -Message "  You may need to manually add the Bash and PowerShell PreToolUse hooks for require-description.sh, format-powershell-description.py, and require-powershell-description.sh" -Color "Yellow"
    }
}

function Install-CoreSettings {
    param([string]$RepoRoot, [string]$TargetClaudeDir, [string]$Scope)
    $settingsFile = Join-Path $TargetClaudeDir "settings.json"
    $templateFile = Join-Path $RepoRoot "catalog/hooks/settings.json"
    if (-not (Test-Path -LiteralPath $settingsFile)) {
        Write-Item -Message "Skip: settings.json not found, will be created by hook installer" -Color "DarkGray"
        return
    }
    # JSON key names are case-sensitive; PSCustomObject members are not.
    function New-CoreObject { return ,([Collections.Specialized.OrderedDictionary]::new([StringComparer]::Ordinal)) }
    function Get-CoreSlot {
        param($Document, [string]$Key)
        $node = $Document
        foreach ($part in $Key.Split('.')) {
            if ($node -isnot [Collections.IDictionary]) { return [pscustomobject]@{ Present=$false; Value=$null } }
            $property = @($node.GetEnumerator() | Where-Object { $_.Key -ceq $part })
            if ($property.Count -eq 0) { return [pscustomobject]@{ Present=$false; Value=$null } }
            $node = $property[0].Value
        }
        return [pscustomobject]@{ Present=$true; Value=$node }
    }
    function Set-CoreValue {
        param($Document, [string]$Key, $Value, [switch]$Remove)
        $parts = $Key.Split('.'); $node = $Document
        for ($i=0; $i -lt $parts.Count-1; $i++) {
            $slot = Get-CoreSlot $node $parts[$i]
            if (-not $slot.Present) {
                if ($Remove) { return $false }
                $node[$parts[$i]] = New-CoreObject
                $slot = Get-CoreSlot $node $parts[$i]
            }
            if ($slot.Value -isnot [Collections.IDictionary]) { return $false }
            $node = $slot.Value
        }
        $last = $parts[-1]; $slot = Get-CoreSlot $node $last
        if ($Remove) { if ($slot.Present) { [void]$node.Remove($last) }; return $true }
        $node[$last] = $Value
        return $true
    }
    function Test-CoreEqual {
        param($Left, $Right)
        return ((ConvertTo-Json -InputObject $Left -Depth 100 -Compress) -ceq (ConvertTo-Json -InputObject $Right -Depth 100 -Compress))
    }
    try {
        $existingJson = Read-JsonDocument $settingsFile
        $templateJson = Read-JsonDocument $templateFile
        if ($existingJson -isnot [Collections.IDictionary]) {
            Write-Warning "existing settings are not a valid object; preserving settings.json"
            return
        }
        if ($templateJson -isnot [Collections.IDictionary]) {
            Write-Warning "core settings template is not a valid object; preserving settings.json"
            return
        }
        $before = $existingJson | ConvertTo-Json -Depth 100 -Compress
        $envSlot = Get-CoreSlot $existingJson 'env'
        if ($envSlot.Present -and $envSlot.Value -isnot [Collections.IDictionary]) {
            Write-Warning "existing env is not an object; preserving it and skipping template env defaults"
        }
        $targetDirectory = [IO.Path]::GetFullPath($TargetClaudeDir).TrimEnd([char[]]'\/')
        $targetName = [IO.Path]::GetFileName($targetDirectory) + '/settings.json'
        $recordDirectory = Join-Path ([IO.Path]::GetDirectoryName($targetDirectory)) '.nexus-hub'
        $recordFile = Join-Path $recordDirectory 'core-settings-seeds.json'
        # v4.14.6: a key `nexus-hub settings` recorded as the user's choice is never re-seeded or upgraded.
        # The helper runs from the tree being installed (the installed copy may still be the previous
        # version at this point). A record that cannot be read stops seeding: never seed blindly.
        $ownedSkip = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
        $settingsCli = Join-Path $RepoRoot 'scripts\nexus_hub_cli.py'
        if (Test-Path -LiteralPath $settingsCli) {
            $settingsPython = @('python', 'py', 'python3') | Where-Object { Get-Command $_ -ErrorAction SilentlyContinue } | Select-Object -First 1
            $ownedText = $null
            if ($settingsPython) { $ownedText = (& $settingsPython $settingsCli settings owned-keys --json --home ([IO.Path]::GetDirectoryName($targetDirectory)) | Out-String) }
            if (-not $settingsPython -or $LASTEXITCODE -ne 0) {
                Write-Warning "could not read the Nexus-Hub Settings ownership record; core settings were not seeded"
                return
            }
            $ownedDocument = $ownedText | ConvertFrom-Json
            $ownedFile = $ownedDocument.dotted.PSObject.Properties | Where-Object { $_.Name -ceq '~/.claude/settings.json' }
            if ($ownedFile) { foreach ($ownedKey in @($ownedFile.Value)) { [void]$ownedSkip.Add([string]$ownedKey) } }
        }
        $seedRecord = New-CoreObject
        $seedRecord['schema_version'] = 1; $seedRecord['target'] = $targetName
        $seedRecord['values'] = New-CoreObject; $seedRecord['removed'] = @()
        $canRecord = $true; $recordExisted = Test-Path -LiteralPath $recordFile
        if ($recordExisted) {
            try {
                if ((Get-Item -LiteralPath $recordFile -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'linked record' }
                $loaded = Read-JsonDocument $recordFile
                $version = Get-CoreSlot $loaded 'schema_version'; $target = Get-CoreSlot $loaded 'target'
                $values = Get-CoreSlot $loaded 'values'; $removedSlot = Get-CoreSlot $loaded 'removed'
                $number = $version.Value -is [int] -or $version.Value -is [long] -or $version.Value -is [double]
                if (-not $number -or $version.Value -ne 1 -or $target.Value -cne $targetName -or $values.Value -isnot [Collections.IDictionary]) { throw 'invalid record' }
                if ($removedSlot.Present -and ($removedSlot.Value -isnot [array] -or @($removedSlot.Value | Where-Object { $_ -isnot [string] }).Count)) { throw 'invalid removals' }
                $seedRecord = $loaded
            } catch {
                $canRecord = $false
                Write-Warning "invalid or unreadable core-settings seed record; existing values and record preserved"
            }
        }
        $recordBefore = $seedRecord | ConvertTo-Json -Depth 100 -Compress
        $owned = [Collections.Specialized.OrderedDictionary]::new([StringComparer]::Ordinal)
        foreach ($property in $seedRecord['values'].GetEnumerator()) { $owned[$property.Key] = $property.Value }
        $removed = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
        $removedSlot = Get-CoreSlot $seedRecord 'removed'
        if ($removedSlot.Present) { foreach ($key in $removedSlot.Value) { [void]$removed.Add($key) } }
        foreach ($key in $removed) { $owned.Remove($key) }
        $desired = [Collections.Specialized.OrderedDictionary]::new([StringComparer]::Ordinal)
        foreach ($key in @('effortLevel','model')) {
            $slot = Get-CoreSlot $templateJson $key
            if ($slot.Present) { $desired[$key] = $slot.Value }
        }
        if ($templateJson['env'] -is [Collections.IDictionary]) {
            foreach ($property in $templateJson['env'].GetEnumerator()) { $desired['env.'+$property.Key] = $property.Value }
        }
        if ($templateJson['modelSettings'] -is [Collections.IDictionary]) {
            foreach ($model in $templateJson['modelSettings'].GetEnumerator()) {
                if ($model.Value -is [Collections.IDictionary]) {
                    foreach ($property in $model.Value.GetEnumerator()) { $desired['modelSettings.'+$model.Key+'.'+$property.Key] = $property.Value }
                }
            }
        }
        $scalar = Get-CoreSlot $existingJson 'effortLevel'; $effortEnv = Get-CoreSlot $existingJson 'env.CLAUDE_CODE_EFFORT_LEVEL'
        $userScalar = $scalar.Present -and -not ($owned.Contains('effortLevel') -and (Test-CoreEqual $scalar.Value $owned['effortLevel']))
        $userEnv = $effortEnv.Present -and -not ($owned.Contains('env.CLAUDE_CODE_EFFORT_LEVEL') -and (Test-CoreEqual $effortEnv.Value $owned['env.CLAUDE_CODE_EFFORT_LEVEL']))
        $userPair = $userScalar -or $userEnv
        $userModel = $false
        if ($existingJson['modelSettings'] -is [Collections.IDictionary]) {
            foreach ($model in $existingJson['modelSettings'].GetEnumerator()) {
                if ($model.Value -isnot [Collections.IDictionary]) { continue }
                $level = Get-CoreSlot $model.Value 'effortLevel'; $modelKey = 'modelSettings.'+$model.Key+'.effortLevel'
                if ($level.Present -and -not (Test-CoreEqual $level.Value $templateJson['effortLevel']) -and
                    -not ($owned.Contains($modelKey) -and (Test-CoreEqual $level.Value $owned[$modelKey]))) { $userModel = $true }
            }
        }
        # A recorded per-model level that is now absent was cleared by the user.
        foreach ($key in @($removed) + @($owned.Keys) + @($ownedSkip)) {
            if ($key -cnotmatch '^modelSettings\.(.+)\.effortLevel$') { continue }
            $modelName = $Matches[1]; $entry = $null
            if ($existingJson['modelSettings'] -is [Collections.IDictionary]) { $entry = $existingJson['modelSettings'][$modelName] }
            if ($entry -isnot [Collections.IDictionary] -or -not (Get-CoreSlot $entry 'effortLevel').Present) { $userModel = $true }
        }
        $userAlternative = ($userScalar -and -not (Test-CoreEqual $scalar.Value $templateJson['effortLevel'])) -or $userEnv -or $userModel
        if (-not $desired.Contains('env.CLAUDE_CODE_EFFORT_LEVEL') -and -not $ownedSkip.Contains('env.CLAUDE_CODE_EFFORT_LEVEL')) {
            if ($effortEnv.Present -and $owned.Contains('env.CLAUDE_CODE_EFFORT_LEVEL') -and (Test-CoreEqual $effortEnv.Value $owned['env.CLAUDE_CODE_EFFORT_LEVEL'])) {
                [void](Set-CoreValue $existingJson 'env.CLAUDE_CODE_EFFORT_LEVEL' $null -Remove)
            }
            $owned.Remove('env.CLAUDE_CODE_EFFORT_LEVEL')
        }
        $created = Get-Variable -Name NexusCoreSettingsCreatedPath -Scope Script -ErrorAction SilentlyContinue
        $fresh = $created -and $created.Value -ceq $settingsFile
        $blockedModels = $false
        foreach ($key in $desired.Keys) {
            $current = Get-CoreSlot $existingJson $key; $value = $desired[$key]
            if ($ownedSkip.Contains($key)) {
                continue
            } elseif ($removed.Contains($key)) {
                if ($fresh -and $current.Present -and (Test-CoreEqual $current.Value $value)) { [void](Set-CoreValue $existingJson $key $null -Remove) }
                $owned.Remove($key)
            } elseif (-not $current.Present -and $owned.Contains($key)) {
                [void]$removed.Add($key); $owned.Remove($key)
            } elseif ($current.Present) {
                if (($owned.Contains($key) -and (Test-CoreEqual $current.Value $owned[$key])) -or ($fresh -and (Test-CoreEqual $current.Value $value))) {
                    [void](Set-CoreValue $existingJson $key $value); $owned[$key] = $value
                } else { $owned.Remove($key) }
            } elseif ((($key -ceq 'effortLevel' -or $key -ceq 'env.CLAUDE_CODE_EFFORT_LEVEL') -and $userPair) -or ($key.StartsWith('modelSettings.',[StringComparison]::Ordinal) -and $userAlternative)) {
                continue
            } elseif (Set-CoreValue $existingJson $key $value) { $owned[$key] = $value }
            elseif ($key.StartsWith('modelSettings.',[StringComparison]::Ordinal)) { $blockedModels = $true }
        }
        if ($blockedModels) { Write-Warning "user-owned modelSettings parents are not objects; preserving them and skipping affected defaults" }
        $after = $existingJson | ConvertTo-Json -Depth 100 -Compress
        if ($after -cne $before) {
            Write-JsonFile -Path $settingsFile -Object $existingJson
            Write-Item -Message "[OK] $Scope settings.json seeded absent core settings or upgraded recorded seeds; user-owned values preserved" -Color 'DarkGreen'
        } else { Write-Item -Message "[OK] Core settings already present; existing values preserved" -Color 'DarkGreen' }
        $seedRecord['removed'] = @($removed | Sort-Object -CaseSensitive)
        $seedRecord['values'] = $owned
        $recordAfter = $seedRecord | ConvertTo-Json -Depth 100 -Compress
    } catch {
        Write-Warning "Could not set core settings; check settings.json"
        Write-Warning "Manually copy absent core settings and template env keys from $templateFile to $settingsFile"
        return
    }
    if ($canRecord -and ($recordExisted -or $owned.Count -gt 0 -or $removed.Count -gt 0) -and ($recordAfter -cne $recordBefore -or -not $recordExisted)) {
        $recordTemp = $null
        try {
            [void][IO.Directory]::CreateDirectory($recordDirectory)
            $recordTemp = Join-Path $recordDirectory ([IO.Path]::GetRandomFileName())
            [IO.File]::WriteAllText($recordTemp, ($seedRecord | ConvertTo-Json -Depth 100), (New-Object Text.UTF8Encoding($false)))
            if ([IO.File]::Exists($recordFile)) { [IO.File]::Replace($recordTemp, $recordFile, [NullString]::Value) }
            else { [IO.File]::Move($recordTemp, $recordFile) }
        } catch { Write-Warning "core settings applied but seed ownership could not be recorded" }
        finally { if ($recordTemp -and [IO.File]::Exists($recordTemp)) { Remove-Item -LiteralPath $recordTemp -ErrorAction SilentlyContinue } }
    }
}

# --- Git Commit-Msg Hook ---

function Install-GitCommitMsgHook {
    param([string]$RepoRoot)

    $hookSrc = Join-Path $RepoRoot "catalog\hooks\commit-msg"
    $templateHooksDir = Join-Path $env:USERPROFILE ".git-templates\hooks"

    if (-not (Test-Path $hookSrc)) {
        Write-Item -Message "Skip: catalog/hooks/commit-msg not found" -Color "DarkGray"
        return
    }

    if (-not (Test-Path $templateHooksDir)) {
        New-Item -ItemType Directory -Force -Path $templateHooksDir | Out-Null
    }

    Copy-Item -Path $hookSrc -Destination (Join-Path $templateHooksDir "commit-msg") -Force
    Write-Item -Message "[OK] Git commit-msg hook installed at: $templateHooksDir\commit-msg" -Color "Green"

    # Register the template directory so all future repos inherit the hook
    git config --global init.templateDir "~/.git-templates" 2>$null
    Write-Item -Message "[OK] git config --global init.templateDir set to ~/.git-templates" -Color "Green"
    Write-Item -Message "  Note: run 'git init' in existing repos to apply the hook there too" -Color "DarkGray"
}

# --- Git Pre-Push Size Guard ---

function Install-GitPrePushHook {
    param([string]$RepoRoot)

    $hookSrc = Join-Path $RepoRoot "catalog\hooks\pre-push"
    # Ask git where "~/.git-templates" is: its home is HOME, else HOMEDRIVE+HOMEPATH.
    $templateRoot = & git -c "nexus.templates=~/.git-templates" config --path --get nexus.templates 2>$null
    if (-not $templateRoot) { $templateRoot = Join-Path $env:USERPROFILE ".git-templates" }
    $templateHooksDir = Join-Path $templateRoot "hooks"
    $templateHook = Join-Path $templateHooksDir "pre-push"

    if (-not (Test-Path -LiteralPath $hookSrc -PathType Leaf)) {
        Write-Item -Message "Skip: catalog/hooks/pre-push not found" -Color "DarkGray"
        return
    }
    # A pre-push hook the user wrote is theirs; only a Nexus-Hub copy is replaced.
    if ((Test-Path -LiteralPath $templateHook) -and -not (Select-String -LiteralPath $templateHook -SimpleMatch "[Nexus-Hub: pre-push]" -Quiet)) {
        Write-Item -Message "Skip: $templateHook is your own hook and was left unchanged" -Color "Yellow"
        return
    }

    if (-not (Test-Path -LiteralPath $templateHooksDir)) {
        New-Item -ItemType Directory -Force -Path $templateHooksDir | Out-Null
    }

    # Git for Windows runs pre-push through its own sh, so the bash file is the one
    # installed (git never runs a .ps1 by itself). A CRLF shebang would fail every push.
    $content = [System.IO.File]::ReadAllText($hookSrc).Replace("`r`n", "`n")
    [System.IO.File]::WriteAllText($templateHook, $content, (New-Object System.Text.UTF8Encoding($false)))
    # On Linux and macOS (PowerShell 7) git ignores a hook without the executable bit.
    if ([System.Environment]::OSVersion.Platform -eq [System.PlatformID]::Unix) {
        & chmod +x $templateHook
    }
    Write-Item -Message "[OK] Git pre-push size guard installed at: $templateHook" -Color "Green"
    Write-Item -Message "  Note: run 'git init' in existing repos to add it there too" -Color "DarkGray"
}

# --- Permission Installation ---

# Ensure the OpenAI Codex CLI is present before writing its config. Nexus-Hub
# configures Codex permissions on every install; when the CLI is absent the
# config is never validated until the user installs Codex later, so install it
# now (via npm) when missing. Non-fatal: a failed or skipped install only prints
# a hint and never aborts the installer.
function Ensure-CodexCli {
    if (Get-Command codex -ErrorAction SilentlyContinue) {
        Write-Item -Message "[OK] Codex CLI detected" -Color "DarkGreen"
        return
    }
    if (Get-Command npm -ErrorAction SilentlyContinue) {
        Write-Item -Message "Codex CLI not found; installing (npm install -g @openai/codex)..." -Color "Gray"
        try {
            & npm install -g @openai/codex 2>$null | Out-Null
        } catch {}
        if (Get-Command codex -ErrorAction SilentlyContinue) {
            Write-Item -Message "[OK] Codex CLI installed" -Color "DarkGreen"
        } else {
            Write-Item -Message "Warning: could not auto-install Codex CLI. Install manually: npm install -g @openai/codex" -Color "Yellow"
        }
    } else {
        Write-Item -Message "Codex CLI not found and npm is unavailable. Install Node.js, then run: npm install -g @openai/codex" -Color "Yellow"
    }
}

# v3.15.6 / AC5 -- opt-in hardened deny/ask overlay. Mirrors
# merge_strict_permissions() in installer.sh.
#
# Union-merges the `deny` and `ask` arrays from claude-permissions-strict.json
# into settings.json. Three deliberate properties:
#   * ADDITIVE: a user's existing deny/ask entries are never removed.
#   * NO defaultMode: that key's documented value set is unverified in this repo
#     (the v3.16.0 autonomy plan schedules confirming it), and "default" is
#     already Claude Code's behavior, so writing it would be a schema bet on a
#     user's config file with no benefit.
#   * SEPARATE from Install-Permissions: that function returns early in its
#     allow-merge path (nothing new to add, merge failed), so calling this from
#     inside it would silently skip the overlay in the common "allow list already
#     up to date" case. It is invoked from the call site instead.
function Merge-StrictPermissions {
    param(
        [string]$SettingsFile,
        [string]$OverlayFile,
        [string]$Scope
    )

    if (-not (Test-Path -LiteralPath $OverlayFile)) {
        Write-Item -Message "Skip: strict permissions overlay not found" -Color "DarkGray"
        return
    }
    if (-not (Test-Path -LiteralPath $SettingsFile)) {
        Write-Item -Message "Skip: settings.json not present, cannot apply the strict overlay" -Color "DarkGray"
        return
    }

    try {
        $overlay = Read-JsonDocument $OverlayFile
        $existing = Read-JsonDocument $SettingsFile
        if ($existing -isnot [Collections.IDictionary] -or $overlay -isnot [Collections.IDictionary]) { throw 'settings and overlay roots must be objects' }
        $overlaySlot = @($overlay.GetEnumerator() | Where-Object { $_.Key -ceq 'permissions' })
        if ($overlaySlot.Count -eq 0 -or $overlay['permissions'] -isnot [Collections.IDictionary]) { throw 'overlay permissions must be an object' }
        $permissionSlot = @($existing.GetEnumerator() | Where-Object { $_.Key -ceq 'permissions' })
        if ($permissionSlot.Count -eq 0) {
            $existing['permissions'] = [Collections.Specialized.OrderedDictionary]::new([StringComparer]::Ordinal)
        } elseif ($existing['permissions'] -isnot [Collections.IDictionary]) { throw 'existing permissions must be an object' }

        $permissions = $existing['permissions']
        $added = 0
        foreach ($key in @("deny", "ask")) {
            $overlayKey = @($overlay['permissions'].GetEnumerator() | Where-Object { $_.Key -ceq $key })
            if ($overlayKey.Count -eq 0) { continue }
            $overlayValue = $overlay['permissions'][$key]
            if ($overlayValue -isnot [array] -or @($overlayValue | Where-Object { $_ -isnot [string] }).Count) { throw 'overlay deny/ask entries must be string arrays' }
            $overlayEntries = @($overlayValue)
            if ($overlayEntries.Count -eq 0) { continue }

            $currentKey = @($permissions.GetEnumerator() | Where-Object { $_.Key -ceq $key })
            $current = @()
            if ($currentKey.Count -gt 0) {
                $currentValue = $permissions[$key]
                if ($currentValue -isnot [array] -or @($currentValue | Where-Object { $_ -isnot [string] }).Count) { throw 'existing deny/ask entries must be string arrays' }
                $current = @($currentValue)
            }
            $merged = @($current + $overlayEntries | Select-Object -Unique)
            $added += @($merged | Where-Object { $current -cnotcontains $_ }).Count
            $permissions[$key] = $merged
        }

        if ($added -eq 0) {
            Write-Item -Message "[OK] Strict deny/ask entries already up to date (0 new)" -Color "DarkGreen"
            return
        }

        $backupPath = "$SettingsFile.bak.$(Get-Date -Format 'yyyyMMdd-HHmmss')"
        Copy-Item -LiteralPath $SettingsFile -Destination $backupPath -Force
        Write-Item -Message "  Backup created: $backupPath" -Color "DarkGray"

        Write-JsonFile -Path $SettingsFile -Object $existing
        Write-Item -Message "[OK] $Scope STRICT permission overlay applied ($added new deny/ask entries)" -Color "DarkGreen"
        Write-Item -Message "  Denied: version-control hook/config writes, interpreter paths, git execution-indirection commands" -Color "Gray"
        Write-Item -Message "  Ask: harness settings and hooks, editor task/launch config, editor rules" -Color "Gray"
    }
    catch {
        Write-Item -Message "Warning: Could not merge the strict permission overlay ($($_.Exception.Message))" -Color "Yellow"
    }
}

# v3.17.0 Phase 1.2 -- the single permission-merge path for BOTH installers.
#
# Delegates to scripts/merge_permissions.py, which installer.sh calls identically.
# One implementation, two thin callers.
#
# PARITY DEBT PAID: this installer previously performed its own native JSON merge.
# That merge was a pure union, so an entry DELETED from a shipped template was never
# removed from an existing user's config -- meaning the Phase 1.1 hardening reached
# macOS and Linux users on upgrade and Windows users never. Porting rather than
# re-implementing is the only correct fix: removal safety depends on the shipped-entry
# manifest at ~/.nexus-hub/permissions-manifest.json, and a second implementation of
# that bookkeeping is precisely the drift this phase exists to eliminate.
#
# Returns $true on success, $false when the sync failed.
function Merge-PermissionsViaHelper {
    param(
        [string]$RepoRoot,
        [string]$TemplateFile,
        [string]$SettingsFile,
        [string]$Key,               # permissions.allow | tools.allowed | allowedDomains
        [string]$Platform,          # manifest key: CLAUDE, GEMINI, ...
        [string]$SetTrueKey,        # set ONE literal boolean key instead (Copilot)
        [switch]$Codex              # reconcile Codex's TOML profile (SettingsFile = config.toml)
    )

    $helper = Join-Path $RepoRoot "scripts\merge_permissions.py"
    if (-not (Test-Path $helper)) {
        Write-Item -Message "Warning: merge helper not found at $helper" -Color "Yellow"
        return $false
    }

    $py = Resolve-PythonExecutable
    if (-not $py) {
        Write-Item -Message "Warning: Python not found, cannot sync permissions automatically" -Color "Yellow"
        return $false
    }

    $settingsDir = Split-Path -Parent $SettingsFile
    if ($settingsDir -and -not (Test-Path $settingsDir)) {
        New-Item -ItemType Directory -Force -Path $settingsDir | Out-Null
    }

    $helperArgs = @($helper, "--settings", $SettingsFile)
    if ($Codex) {
        $helperArgs += @("--codex", "--template", $TemplateFile)
    }
    elseif ($SetTrueKey) {
        $helperArgs += @("--set-true", $SetTrueKey)
    }
    else {
        $manifest = Join-Path (Join-Path $env:USERPROFILE ".nexus-hub") "permissions-manifest.json"
        $helperArgs += @("--template", $TemplateFile, "--key", $Key,
                         "--manifest", $manifest, "--platform", $Platform)
    }

    # Deliberately NO `2>&1` here. In Windows PowerShell 5.1 redirecting a native
    # command's stderr wraps each line in an ErrorRecord (NativeCommandError) and
    # sets $? to $false even on a clean exit, which turns a good run into a visible
    # error. The helper reports BOTH its count and its removals on stdout for exactly
    # this reason, so there is nothing to redirect; real errors reach the console
    # on their own.
    $output = & $py @helperArgs
    if ($LASTEXITCODE -ne 0) {
        Write-Item -Message "Warning: could not sync permissions into $SettingsFile" -Color "Yellow"
        return $false
    }

    # Report each retired entry rather than removing anything silently from a file
    # the user may have hand-edited.
    foreach ($line in $output) {
        if ($line -like "removed: *" -or $line -like "set: *") {
            Write-Item -Message "  $line" -Color "DarkGray"
        }
    }
    return $true
}

# v3.17.0 Phase 1.2: the $Scope parameter is now load-bearing. It was documented as
# "Global" or "Workspace" since v0.9.x, but every call site passed "Global" and
# Install-Workspace never called this function at all, so a -Workspace install
# received no permission baseline on any operating system.
#
# Only CLAUDE is wired at workspace scope. The other three skip WITH A NOTE rather
# than guessing:
#   * GEMINI / CODEX -- no project-scoped permission path is documented well enough
#     to write. A guessed path is worse than none: it looks configured and is not.
#   * COPILOT -- its surface is .vscode\settings.json, which is COMMIT-VISIBLE. The
#     plan forbids pushing a permission grant into a user's repository history
#     without an explicit maintainer decision (same reasoning that made the v3.11.0
#     Copilot .github\skills\ surface opt-in).
function Install-Permissions {
    param(
        [string]$RepoRoot,
        [string]$Platform,          # "CLAUDE", "GEMINI", "CODEX", "COPILOT"
        [string]$Scope,             # "Global" or "Workspace"
        [string]$TargetPath         # project root; required when Scope is "Workspace"
    )

    if ($Scope -eq "Workspace") {
        if (-not $TargetPath -or -not (Test-Path $TargetPath)) {
            Write-Item -Message "Skip: workspace permissions need a valid target path" -Color "DarkGray"
            return
        }
        switch ($Platform) {
            "GEMINI" {
                Write-Item -Message "Skip: Gemini has no documented project-scoped permission path (global scope only)" -Color "DarkGray"
                return
            }
            "CODEX" {
                Write-Item -Message "Skip: Codex has no documented project-scoped permission path (global scope only)" -Color "DarkGray"
                return
            }
            "COPILOT" {
                Write-Item -Message "Skip: Copilot's only permission surface is .vscode\settings.json, which is commit-visible" -Color "DarkGray"
                Write-Item -Message "  A workspace grant there would enter your repository history; use a global install instead." -Color "Gray"
                return
            }
        }
    }

    $permDir = Join-Path $RepoRoot "configs\permissions"

    switch ($Platform) {
        "CLAUDE" {
            $configDir = Join-Path $env:USERPROFILE ".claude"
            $settingsFile = Join-Path $configDir "settings.json"
            $templateFile = Join-Path $permDir "claude-permissions.json"

            if (-not (Test-Path $templateFile)) {
                Write-Item -Message "Skip: Claude permissions template not found" -Color "DarkGray"
                return
            }

            if ($Scope -eq "Workspace") {
                # settings.local.json, NEVER settings.json: the latter is
                # commit-visible and would push a permission grant into the user's
                # repository history. Confirmed target (maintainer decision,
                # v3.17.0 Phase 1.2).
                $configDir = Join-Path $TargetPath ".claude"
                $settingsFile = Join-Path $configDir "settings.local.json"
            }

            # v3.17.0: one path for create AND merge, shared with installer.sh. The
            # helper creates the file when absent, unions new entries, retires entries
            # a prior Nexus-Hub version shipped and this one no longer does (never a
            # user's own entry), backs up before any change, writes atomically, and
            # strips the template's `_`-prefixed documentation keys.
            if (Merge-PermissionsViaHelper -RepoRoot $RepoRoot -TemplateFile $templateFile `
                    -SettingsFile $settingsFile -Key "permissions.allow" -Platform "CLAUDE") {
                Write-Item -Message "[OK] $Scope auto-approve permissions synced in settings.json" -Color "DarkGreen"
            }
            else {
                return
            }

            Write-Item -Message "  Auto-approved: file reads, search (Glob/Grep), web search, git read-only commands" -Color "Gray"
            Write-Item -Message "  WebFetch: scoped to trusted domains (see $settingsFile to customize)" -Color "Gray"
            Write-Item -Message "  NOT auto-approved: file writes, destructive commands, git mutations, package installs" -Color "Gray"
            Write-Item -Message "  Config: $settingsFile" -Color "Gray"

            # A workspace grant is only private if the file is actually ignored.
            # settings.local.json is Claude Code's local-only convention, but nothing
            # guarantees THIS repository ignores it, so check rather than assume.
            if ($Scope -eq "Workspace" -and (Get-Command git -ErrorAction SilentlyContinue)) {
                & git -C $TargetPath check-ignore -q $settingsFile
                if ($LASTEXITCODE -ne 0) {
                    Write-Item -Message "  Note: $settingsFile is NOT git-ignored in this project." -Color "DarkYellow"
                    Write-Item -Message "  Add '.claude/settings.local.json' to .gitignore so the grant stays local." -Color "DarkYellow"
                }
            }
        }

        "GEMINI" {
            $configDir = Join-Path $env:USERPROFILE ".gemini"
            $settingsFile = Join-Path $configDir "settings.json"
            $templateFile = Join-Path $permDir "gemini-permissions.json"

            if (-not (Test-Path $templateFile)) {
                Write-Item -Message "Skip: Gemini permissions template not found" -Color "DarkGray"
                return
            }

            # v3.17.0 amendment A3, bug 1: this branch previously gated on fixed
            # sentinels ('"ReadFileTool"' and '"allowedDomains"') to decide whether
            # permissions were already configured. That is the identical stale-marker
            # defect the CLAUDE branch was fixed for, and the bash sibling's
            # `grep -q 'run_shell_command(docker ps)'` twin: because the sentinel
            # entries are present in every existing user's settings.json, the branch
            # returned early forever and those users never received newly-shipped
            # entries -- including, critically, the v3.17.0 Phase 1.1 hardening. The
            # sentinel is replaced by the same count-and-sync helper the CLAUDE branch
            # uses, which is idempotent by construction and needs no marker.
            $geminiOk = $true
            if (-not (Merge-PermissionsViaHelper -RepoRoot $RepoRoot -TemplateFile $templateFile `
                    -SettingsFile $settingsFile -Key "tools.allowed" -Platform "GEMINI")) {
                $geminiOk = $false
            }
            if (-not (Merge-PermissionsViaHelper -RepoRoot $RepoRoot -TemplateFile $templateFile `
                    -SettingsFile $settingsFile -Key "allowedDomains" -Platform "GEMINI_DOMAINS")) {
                $geminiOk = $false
            }
            if ($geminiOk) {
                Write-Item -Message "[OK] $Scope auto-approve permissions synced in settings.json" -Color "DarkGreen"
            }
            else {
                return
            }

            Write-Item -Message "  Auto-approved: file reads, search, web search, git read-only shell commands" -Color "Gray"
            Write-Item -Message "  Domains: scoped to trusted list (see $settingsFile to customize)" -Color "Gray"
            Write-Item -Message "  Limitation: piped commands bypass allowlists (upstream issue)" -Color "Gray"
            Write-Item -Message "  Config: $settingsFile" -Color "Gray"
        }

        "CODEX" {
            Ensure-CodexCli
            $configFile = Join-Path (Join-Path $env:USERPROFILE ".codex") "config.toml"
            $templateFile = Join-Path $permDir "codex-permissions.toml"

            if (-not (Test-Path $templateFile)) {
                Write-Item -Message "Skip: Codex permissions template not found" -Color "DarkGray"
                return
            }

            # The shared helper reconciles against the template on every run and, on
            # Windows, removes the read-restricting profile that Codex's unelevated
            # sandbox refuses to run (it is also Codex's fallback when elevated setup
            # is unavailable), leaving sandbox_mode as the single sandbox setting.
            if (-not (Merge-PermissionsViaHelper -RepoRoot $RepoRoot -TemplateFile $templateFile `
                    -SettingsFile $configFile -Codex)) {
                return
            }
            Write-Item -Message "✓ $Scope config.toml permissions in sync with the Nexus-Hub template" -Color "DarkGreen"
            Write-Item -Message "  Windows: no permissions profile (the unelevated sandbox cannot enforce read limits); sandbox_mode applies" -Color "Gray"
            Write-Item -Message "  Note: Codex does not support per-command Bash allowlisting" -Color "Gray"
            Write-Item -Message "  Config: $configFile" -Color "Gray"
        }

        "COPILOT" {
            $templateFile = Join-Path $permDir "copilot-permissions.json"

            if (-not (Test-Path $templateFile)) {
                Write-Item -Message "Skip: Copilot permissions template not found" -Color "DarkGray"
                return
            }

            # Locate VS Code settings.json
            $vscodeSettingsFile = Join-Path $env:APPDATA "Code\User\settings.json"
            if (-not (Test-Path $vscodeSettingsFile)) {
                Write-Item -Message "Skip: VS Code settings.json not found at $vscodeSettingsFile" -Color "DarkGray"
                Write-Item -Message "  Copilot permissions require VS Code. Install VS Code and retry." -Color "Gray"
                return
            }

            # v3.17.0: routed through the shared helper so both installers write this
            # key with one implementation (it takes its own timestamped backup, writes
            # atomically, and no-ops when the key is already true). The bash sibling
            # previously required `jq` here and skipped without it, which is what made
            # its Git-Bash path unreachable.
            if (Merge-PermissionsViaHelper -RepoRoot $RepoRoot -SettingsFile $vscodeSettingsFile `
                    -SetTrueKey "github.copilot.chat.codeGeneration.useInstructionFiles") {
                Write-Item -Message "[OK] $Scope VS Code settings updated with Copilot instruction file support" -Color "DarkGreen"
            }
            else {
                return
            }

            Write-Item -Message "  Limitation: Copilot lacks per-command/per-domain auto-approve" -Color "Gray"
            Write-Item -Message "  Only useInstructionFiles is enabled (behavioral guardrails via .github/copilot-instructions.md)" -Color "Gray"
            Write-Item -Message "  Blanket auto-approve is NOT set (cannot distinguish reads from writes)" -Color "Gray"
            Write-Item -Message "  Config: $vscodeSettingsFile" -Color "Gray"
        }
    }
}

# --- Install Functions ---

function Install-Global {
    param ($RepoRoot)
    Restore-Title
    # Each main section is a "▶ UPPERCASE" banner (Write-CenteredBanner prepends
    # its own single blank line); there is no separate "Global Installation"
    # super-header - the scope is already stated in the welcome + farewell lines.
    Write-CenteredBanner -Text "SKILLS & COMMANDS"

    # Scope/platform/overwrite are resolved once at startup (v3.7.0 / Phase 2):
    # $script:OverwriteMode and $script:SelectedPlatforms are already set, so no
    # interactive Overwrite/platform prompts here.
    $platforms = $script:SelectedPlatforms
    Reset-UndetectedPlatforms
    Write-Host ""
    Write-Host "Checking User Profile ($env:USERPROFILE)..." -ForegroundColor Gray

    # Per-provider install blocks gated on the --platforms subset
    # ($platforms -contains <KEY>). The output groups by organization
    # (Anthropic / OpenAI / Google / Microsoft / Anysphere / OpenCode / Nexus);
    # each provider has a single colored Write-Header line and its platforms
    # listed underneath.

    # --- Anthropic -- Claude Code ----------------------------------------
    if ($platforms -contains "CLAUDE") {
        Write-Header -Provider "ANTHROPIC"
        $globalClaude = Join-Path $env:USERPROFILE ".claude"
        if (-not (Test-Path $globalClaude)) { New-Item -ItemType Directory -Force -Path $globalClaude | Out-Null }

        # Global CLAUDE.md (concise WHAT/WHY/HOW template).
        $script:ProjectName = "Global"
        $script:OSContext = "I am a Windows user. Ensure shell commands are PowerShell-compatible."
        $script:PrimaryLanguage = ""
        $script:PackageManager = ""
        $script:BuildTool = ""
        $script:TestFramework = ""
        $script:LintTool = ""
        $script:BuildCmd = "# specify build command"
        $script:TestCmd = "# specify test command"
        $script:LintCmd = "# specify lint command"
        $script:NonObviousTooling = "- (configure per project with /setup project)"

        # Claude is the one bespoke (non-registry) install. Each helper below
        # prints its own progress via Write-Host; run every step quietly
        # (`6>$null` redirects PowerShell's information stream, which is where
        # Write-Host writes since PS 5.0, suppressing the "Merging..." lines and
        # per-step notices) and render ONE unified checklist afterward so Claude
        # reads identically to the registry platforms. DF-001: the registry
        # runner renders CLAUDE.md; the Safe-Folder-Copy block does the mirror.
        # v3.16.1: Get-CatalogSource returns the filtered stage when a selection
        # is active and the real catalog otherwise, so the no-selector path is
        # unchanged.
        Flatten-SkillsInto -Source (Get-CatalogSource -RepoRoot $RepoRoot -Surface "skills")   -Destination (Join-Path $globalClaude "skills")   6>$null
        Safe-Folder-Copy -Source (Get-CatalogSource -RepoRoot $RepoRoot -Surface "commands") -Destination (Join-Path $globalClaude "commands") 6>$null
        Safe-Folder-Copy -Source (Get-CatalogSource -RepoRoot $RepoRoot -Surface "agents")   -Destination (Join-Path $globalClaude "agents")   6>$null
        Safe-Folder-Copy -Source "$RepoRoot\catalog\rules"    -Destination (Join-Path $globalClaude "rules")    6>$null
        # Org rules are seeded by the registry after refresh-mode catalog pruning.
        Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "global" -IntegrationKey "claude" -DisplayName "CLAUDE.md (instruction file)" -InstructionOnly 6>$null

        $mcpConfigDest = Join-Path $globalClaude "mcp-configs"
        if (-not (Test-Path $mcpConfigDest)) { New-Item -ItemType Directory -Force -Path $mcpConfigDest | Out-Null }
        Safe-Copy -Source "$RepoRoot\catalog\mcp-configs\mcp-servers.json" -Destination (Join-Path $mcpConfigDest "mcp-servers.json") -Confirm:$false 6>$null

        Install-GitGuardrails      -RepoRoot $RepoRoot -TargetClaudeDir $globalClaude -Scope "Global" 6>$null
        Install-UsageDisplay       -RepoRoot $RepoRoot -TargetClaudeDir $globalClaude -Scope "Global" 6>$null
        Install-RequireDescription -RepoRoot $RepoRoot -TargetClaudeDir $globalClaude -Scope "Global" 6>$null
        Install-CoreSettings       -RepoRoot $RepoRoot -TargetClaudeDir $globalClaude -Scope "Global" 6>$null

        # Unified checklist, built from the resulting on-disk state.
        Write-Item -Message "Claude Code" -Color "Gray"
        if (Test-Path (Join-Path $globalClaude "CLAUDE.md")) { Write-ChecklistRow -Label "Core Files" -State "ok" -Detail (Join-Path $globalClaude "CLAUDE.md") }
        if (Test-Path (Join-Path $globalClaude "skills"))    { Write-ChecklistRow -Label "Skills" -State "ok" -Detail (Join-Path $globalClaude "skills") }
        if (Test-Path (Join-Path $globalClaude "commands"))  { Write-ChecklistRow -Label "Commands" -State "ok" -Detail (Join-Path $globalClaude "commands") }
        if (Test-Path (Join-Path $globalClaude "agents"))    { Write-ChecklistRow -Label "Agents" -State "ok" -Detail (Join-Path $globalClaude "agents") }
        if (Test-Path (Join-Path $globalClaude "rules"))     { Write-ChecklistRow -Label "Rules" -State "ok" -Detail (Join-Path $globalClaude "rules") }
        if (Test-Path (Join-Path $globalClaude "settings.json")) {
            Write-ChecklistRow -Label "Hooks" -State "ok" -Detail "git-guardrails, usage, require-description, compress-output"
            Write-ChecklistRow -Label "Core Settings" -State "ok" -Detail "settings.json retained; existing values preserved (see warnings above)"
        }
    }

    # --- OpenAI -- Codex --------------------------------------------------
    if ($platforms -contains "CODEX") {
        $globalCodexDir = Join-Path $env:USERPROFILE ".codex"
        if (-not (Test-Path $globalCodexDir)) { New-Item -ItemType Directory -Force -Path $globalCodexDir | Out-Null }
        # The codex integration flattens skills to ~/.codex/skills AND
        # ~/.agents/skills, emits every command as a skill plus a legacy prompt,
        # and renders ~/.codex/AGENTS.md. Since v3.15.8 it also writes
        # ~/.codex/agents/*.toml (custom agents) and merges ~/.codex/hooks.json +
        # ~/.codex/hooks/, enabling [features] hooks in ~/.codex/config.toml (see
        # docs/policy/platform-read-contracts.md). Each hook registration carries
        # Codex's commandWindows override, so a Windows user runs the .ps1 sibling
        # of the same guardrail rather than getting no hook at all.
        Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "global" -IntegrationKey "codex" -DisplayName "Codex" -Provider "OPENAI"
    }

    # --- Google -- Gemini / Antigravity 2.0 / Gemini CLI ----------------
    # The GOOGLE header is shared by up to three platforms, so it prints eagerly
    # only when a platform that always renders (Gemini IDE / Antigravity 2.0) is
    # selected. Gemini CLI (non-enterprise) is a deliberate skip -> the group.
    $googleRenders = ($platforms -contains "GEMINI") -or ($platforms -contains "ANTIGRAVITY2")
    if ($googleRenders) { Write-Header -Provider "GOOGLE" }
    if ($platforms -contains "GEMINI") {
        $globalGeminiDir = Join-Path $env:USERPROFILE ".gemini"
        if (-not (Test-Path $globalGeminiDir)) { New-Item -ItemType Directory -Force -Path $globalGeminiDir | Out-Null }
        # Renders GEMINI.md and mirrors the catalog to ~/.gemini/{skills,workflows,agents,rules}.
        Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "global" -IntegrationKey "gemini" -DisplayName "Gemini IDE"
    }
    if ($platforms -contains "ANTIGRAVITY2") {
        Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "global" -IntegrationKey "antigravity2" -DisplayName "Antigravity 2.0 + CLI"
    }
    if ($platforms -contains "GEMINI_CLI") {
        if ($Enterprise) {
            # GEMINI.md + skills + TOML commands + agents + rules + native hooks
            # merged into ~/.gemini/settings.json (v3.15.8 Phase 6). Gemini CLI has
            # no commandWindows slot, so running from PowerShell registers the .ps1
            # siblings and the PowerShell-flavored guardrails; both siblings ship.
            Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "global" -IntegrationKey "gemini-cli" -DisplayName "Gemini CLI" -Provider "GOOGLE"
        }
        else {
            Add-UndetectedPlatform -Name "Gemini CLI" -Reason "enterprise-only; re-run with -Enterprise"
        }
    }

    # --- Microsoft -- GitHub Copilot -------------------------------------
    # VS Code user-profile prompt files (slash commands) + custom agents at
    # ~/.copilot/agents (v3.15.8 Phase 8, verbatim catalog Markdown). Hooks are
    # NOT written: Copilot's default hook locations include ~/.claude/settings.json,
    # which the Claude block above already populates, so they are inherited.
    if ($platforms -contains "COPILOT") {
        Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "global" -IntegrationKey "copilot" -DisplayName "GitHub Copilot" -Provider "MICROSOFT"
    }

    # --- Anysphere -- Cursor ---------------------------------------------
    if ($platforms -contains "CURSOR") {
        Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "global" -IntegrationKey "cursor" -DisplayName "Cursor" -Provider "ANYSPHERE"
    }

    # --- OpenCode --------------------------------------------------------
    if ($platforms -contains "OPENCODE") {
        Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "global" -IntegrationKey "opencode" -DisplayName "OpenCode" -Provider "OPENCODE"
    }

    # --- Aider -----------------------------------------------------------
    if ($platforms -contains "AIDER") {
        Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "global" -IntegrationKey "aider" -DisplayName "Aider" -Provider "AIDER"
    }

    # --- Windsurf --------------------------------------------------------
    if ($platforms -contains "WINDSURF") {
        Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "global" -IntegrationKey "windsurf" -DisplayName "Windsurf" -Provider "WINDSURF"
    }

    # --- Kimi ------------------------------------------------------------
    # AGENTS.md + skills + custom agents (verbatim catalog Markdown) + native
    # hooks as a marker-managed [[hooks]] block in ~/.kimi-code/config.toml
    # (v3.15.8 Phase 7). A PowerShell install registers the .ps1 siblings.
    if ($platforms -contains "KIMI") {
        Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "global" -IntegrationKey "kimi" -DisplayName "Kimi Code CLI" -Provider "KIMI"
    }

    # --- Qwen ------------------------------------------------------------
    # QWEN.md + skills + Markdown commands + agents + native hooks merged into
    # ~/.qwen/settings.json (v3.15.8 Phase 6). A PowerShell install registers the
    # .ps1 siblings and sets Qwen's own shell field to "powershell" to match.
    if ($platforms -contains "QWEN") {
        Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "global" -IntegrationKey "qwen" -DisplayName "Qwen Code" -Provider "QWEN"
    }

    # --- OpenClaw --------------------------------------------------------
    if ($platforms -contains "OPENCLAW") {
        Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "global" -IntegrationKey "openclaw" -DisplayName "OpenClaw" -Provider "OPENCLAW"
    }

    # --- Nexus -- Nexus-AI (Local Desktop Studio) ------------------------
    if ($platforms -contains "NEXUS_AI") {
        Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "global" -IntegrationKey "nexus-ai" -DisplayName "Nexus-AI" -Provider "NEXUS"
    }

    # Platforms whose tool was not detected on this machine (or a scope with no
    # surface, e.g. Aider at global) were collected above; print them once here.
    Write-UndetectedGroup

    # --- Auto-Approve Permissions sub-section ---
    # Permissions only apply to the legacy 4 (CLAUDE / GEMINI / CODEX /
    # COPILOT); the registry-driven platforms do not ship their own
    # auto-approve configs yet. Mirrored to provider headers for visual
    # consistency with the install-skills section above.
    Write-CenteredBanner -Text "AUTO-APPROVE PERMISSIONS"

    if ($platforms -contains "CLAUDE") {
        Write-Header -Provider "ANTHROPIC"
        Install-Permissions -RepoRoot $RepoRoot -Platform "CLAUDE" -Scope "Global"
        # v3.15.6 / AC5: opt-in only. Without -StrictPermissions this is a no-op
        # and the install stays exactly as it was (allow-only, no prompts).
        # Invoked here rather than inside Install-Permissions because that
        # function returns early in its allow-merge path; see the note on
        # Merge-StrictPermissions.
        if ($StrictPermissions) {
            Merge-StrictPermissions `
                -SettingsFile (Join-Path (Join-Path $env:USERPROFILE ".claude") "settings.json") `
                -OverlayFile (Join-Path (Join-Path $RepoRoot "configs\permissions") "claude-permissions-strict.json") `
                -Scope "Global"
        }
    }
    if ($platforms -contains "CODEX") {
        Write-Header -Provider "OPENAI"
        Install-Permissions -RepoRoot $RepoRoot -Platform "CODEX" -Scope "Global"
    }
    if ($platforms -contains "GEMINI") {
        Write-Header -Provider "GOOGLE"
        Install-Permissions -RepoRoot $RepoRoot -Platform "GEMINI" -Scope "Global"
    }
    if ($platforms -contains "COPILOT") {
        Write-Header -Provider "MICROSOFT"
        Install-Permissions -RepoRoot $RepoRoot -Platform "COPILOT" -Scope "Global"
    }

    # --- Usage Monitor Extensions section (VS Code + Cursor hosts) ---
    Write-CenteredBanner -Text "USAGE MONITOR EXTENSIONS"
    Install-VSCodeExtensions -RepoRoot $RepoRoot

    # --- Cross-Platform Tools: capabilities that apply to every platform, grouped
    # under one section. Skill discovery + the git hooks run here; Install-Templates
    # (next in the main flow) adds its own "· Report templates" subsection under
    # this same header.
    Write-CenteredBanner -Text "CROSS-PLATFORM TOOLS"

    Write-SubSectionBanner -Text "Skill discovery"
    Install-SkillDiscovery -RepoRoot $RepoRoot

    Write-SubSectionBanner -Text "Git commit-msg and pre-push hooks"
    Write-Host ""
    Install-GitCommitMsgHook -RepoRoot $RepoRoot
    Install-GitPrePushHook -RepoRoot $RepoRoot
}

function Get-LanguageSelection {
    param([array]$Detected)
    $map = @{ "1" = "Python"; "2" = "JavaScript"; "3" = "TypeScript"; "4" = "Java"; "5" = "C#"; "6" = "Go"; "7" = "C++" }

    # Non-interactive (-Yes / -Force / piped / CI): auto-accept the detected
    # languages with no prompt; fall back to Python when nothing was detected.
    # Keeps a -Workspace install promptless (v3.7.0 / Phase 2).
    if ($script:AssumeYes) {
        if ($Detected.Count -gt 0) { return $Detected }
        return @("Python")
    }

    if ($Detected.Count -gt 0) {
        Write-Host "Detected languages: $($Detected -join ', ')" -ForegroundColor Yellow
        $resp = Read-Host "└─> Use these? [Y]es / [N]o"
        if ($resp -match "^[Yy]") { return $Detected }
    }

    Write-Host "Select languages (comma separated):" -ForegroundColor White
    Write-Host "1. Python  2. JS  3. TS  4. Java  5. C#  6. Go  7. C++"
    $inputStr = Read-Host "> "
    $selected = @()
    $inputStr.Split(',') | ForEach-Object {
        $key = $_.Trim()
        if ($map.ContainsKey($key)) { $selected += $map[$key] }
    }
    if ($selected.Count -eq 0) { return @("Python") }
    return $selected
}

function Detect-Languages {
    param([string]$Path)
    $counts = @{
        "Python"     = (Get-ChildItem $Path -Include *.py -Recurse -ErrorAction SilentlyContinue | Measure-Object).Count
        "JavaScript" = (Get-ChildItem $Path -Include *.js, *.jsx -Recurse -ErrorAction SilentlyContinue | Measure-Object).Count
        "TypeScript" = (Get-ChildItem $Path -Include *.ts, *.tsx -Recurse -ErrorAction SilentlyContinue | Measure-Object).Count
        "Java"       = (Get-ChildItem $Path -Include *.java -Recurse -ErrorAction SilentlyContinue | Measure-Object).Count
        "C#"         = (Get-ChildItem $Path -Include *.cs -Recurse -ErrorAction SilentlyContinue | Measure-Object).Count
        "Go"         = (Get-ChildItem $Path -Include *.go -Recurse -ErrorAction SilentlyContinue | Measure-Object).Count
        "C++"        = (Get-ChildItem $Path -Include *.cpp, *.h, *.hpp -Recurse -ErrorAction SilentlyContinue | Measure-Object).Count
    }
    return ($counts.GetEnumerator() | Where-Object { $_.Value -gt 0 } | Sort-Object Value -Descending).Name
}

function Detect-ProjectMetadata {
    param(
        [string]$TargetPath,
        [string[]]$Languages
    )

    $script:ProjectName = Split-Path $TargetPath -Leaf
    $script:OSContext = "I am a Windows user. Ensure shell commands are PowerShell-compatible."
    $script:PrimaryLanguage = if ($Languages.Count -gt 0) { $Languages[0] } else { "" }
    $script:PackageManager = ""
    $script:BuildTool = ""
    $script:TestFramework = ""
    $script:LintTool = ""
    $script:BuildCmd = "# specify build command"
    $script:TestCmd = "# specify test command"
    $script:LintCmd = "# specify lint command"
    $script:NonObviousTooling = "- (add project-specific tooling notes here)"

    if (Test-Path (Join-Path $TargetPath "pyproject.toml")) {
        $script:PackageManager = "uv (or pip with venv)"
        $script:BuildTool = "uv"
        $script:TestFramework = "pytest"
        $script:LintTool = "ruff"
        $script:BuildCmd = "uv run python src/main.py"
        $script:TestCmd = "uv run pytest tests/"
        $script:LintCmd = "uv run ruff check . && uv run ruff format ."
        $script:NonObviousTooling = "- Use ``uv`` not ``pip`` for Python package management (10-100x faster)"
    }
    elseif (Test-Path (Join-Path $TargetPath "requirements.txt")) {
        $script:PackageManager = "pip with venv"
        $script:BuildTool = "pip"
        $script:TestFramework = "pytest"
        $script:LintTool = "ruff"
        $script:BuildCmd = "python src/main.py"
        $script:TestCmd = "pytest tests/"
        $script:LintCmd = "ruff check . && ruff format ."
    }

    if (Test-Path (Join-Path $TargetPath "package.json")) {
        $script:PackageManager = "npm"
        if (Test-Path (Join-Path $TargetPath "yarn.lock")) { $script:PackageManager = "yarn" }
        if (Test-Path (Join-Path $TargetPath "pnpm-lock.yaml")) { $script:PackageManager = "pnpm" }
        if (Test-Path (Join-Path $TargetPath "bun.lockb")) {
            $script:PackageManager = "bun"
            $script:NonObviousTooling = "- Use ``bun`` not ``npm`` for package management and script execution"
        }
        $script:BuildTool = $script:PackageManager
        $script:TestFramework = "jest"
        $script:LintTool = "eslint + prettier"
        $script:BuildCmd = "$($script:PackageManager) run build"
        $script:TestCmd = "$($script:PackageManager) test"
        $script:LintCmd = "$($script:PackageManager) run lint"
    }

    if (Test-Path (Join-Path $TargetPath "go.mod")) {
        $script:PackageManager = "go mod"
        $script:BuildTool = "go"
        $script:TestFramework = "go test"
        $script:LintTool = "golangci-lint"
        $script:BuildCmd = "go build ./..."
        $script:TestCmd = "go test ./..."
        $script:LintCmd = "golangci-lint run"
    }

    if (Test-Path (Join-Path $TargetPath "pom.xml")) {
        $script:PackageManager = "Maven"
        $script:BuildTool = "mvn"
        $script:TestFramework = "JUnit 5"
        $script:LintTool = "Checkstyle"
        $script:BuildCmd = "mvn compile"
        $script:TestCmd = "mvn test"
        $script:LintCmd = "mvn checkstyle:check"
    }
    elseif ((Test-Path (Join-Path $TargetPath "build.gradle")) -or (Test-Path (Join-Path $TargetPath "build.gradle.kts"))) {
        $script:PackageManager = "Gradle"
        $script:BuildTool = "gradle"
        $script:TestFramework = "JUnit 5"
        $script:LintTool = "Checkstyle"
        $script:BuildCmd = "./gradlew build"
        $script:TestCmd = "./gradlew test"
        $script:LintCmd = "./gradlew checkstyleMain"
    }

    if ((Get-ChildItem $TargetPath -Filter *.csproj -ErrorAction SilentlyContinue) -or (Get-ChildItem $TargetPath -Filter *.sln -ErrorAction SilentlyContinue)) {
        $script:PackageManager = "NuGet (dotnet)"
        $script:BuildTool = "dotnet"
        $script:TestFramework = "xUnit"
        $script:LintTool = "dotnet format"
        $script:BuildCmd = "dotnet build"
        $script:TestCmd = "dotnet test"
        $script:LintCmd = "dotnet format"
    }

    if (Test-Path (Join-Path $TargetPath "CMakeLists.txt")) {
        $script:PackageManager = "CMake"
        $script:BuildTool = "cmake"
        $script:TestFramework = "GoogleTest"
        $script:LintTool = "clang-format"
        $script:BuildCmd = "cmake --build build"
        $script:TestCmd = "ctest --test-dir build"
        $script:LintCmd = "clang-format -i src/*.cpp include/*.h"
    }

    # Set defaults for unfilled values
    if ([string]::IsNullOrEmpty($script:PackageManager)) { $script:PackageManager = "(detect or specify)" }
    if ([string]::IsNullOrEmpty($script:BuildTool)) { $script:BuildTool = "(detect or specify)" }
    if ([string]::IsNullOrEmpty($script:TestFramework)) { $script:TestFramework = "(detect or specify)" }
    if ([string]::IsNullOrEmpty($script:LintTool)) { $script:LintTool = "(detect or specify)" }
}

# Render-Template was removed in v2.3.0 / Phase 7 (DF-001). Instruction-file
# rendering now flows through scripts/lib/integrations/runner.py via
# Invoke-RegistryPlatform (single renderer shared with installer.sh), which
# substitutes the same placeholder set and marker-merges the body. The detected
# script globals (ProjectName, BuildCmd, OSContext, ...) are threaded to the
# runner by Invoke-RegistryPlatform.

function Install-Workspace {
    param (
        $RepoRoot,
        $TargetPath  # pre-validated by main (v0.9.7+)
    )
    # Main-section banner; no separate "Workspace Installation" super-header - the
    # scope is already stated in the welcome + farewell lines.
    Write-CenteredBanner -Text "SKILLS & COMMANDS"

    if ([string]::IsNullOrWhiteSpace($TargetPath) -or -not (Test-Path $TargetPath)) {
        Write-Host "Invalid target path: $TargetPath" -ForegroundColor Red
        return
    }

    # Single-pass workspace install. To install into multiple workspaces, re-run the installer.
    $targetPath = $TargetPath
    Write-Host ""
    Write-Host "Target: $targetPath" -ForegroundColor DarkYellow

    # Scope/platform/overwrite are resolved once at startup (v3.7.0 / Phase 2):
    # $script:OverwriteMode and $script:SelectedPlatforms are already set, so no
    # interactive Overwrite/platform prompts here.
    Write-Host ""

        $workspacePlatforms = $script:SelectedPlatforms

        $detected = Detect-Languages -Path $targetPath
        $languages = Get-LanguageSelection -Detected $detected
        Write-Host "Selected Languages: $($languages -join ', ')" -ForegroundColor Yellow

        # Auto-detect project metadata for template rendering
        Detect-ProjectMetadata -TargetPath $targetPath -Languages $languages

        # --- Install Logic (provider-grouped) ---
        # Output mirrors Install-Global (v4.13.11, AR-20): a -Provider passed to
        # Invoke-RegistryPlatform prints its header lazily, and a platform that
        # delivered no surface is collected into the grouped NOT DETECTED section
        # printed once by Write-UndetectedGroup below.
        Reset-UndetectedPlatforms

        # --- Anthropic -- Claude Code ------------------------------------
        if ($workspacePlatforms -contains "CLAUDE") {
            Write-Header -Provider "ANTHROPIC"
            $claudeDir = Join-Path $targetPath ".claude"

            # Same treatment as the global Claude block: run every step quietly
            # (`6>$null` silences Write-Host's information stream) and render ONE
            # checklist from the resulting on-disk state.
            Flatten-SkillsInto -Source (Get-CatalogSource -RepoRoot $RepoRoot -Surface "skills")   -Destination (Join-Path $claudeDir "skills")   6>$null
            Safe-Folder-Copy -Source (Get-CatalogSource -RepoRoot $RepoRoot -Surface "commands") -Destination (Join-Path $claudeDir "commands") 6>$null
            Safe-Folder-Copy -Source (Get-CatalogSource -RepoRoot $RepoRoot -Surface "agents")   -Destination (Join-Path $claudeDir "agents")   6>$null
            Safe-Folder-Copy -Source "$RepoRoot\catalog\rules"    -Destination (Join-Path $claudeDir "rules")    6>$null
            # Org rules are seeded by the registry after refresh-mode catalog pruning.
            Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "workspace" -TargetPath $targetPath -IntegrationKey "claude" -DisplayName "CLAUDE.md (instruction file)" -Languages ($languages -join ',') -InstructionOnly 6>$null

            $mcpConfigDestWs = Join-Path $claudeDir "mcp-configs"
            if (-not (Test-Path $mcpConfigDestWs)) { New-Item -ItemType Directory -Force -Path $mcpConfigDestWs | Out-Null }
            Safe-Copy -Source "$RepoRoot\catalog\mcp-configs\mcp-servers.json" -Destination (Join-Path $mcpConfigDestWs "mcp-servers.json") -Confirm:$false 6>$null

            Safe-Folder-Copy -Source "$RepoRoot\catalog\context" -Destination (Join-Path $claudeDir "context") 6>$null
            Safe-Folder-Copy -Source "$RepoRoot\catalog\memory"  -Destination (Join-Path $claudeDir "memory")  6>$null

            Install-GitGuardrails    -RepoRoot $RepoRoot -TargetClaudeDir $claudeDir -Scope "Workspace" 6>$null
            Install-UsageDisplay     -RepoRoot $RepoRoot -TargetClaudeDir $claudeDir -Scope "Workspace" 6>$null
            Install-RequireDescription -RepoRoot $RepoRoot -TargetClaudeDir $claudeDir -Scope "Workspace" 6>$null

            # Unified checklist. The workspace CLAUDE.md lands at the project
            # root, where Claude Code reads it; there is no Core Settings row
            # because a workspace install does not seed core settings.
            Write-Item -Message "Claude Code" -Color "Gray"
            if (Test-Path (Join-Path $targetPath "CLAUDE.md")) { Write-ChecklistRow -Label "Core Files" -State "ok" -Detail (Join-Path $targetPath "CLAUDE.md") }
            # v4.15.2: when the recorded capability decision selects the shared project AGENTS.md
            # (decision file written by the registry runner), no project CLAUDE.md exists by design.
            if (-not (Test-Path (Join-Path $targetPath "CLAUDE.md")) -and (Test-Path (Join-Path $targetPath "AGENTS.md")) -and (Test-Path (Join-Path $targetPath ".nexus-hub\claude-instruction-decision.json"))) {
                Write-ChecklistRow -Label "Core Files" -State "ok" -Detail ((Join-Path $targetPath "AGENTS.md") + " (shared project instructions)")
            }
            if (Test-Path (Join-Path $claudeDir "skills"))    { Write-ChecklistRow -Label "Skills" -State "ok" -Detail (Join-Path $claudeDir "skills") }
            if (Test-Path (Join-Path $claudeDir "commands"))  { Write-ChecklistRow -Label "Commands" -State "ok" -Detail (Join-Path $claudeDir "commands") }
            if (Test-Path (Join-Path $claudeDir "agents"))    { Write-ChecklistRow -Label "Agents" -State "ok" -Detail (Join-Path $claudeDir "agents") }
            if (Test-Path (Join-Path $claudeDir "rules"))     { Write-ChecklistRow -Label "Rules" -State "ok" -Detail (Join-Path $claudeDir "rules") }
            if (Test-Path (Join-Path $claudeDir "settings.json")) {
                Write-ChecklistRow -Label "Hooks" -State "ok" -Detail "git-guardrails, usage, require-description"
            }
        }

        # --- OpenAI -- Codex ---------------------------------------------
        if ($workspacePlatforms -contains "CODEX") {
            $codexDir = Join-Path $targetPath ".codex"
            if (-not (Test-Path $codexDir)) { New-Item -ItemType Directory -Force -Path $codexDir | Out-Null }

            # Full registry mirror (v3.12.0): see the global Codex block. Workspace
            # scope writes .codex/{skills,prompts,agents,hooks}, .codex/hooks.json,
            # .agents/skills (flattened + command skills), and a repo-root AGENTS.md.
            # The [features] hooks switch is user-global, so a workspace install
            # advises rather than editing ~/.codex/config.toml.
            Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "workspace" -TargetPath $targetPath -IntegrationKey "codex" -DisplayName "Codex (AGENTS.md + skills + commands + agents + hooks)" -Languages ($languages -join ',') -Provider "OPENAI"
        }

        # --- Google -- Gemini / Antigravity 1.0 + 2.0 / Gemini CLI ------
        # As in Install-Global, the shared GOOGLE header prints eagerly only for a
        # platform that always renders; Gemini CLI passes -Provider, so it prints
        # the header lazily or joins the NOT DETECTED group.
        $googleWsHas = ($workspacePlatforms -contains "GEMINI") -or ($workspacePlatforms -contains "ANTIGRAVITY2") -or ($workspacePlatforms -contains "GEMINI_CLI")
        if ($googleWsHas) {
            if (($workspacePlatforms -contains "GEMINI") -or ($workspacePlatforms -contains "ANTIGRAVITY2")) {
                Write-Header -Provider "GOOGLE"
            }

            if ($workspacePlatforms -contains "GEMINI") {
                $geminiDir = Join-Path $targetPath ".gemini"
                if (-not (Test-Path $geminiDir)) { New-Item -ItemType Directory -Force -Path $geminiDir | Out-Null }

                # Full registry mirror (v3.11.0): GEMINI.md + .gemini/{skills,workflows,agents,rules}.
                Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "workspace" -TargetPath $targetPath -IntegrationKey "gemini" -DisplayName "Gemini IDE (GEMINI.md + catalog mirror)" -Languages ($languages -join ',')

                # Antigravity 2.0 + CLI: the antigravity2 integration (below) owns the
                # .agents/ mirror -- it flattens skills to .agents/skills/<name>/SKILL.md,
                # mirrors commands to .agents/workflows/, and installs .agents/hooks/ +
                # .agents/hooks.json. The previous verbatim copies buried SKILL.md under a
                # category folder the IDE could not read.
            }

            if ($workspacePlatforms -contains "ANTIGRAVITY2") {
                Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "workspace" -TargetPath $targetPath -IntegrationKey "antigravity2" -DisplayName "Antigravity 2.0 + CLI"
            }
            if ($workspacePlatforms -contains "GEMINI_CLI") {
                if ($Enterprise) {
                    # Project .gemini/ surfaces plus hooks in .gemini/settings.json;
                    # commands resolve via $env:GEMINI_PROJECT_DIR on Windows.
                    Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "workspace" -TargetPath $targetPath -IntegrationKey "gemini-cli" -DisplayName "Gemini CLI (enterprise)" -Provider "GOOGLE"
                }
                else {
                    Add-UndetectedPlatform -Name "Gemini CLI" -Reason "enterprise-only; re-run with -Enterprise"
                }
            }
        }

        # --- Microsoft -- GitHub Copilot --------------------------------
        if ($workspacePlatforms -contains "COPILOT") {
            # Render .github/copilot-instructions.md via the registry so it carries the
            # {{SKILL_INDEX}} block (from base-codex.md) and is marker-merged, preserving
            # user content above and below the managed block. Fixes C6: the prior
            # hand-built body dropped the skill index and full-overwrote the file
            # (v3.11.0 Phase 7 read-contract audit).
            Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "workspace" -TargetPath $targetPath -IntegrationKey "copilot" -DisplayName "GitHub Copilot (.github/copilot-instructions.md)" -Languages ($languages -join ',') -Provider "MICROSOFT"
        }

        # --- Anysphere -- Cursor ----------------------------------------
        if ($workspacePlatforms -contains "CURSOR") {
            Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "workspace" -TargetPath $targetPath -IntegrationKey "cursor" -DisplayName "Cursor" -Provider "ANYSPHERE"
        }

        # --- OpenCode ---------------------------------------------------
        if ($workspacePlatforms -contains "OPENCODE") {
            Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "workspace" -TargetPath $targetPath -IntegrationKey "opencode" -DisplayName "OpenCode" -Provider "OPENCODE"
        }

        # --- Aider ------------------------------------------------------
        if ($workspacePlatforms -contains "AIDER") {
            Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "workspace" -TargetPath $targetPath -IntegrationKey "aider" -DisplayName "Aider (CONVENTIONS.md)" -Languages ($languages -join ',') -Provider "AIDER"
        }

        # --- Windsurf ---------------------------------------------------
        if ($workspacePlatforms -contains "WINDSURF") {
            Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "workspace" -TargetPath $targetPath -IntegrationKey "windsurf" -DisplayName "Windsurf (.windsurfrules)" -Languages ($languages -join ',') -Provider "WINDSURF"
        }

        # --- Kimi -------------------------------------------------------
        # Project .kimi-code/ AGENTS.md + skills + custom agents. NO hooks at
        # workspace scope: Kimi's project config is local.toml and documents only
        # a [workspace] table, so there is no project hook path to write.
        if ($workspacePlatforms -contains "KIMI") {
            Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "workspace" -TargetPath $targetPath -IntegrationKey "kimi" -DisplayName "Kimi Code CLI (.kimi-code/)" -Languages ($languages -join ',') -Provider "KIMI"
        }

        # --- Qwen -------------------------------------------------------
        # Project QWEN.md + .qwen/ surfaces plus hooks in .qwen/settings.json,
        # resolved via $env:QWEN_PROJECT_DIR on Windows (v3.15.8 Phase 6).
        if ($workspacePlatforms -contains "QWEN") {
            Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "workspace" -TargetPath $targetPath -IntegrationKey "qwen" -DisplayName "Qwen Code (QWEN.md)" -Languages ($languages -join ',') -Provider "QWEN"
        }

        # --- OpenClaw ---------------------------------------------------
        if ($workspacePlatforms -contains "OPENCLAW") {
            Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "workspace" -TargetPath $targetPath -IntegrationKey "openclaw" -DisplayName "OpenClaw (.openclaw/ SOUL+AGENTS+IDENTITY)" -Languages ($languages -join ',') -Provider "OPENCLAW"
        }

        # --- Nexus -- Nexus-AI ------------------------------------------
        if ($workspacePlatforms -contains "NEXUS_AI") {
            Invoke-RegistryPlatform -RepoRoot $RepoRoot -Scope "workspace" -TargetPath $targetPath -IntegrationKey "nexus-ai" -DisplayName "Nexus-AI (Local Desktop Studio)" -Provider "NEXUS"
        }

        # Platforms that delivered no surface at this scope (or Gemini CLI without
        # -Enterprise) were collected above; print them once, as Install-Global does.
        Write-UndetectedGroup

        # --- Auto-Approve Permissions sub-section ---
        # v3.17.0 Phase 1.2: previously absent entirely, so a -Workspace install
        # received no permission baseline on any operating system while the $Scope
        # parameter of Install-Permissions sat decorative. Only CLAUDE has a
        # confirmed project-scoped target (.claude\settings.local.json); the other
        # three skip with a note stating why. Gated on the same -Platforms subset
        # as the global block.
        Write-CenteredBanner -Text "AUTO-APPROVE PERMISSIONS"

        if ($workspacePlatforms -contains "CLAUDE") {
            Write-Header -Provider "ANTHROPIC"
            Install-Permissions -RepoRoot $RepoRoot -Platform "CLAUDE" -Scope "Workspace" -TargetPath $targetPath
        }
        if ($workspacePlatforms -contains "CODEX") {
            Write-Header -Provider "OPENAI"
            Install-Permissions -RepoRoot $RepoRoot -Platform "CODEX" -Scope "Workspace" -TargetPath $targetPath
        }
        if ($workspacePlatforms -contains "GEMINI") {
            Write-Header -Provider "GOOGLE"
            Install-Permissions -RepoRoot $RepoRoot -Platform "GEMINI" -Scope "Workspace" -TargetPath $targetPath
        }
        if ($workspacePlatforms -contains "COPILOT") {
            Write-Header -Provider "MICROSOFT"
            Install-Permissions -RepoRoot $RepoRoot -Platform "COPILOT" -Scope "Workspace" -TargetPath $targetPath
        }

        Write-Host ""
}

function Resolve-PythonExecutable {
    if (Get-Command python -ErrorAction SilentlyContinue)  { return "python" }
    if (Get-Command py -ErrorAction SilentlyContinue)      { return "py" }
    if (Get-Command python3 -ErrorAction SilentlyContinue) { return "python3" }
    return $null
}

# ---------------------------------------------------------------------------
# Install selection (v3.16.1 Phase 6.2) -- lockstep with the Bash implementation
# in scripts/installer.sh.
#
# Contract: docs/archives/v3/v3.16/development/install-selection-contract.md
#
# Resolution delegates to scripts/lib/installer/selection.py rather than being
# reimplemented in PowerShell, matching the Bash decision and for the same
# reason: one tested implementation of a hashed contract beats several. What the
# plan's "no Python dependency" wording protects is preserved exactly -- these
# functions are only reached when a selector was supplied, so a no-selector full
# install still needs neither Python nor jq.
#
# Filtering is applied by STAGING: a filtered copy of catalog\skills,
# catalog\commands, and catalog\agents is built once and every downstream copy
# reads it via Get-CatalogSource. Only those three surfaces are ever filtered;
# hooks, rules, context, memory, style-guides, and mcp-configs are policy
# infrastructure and always install in full.
# ---------------------------------------------------------------------------

$script:SelectionActive     = $false
$script:SelectionStage      = $null
$script:SelectionHash       = ""
$script:SelectionSkillCount = 0
$script:SelectionCmdCount   = 0
$script:SelectionAgentCount = 0

function Test-SelectionRequested {
    return ($InstallProfile -or $Modules -or $Bundles)
}

function Get-CatalogSource {
    param([string]$RepoRoot, [string]$Surface)
    if ($script:SelectionActive) {
        $staged = Join-Path $script:SelectionStage $Surface
        if (Test-Path $staged) { return $staged }
    }
    return (Join-Path $RepoRoot "catalog\$Surface")
}

function Resolve-Selection {
    param([string]$RepoRoot)

    if (-not (Test-SelectionRequested)) { return }

    $py = Resolve-PythonExecutable
    if (-not $py) {
        Write-Host ""
        Write-Host "ERROR: -Profile / -Modules / -Bundles need Python to resolve." -ForegroundColor Red
        Write-Host "       Install Python 3, or re-run without a selector for a full install" -ForegroundColor Red
        Write-Host "       (a full install requires neither Python nor jq)." -ForegroundColor Red
        exit 2
    }

    $resolver = Join-Path $RepoRoot "scripts\lib\installer\selection.py"
    if (-not (Test-Path $resolver)) {
        Write-Host "ERROR: selection resolver not found at $resolver" -ForegroundColor Red
        exit 3
    }

    $resolverArgs = @($resolver, "--repo-root", $RepoRoot, "--emit", "lines")
    if ($InstallProfile) { $resolverArgs += @("--profile", $InstallProfile) }
    if ($Modules) { $resolverArgs += @("--modules", $Modules) }
    if ($Bundles) { $resolverArgs += @("--bundles", $Bundles) }

    # Deliberately NO `2>&1` here. In Windows PowerShell 5.1 redirecting a native
    # command's stderr wraps each line in an ErrorRecord (NativeCommandError) and
    # sets $? to $false even on a clean exit, which turns a good run into a
    # visible error. The resolver's own stderr already reaches the console, so
    # the user still sees which selector was wrong; we only need the exit code.
    $output = & $py @resolverArgs
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    $script:SelectionStage = Join-Path ([System.IO.Path]::GetTempPath()) ("nexus-selection-" + [System.Guid]::NewGuid().ToString("N"))
    foreach ($surface in @("skills", "commands", "agents")) {
        New-Item -ItemType Directory -Force -Path (Join-Path $script:SelectionStage $surface) | Out-Null
    }

    foreach ($line in $output) {
        $text = [string]$line
        if (-not $text) { continue }
        $parts = $text -split "`t", 2
        if ($parts.Count -lt 2) { continue }
        $kind  = $parts[0].Trim()
        $value = $parts[1].Trim()
        switch ($kind) {
            "HASH" { $script:SelectionHash = $value }
            "SKILL" {
                # Skills live under catalog\skills\<category>\<name>; the stage
                # keeps the category level so a nested-layout copy still works.
                $src = Get-ChildItem -Path (Join-Path $RepoRoot "catalog\skills") -Directory -Recurse -Depth 1 -ErrorAction SilentlyContinue |
                       Where-Object { $_.Name -eq $value -and $_.Parent.Parent.Name -eq "skills" } |
                       Select-Object -First 1
                if ($src) {
                    $destCategory = Join-Path (Join-Path $script:SelectionStage "skills") $src.Parent.Name
                    New-Item -ItemType Directory -Force -Path $destCategory | Out-Null
                    Copy-Item -Path $src.FullName -Destination $destCategory -Recurse -Force
                    $script:SelectionSkillCount++
                }
            }
            "COMMAND" {
                $src = Join-Path $RepoRoot "catalog\commands\$value.md"
                if (Test-Path $src) {
                    Copy-Item -Path $src -Destination (Join-Path $script:SelectionStage "commands") -Force
                    $script:SelectionCmdCount++
                }
            }
            "AGENT" {
                $src = Join-Path $RepoRoot "catalog\agents\$value.md"
                if (Test-Path $src) {
                    Copy-Item -Path $src -Destination (Join-Path $script:SelectionStage "agents") -Force
                    $script:SelectionAgentCount++
                }
            }
            "WARN" {
                Write-Host "WARNING: selection resolved to the entire catalog; '-Profile full' says this directly." -ForegroundColor Yellow
            }
        }
    }

    $script:SelectionActive = $true
}

function Remove-SelectionStage {
    if ($script:SelectionStage -and (Test-Path $script:SelectionStage)) {
        Remove-Item -Path $script:SelectionStage -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Invoke-RegistryPlatform {
    param(
        [string]$RepoRoot,
        [string]$Scope,            # "global" or "workspace"
        [string]$TargetPath,       # used for workspace scope only
        [string]$IntegrationKey,   # registry key, e.g. "antigravity2"
        [string]$DisplayName,      # product label printed above the checklist
        [string]$Languages = "",   # csv; appends coding-snippet fragments
        [switch]$InstructionOnly,  # render only the instruction file (skip catalog mirror)
        [string]$Provider = ""     # vendor header; printed lazily only when the platform delivers
    )
    $runner = Join-Path $RepoRoot "scripts\lib\integrations\runner.py"
    if (-not (Test-Path $runner)) { return }
    $py = Resolve-PythonExecutable
    if (-not $py) {
        Write-Item -Message "Python not found -- skipping $DisplayName." -Color "DarkYellow"
        return
    }

    $summaryFile = Join-Path ([System.IO.Path]::GetTempPath()) ("nexus-summary-" + [System.Guid]::NewGuid().ToString('N') + ".json")
    $argsList = @($runner, "install", "--scope", $Scope, "--integrations", $IntegrationKey, "--quiet", "--summary-json", $summaryFile)
    if ($Scope -eq "workspace") {
        $argsList += @("--target", $TargetPath)
    }
    # v4.14.7 (decision D5): forward an explicit -Platforms choice so the runner
    # installs the platform even when detection finds no evidence.
    if ($Scope -eq "global" -and $script:PlatformsExplicit) { $argsList += @("--forced", $IntegrationKey) }
    if ($script:OverwriteMode -eq "ALL") { $argsList += "--overwrite" }
    if ($InstructionOnly) { $argsList += "--instruction-only" }
    # v3.16.1 Phase 6.2: forward the selectors so the registry resolves the same
    # plan this script did. Appended as discrete array elements, never
    # interpolated into a command string, so a selector value cannot inject an
    # argument.
    if ($InstallProfile) { $argsList += @("--profile", $InstallProfile) }
    if ($Modules) { $argsList += @("--modules", $Modules) }
    if ($Bundles) { $argsList += @("--bundles", $Bundles) }
    if ($Languages) { $argsList += @("--languages", $Languages) }
    # Thread the instruction-template placeholders from the detected script
    # globals so the registry renders the same instruction body the legacy
    # Render-Template produced (DF-001).
    # One `--flag=value` token: Windows PowerShell 5.1 drops an empty-string argument to a
    # native program, so a separate empty value left `--project-name` bare, argparse exited
    # 2, and every registry platform was skipped whenever Claude Code (which sets the name)
    # was not part of the install.
    $argsList += "--project-name=$($script:ProjectName)"
    $argsList += @("--var", "PRIMARY_LANGUAGE=$($script:PrimaryLanguage)")
    $argsList += @("--var", "PACKAGE_MANAGER=$($script:PackageManager)")
    $argsList += @("--var", "BUILD_TOOL=$($script:BuildTool)")
    $argsList += @("--var", "TEST_FRAMEWORK=$($script:TestFramework)")
    $argsList += @("--var", "LINT_TOOL=$($script:LintTool)")
    $argsList += @("--var", "BUILD_CMD=$($script:BuildCmd)")
    $argsList += @("--var", "TEST_CMD=$($script:TestCmd)")
    $argsList += @("--var", "LINT_CMD=$($script:LintCmd)")
    $argsList += @("--var", "NON_OBVIOUS_TOOLING=$($script:NonObviousTooling)")
    $argsList += @("--var", "OS_CONTEXT=$($script:OSContext)")
    foreach ($legacyToken in @($script:LegacyConsents)) {
        $argsList += "--remove-legacy-instructions=$legacyToken"
    }

    & $py @argsList
    $exitCode = $LASTEXITCODE
    if ($script:LegacyReportDir -and (Test-Path $summaryFile)) {
        $legacyIndex = @(Get-ChildItem -Path $script:LegacyReportDir -Filter "*.json" -ErrorAction SilentlyContinue).Count
        Copy-Item -Path $summaryFile -Destination (Join-Path $script:LegacyReportDir ("{0:D4}.json" -f $legacyIndex)) -ErrorAction SilentlyContinue
    }

    # Parse the structured per-surface summary the runner just wrote.
    $platformSummary = $null
    try {
        if (Test-Path $summaryFile) {
            $summary = Get-Content $summaryFile -Raw | ConvertFrom-Json
            $platformSummary = $summary.platforms | Where-Object { $_.platform -eq $IntegrationKey } | Select-Object -First 1
        }
    }
    catch { $platformSummary = $null }
    Remove-Item $summaryFile -Force -ErrorAction SilentlyContinue

    if ($exitCode -ne 0) {
        if ($Provider) { Write-Header -Provider $Provider }
        Write-Item -Message "$DisplayName" -Color "Gray"
        Write-Item -Message "install reported a non-zero exit; continuing." -Color "Yellow"
        return
    }

    # Did the platform actually deliver any surface here?
    $surfaceCount = 0
    if ($platformSummary -and $platformSummary.surfaces) {
        $surfaceCount = @($platformSummary.surfaces.PSObject.Properties).Count
    }
    if ($surfaceCount -eq 0) {
        # Not delivered here (undetected tool, or no surface at this scope).
        $undetected = Resolve-UndetectedReason -PlatformSummary $platformSummary
        $reason = $undetected.Reason
        if ($Provider) {
            # Global install: collect into the single grouped section rather than
            # printing a colored header with nothing under it.
            Add-UndetectedPlatform -Name $DisplayName -Reason $reason -Remedy $undetected.Remedy
        }
        else {
            # Workspace / caller-managed header: keep an inline note so nothing vanishes.
            Write-Item -Message "$DisplayName" -Color "Gray"
            Write-Item -Message "($reason)" -Color "DarkGray" -Indent 4
        }
        return
    }

    # Delivered: lazy vendor header, product label, then the fixed-order checklist.
    if ($Provider) { Write-Header -Provider $Provider }
    Write-Item -Message "$DisplayName" -Color "Gray"
    Write-PlatformChecklist -PlatformSummary $platformSummary
}

function Install-VSCodeExtensions {
    param ($RepoRoot)
    Write-Item -Message "Usage Monitor extensions show Claude Code, Codex (ChatGPT), GitHub Copilot," -Color "White"
    Write-Item -Message "Cursor, and Antigravity usage in the status bar. Claude, Codex, and Copilot install into VS Code" -Color "White"
    Write-Item -Message "only; Cursor Usage Monitor into Cursor only." -Color "White"
    Write-Item -Message "Gemini Usage Monitor installs into the Antigravity IDE, and into VS Code when it has the Google Antigravity extension." -Color "White"
    Write-Item -Message "Nexus-Hub Settings (one place for Claude Code, Codex, and Copilot defaults) installs into every detected editor: VS Code, Cursor, and Antigravity." -Color "White"
    Write-Host ""

    # Check for Node.js (shared by every extension)
    $nodeCmd = Get-Command "node" -ErrorAction SilentlyContinue
    if (-not $nodeCmd) {
        Write-Item -Message "Node.js is not installed (required to build the extensions)." -Color "DarkYellow"
        # A non-interactive run (the piped one-command bootstrap, -Yes, or CI) installs
        # without asking so every dependency is present in one pass; interactive prompts.
        if ($script:AssumeYes) { $installResp = "y" } else { $installResp = Read-Prompt "Install Node.js LTS via winget? [Y]es / [N]o" }
        if ($installResp -match "^[Yy]") {
            # Check for winget
            $wingetCmd = Get-Command "winget" -ErrorAction SilentlyContinue
            if (-not $wingetCmd) {
                Write-Item -Message "winget is not available. Please install Node.js manually from https://nodejs.org" -Color "Red"
                Write-Item -Message "After installing Node.js, re-run this installer to build the extensions." -Color "Yellow"
                return
            }

            Write-Item -Message "Installing Node.js LTS via winget..." -Color "White"
            try {
                & winget install OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements
                # Refresh PATH for current session
                $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")

                $nodeCmd = Get-Command "node" -ErrorAction SilentlyContinue
                if (-not $nodeCmd) {
                    Write-Item -Message "Node.js was installed but is not yet available in this session." -Color "Yellow"
                    Write-Item -Message "Please close this terminal, open a new one, and re-run the installer." -Color "Yellow"
                    return
                }
                Write-Item -Message "✓ Node.js installed successfully." -Color "DarkGreen"
            }
            catch {
                Write-Item -Message "Failed to install Node.js: $($_.Exception.Message)" -Color "Red"
                Write-Item -Message "Please install Node.js manually from https://nodejs.org" -Color "Yellow"
                return
            }
        }
        else {
            Write-Item -Message "Skipped. Install Node.js from https://nodejs.org and re-run to build the extensions." -Color "Gray"
            return
        }
    }
    else {
        $nodeVersion = & node --version
        Write-Item -Message "Found Node.js $nodeVersion" -Color "DarkGreen"
    }

    # Check for npm (shared)
    $npmCmd = Get-Command "npm" -ErrorAction SilentlyContinue
    if (-not $npmCmd) {
        Write-Item -Message "npm not found. Please ensure Node.js is properly installed." -Color "Red"
        return
    }

    # Suspend strict error mode for native CLI tools (npm/npx write warnings to stderr
    # which PowerShell converts to terminating errors under $ErrorActionPreference = "Stop").
    # Shared across every extension build; restored once at the end.
    $savedErrorPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"

    # Dual-host resolution (v3.15.9 Phase 6): VS Code CLI and Cursor CLI are
    # discovered independently. Cursor must NEVER be a fallback for the VS Code
    # monitors, and VS Code must NEVER receive the Cursor monitor.
    $vscodeCli = $null
    $vscodeLabel = "VS Code"
    if (Get-Command "code" -ErrorAction SilentlyContinue) {
        $vscodeCli = "code"
    }
    else {
        # Empty env vars collapse to non-existent paths that Test-Path rejects safely.
        $vscodeCandidates = @(
            "$env:LOCALAPPDATA\Programs\Microsoft VS Code\bin\code.cmd",
            "$env:ProgramFiles\Microsoft VS Code\bin\code.cmd",
            "${env:ProgramFiles(x86)}\Microsoft VS Code\bin\code.cmd",
            "$env:LOCALAPPDATA\Programs\Microsoft VS Code Insiders\bin\code-insiders.cmd"
        )
        foreach ($candidate in $vscodeCandidates) {
            if ($candidate -and (Test-Path $candidate)) {
                $vscodeCli = $candidate
                break
            }
        }
    }

    $cursorCli = $null
    $cursorLabel = "Cursor"
    if (Get-Command "cursor" -ErrorAction SilentlyContinue) {
        $cursorCli = "cursor"
    }
    else {
        $cursorCandidates = @(
            "$env:LOCALAPPDATA\Programs\cursor\resources\app\bin\cursor.cmd",
            "$env:LOCALAPPDATA\Programs\Cursor\resources\app\bin\cursor.cmd"
        )
        foreach ($candidate in $cursorCandidates) {
            if ($candidate -and (Test-Path $candidate)) {
                $cursorCli = $candidate
                break
            }
        }
    }

    # Antigravity IDE launcher (the VS Code-style CLI that accepts
    # --install-extension). Never `agy`: that is the Antigravity agent CLI and
    # cannot install a VSIX. Recent builds name the launcher antigravity-ide and
    # older ones antigravity; both installs share ~/.antigravity-ide, so either
    # puts the monitor where the running IDE reads it. Two installs can coexist
    # and a stale launcher can sit first on PATH, so every candidate that exists
    # is listed in order (PATH hits, then known paths) and the first one that
    # answers `--version` is chosen later, under the GOOGLE header.
    $antigravityCli = $null
    $antigravityLabel = "Antigravity"
    $antigravityCandidates = @()
    $antigravitySeen = @()
    foreach ($pathName in @("antigravity-ide", "antigravity")) {
        # Keep the resolved absolute path, never the bare name: cmd.exe resolves a
        # bare name against the current directory before PATH.
        $pathHit = Get-Command $pathName -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($pathHit -and $pathHit.Source) {
            $antigravityCandidates += $pathHit.Source
            $antigravitySeen += $pathHit.Source.ToLowerInvariant()
        }
    }
    $antigravityKnownPaths = @(
        "$env:LOCALAPPDATA\Programs\Antigravity IDE\bin\antigravity-ide.cmd",
        "$env:LOCALAPPDATA\Programs\Antigravity\bin\antigravity-ide.cmd",
        "$env:LOCALAPPDATA\Programs\Antigravity\bin\antigravity.cmd"
    )
    foreach ($candidate in $antigravityKnownPaths) {
        # A PATH hit that resolves to a known path is already listed; probing it
        # twice would only double the wait when a launcher hangs.
        if ($candidate -and (Test-Path $candidate) -and ($antigravitySeen -notcontains $candidate.ToLowerInvariant())) {
            $antigravityCandidates += $candidate
        }
    }

    # Build each extension under its own vendor header. The Claude, Codex, and
    # Copilot monitors install only via $vscodeCli (Copilot is not installed in
    # Cursor; Remove-LegacyVSCodeExtensions removes copies older installers left there);
    # the Cursor monitor installs only via $cursorCli; the Gemini monitor installs
    # only via $antigravityCli. The vendor order (Anthropic, OpenAI, Microsoft,
    # Anysphere, Google) is asserted by the installer smoke test and must match
    # scripts/installer.sh.
    Write-Header -Provider "ANTHROPIC"
    Build-And-Install-One-Extension -ExtensionDir (Join-Path $RepoRoot "extensions\claude-usage-monitor") -ExtensionId "nexus-hub.claude-usage-monitor" -DisplayName "Claude Usage Monitor" -StatusHint "Claude: --%" -CodeCli $vscodeCli -CodeLabel $vscodeLabel

    Write-Header -Provider "OPENAI"
    Build-And-Install-One-Extension -ExtensionDir (Join-Path $RepoRoot "extensions\codex-usage-monitor") -ExtensionId "nexus-hub.codex-usage-monitor" -DisplayName "Codex Usage Monitor" -StatusHint "Codex: --%" -CodeCli $vscodeCli -CodeLabel $vscodeLabel

    Write-Header -Provider "MICROSOFT"
    Build-And-Install-One-Extension -ExtensionDir (Join-Path $RepoRoot "extensions\copilot-usage-monitor") -ExtensionId "nexus-hub.copilot-usage-monitor" -DisplayName "Copilot Usage Monitor" -StatusHint "Copilot: --%" -CodeCli $vscodeCli -CodeLabel $vscodeLabel

    Write-Header -Provider "ANYSPHERE"
    Build-And-Install-One-Extension -ExtensionDir (Join-Path $RepoRoot "extensions\cursor-usage-monitor") -ExtensionId "nexus-hub.cursor-usage-monitor" -DisplayName "Cursor Usage Monitor" -StatusHint "Cursor: --%" -CodeCli $cursorCli -CodeLabel $cursorLabel

    Write-Header -Provider "GOOGLE"
    $antigravityCli = Select-AntigravityLauncher -Candidates $antigravityCandidates -DisplayName $antigravityLabel
    # The Gemini monitor also installs into VS Code when that profile has the Google
    # Antigravity extension; the monitor reads usage through that extension. Without the
    # Antigravity IDE, VS Code becomes the only host. Cursor never receives it.
    $geminiPrimaryCli = $antigravityCli
    $geminiPrimaryLabel = $antigravityLabel
    $geminiAlsoCli = $null
    if ($vscodeCli) {
        $geminiListing = Get-EditorExtensionState -Cli $vscodeCli -ExtensionId "google.google-antigravity"
        if ($geminiListing -eq "present") {
            if ($antigravityCli) { $geminiAlsoCli = $vscodeCli }
            else { $geminiPrimaryCli = $vscodeCli; $geminiPrimaryLabel = $vscodeLabel }
        }
        elseif ($geminiListing -eq "unknown") {
            Write-Item -Message "Skipping the Gemini Usage Monitor install in ${vscodeLabel}: its extensions could not be listed." -Color "Yellow"
        }
    }
    Build-And-Install-One-Extension -ExtensionDir (Join-Path $RepoRoot "extensions\gemini-usage-monitor") -ExtensionId "nexus-hub.gemini-usage-monitor" -DisplayName "Gemini Usage Monitor" -StatusHint "Gemini Usage: --" -CodeCli $geminiPrimaryCli -CodeLabel $geminiPrimaryLabel -AlsoCodeCli $geminiAlsoCli -AlsoCodeLabel $vscodeLabel

    # Nexus-Hub Settings shares preferences across editors. Build once and install
    # the same package into every detected host, independently of vendor monitors.
    Write-Header -Provider "NEXUS-HUB"
    Build-And-Install-One-Extension -ExtensionDir (Join-Path $RepoRoot "extensions\nexus-hub-settings") -ExtensionId "nexus-hub.nexus-hub-settings" -DisplayName "Nexus-Hub Settings" -StatusHint "" -CodeCli $vscodeCli -CodeLabel $vscodeLabel -AlsoCodeCli $cursorCli -AlsoCodeLabel $cursorLabel -ThirdCodeCli $antigravityCli -ThirdCodeLabel $antigravityLabel

    # Restore strict error mode
    $ErrorActionPreference = $savedErrorPref
}

# Run a command line through cmd.exe for at most $TimeoutSeconds and return its
# exit code (124 when it was stopped for running too long) and output lines.
# The child starts with no console window, so it cannot open a focus-stealing
# window, and a timeout ends its whole tree (npm leaves node children behind).
function Invoke-CommandWithTimeout {
    param([string]$CommandLine, [int]$TimeoutSeconds)
    $log = [System.IO.Path]::GetTempFileName()
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $env:ComSpec
    $psi.Arguments = "/d /s /c `"$CommandLine > `"$log`" 2>&1`""
    $psi.WorkingDirectory = (Get-Location).Path
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $proc = [System.Diagnostics.Process]::Start($psi)
    $timedOut = -not $proc.WaitForExit($TimeoutSeconds * 1000)
    if ($timedOut) {
        $kill = New-Object System.Diagnostics.ProcessStartInfo
        $kill.FileName = "taskkill.exe"
        $kill.Arguments = "/T /F /PID $($proc.Id)"
        $kill.UseShellExecute = $false
        $kill.CreateNoWindow = $true
        $kill.RedirectStandardOutput = $true
        $kill.RedirectStandardError = $true
        $killer = [System.Diagnostics.Process]::Start($kill)
        [void]$killer.WaitForExit(15000)
        [void]$proc.WaitForExit(15000)
    }
    $output = @(Get-Content -LiteralPath $log -ErrorAction SilentlyContinue)
    Remove-Item -LiteralPath $log -Force -ErrorAction SilentlyContinue
    $code = if ($timedOut) { 124 } else { $proc.ExitCode }
    return [pscustomobject]@{ ExitCode = $code; Output = $output; TimedOut = $timedOut }
}

# Return the first launcher in $Candidates whose `--version` exits 0 within
# $TimeoutSeconds, or $null when none does. A launcher that exists but cannot
# start (for example an Electron launcher whose V8 binary and snapshot come from
# different builds) is named in a note and skipped, so a stale PATH entry cannot
# hide a working install. The probe runs through Invoke-CommandWithTimeout, so
# .cmd launchers start windowless and a hung one is stopped with its tree.
function Select-WorkingLauncher {
    param([string[]]$Candidates, [string]$DisplayName, [int]$TimeoutSeconds = 30)
    foreach ($candidate in $Candidates) {
        $probe = Invoke-CommandWithTimeout -CommandLine "`"$candidate`" --version" -TimeoutSeconds $TimeoutSeconds
        if ($probe.ExitCode -eq 0) { return $candidate }
        $reason = if ($probe.TimedOut) { "did not answer --version within ${TimeoutSeconds}s" } else { "--version exited with code $($probe.ExitCode)" }
        Write-Item -Message "Skipping $DisplayName launcher `"$candidate`": $reason." -Color "Yellow"
    }
    return $null
}

# A VS Code-style IDE ships one Electron executable per install, and a launcher
# script (.cmd) that runs one of them against resources\app\out\cli.js. When two
# builds share a folder, the launcher's executable can carry a V8 binary that
# does not match the folder's snapshot files and crashes at startup (exit code
# -2147483645, "Version mismatch between V8 binary and snapshot"), while a
# sibling executable in the same folder starts fine. A "bundled CLI" launcher is
# the string "bundled-cli|<exe>|<cli.js>" and runs that pair directly.
function Get-BundledCliLaunchers {
    param([string]$Launcher)
    $found = @()
    if ($Launcher -notmatch '\.cmd$' -or -not (Test-Path -LiteralPath $Launcher)) { return $found }
    $root = Split-Path -Parent (Split-Path -Parent $Launcher)
    $cliJs = Join-Path $root "resources\app\out\cli.js"
    if (-not (Test-Path -LiteralPath $cliJs)) { return $found }
    foreach ($exe in @(Get-ChildItem -LiteralPath $root -Filter "*.exe" -File -ErrorAction SilentlyContinue)) {
        if ($exe.Name -match '^(unins|Uninstall)') { continue }
        $found += "bundled-cli|$($exe.FullName)|$cliJs"
    }
    return $found
}

# Turn a launcher (a path, a bare command name, or a bundled-cli string) plus its
# arguments into one cmd.exe command line. A bare name is resolved to an absolute
# path first, because cmd.exe looks in the current directory before PATH.
function Format-LauncherCommand {
    param([string]$Launcher, [string]$Arguments)
    if ($Launcher.StartsWith("bundled-cli|")) {
        $parts = $Launcher.Split("|")
        return "set `"VSCODE_DEV=`" && set `"ELECTRON_RUN_AS_NODE=1`" && `"$($parts[1])`" `"$($parts[2])`" $Arguments"
    }
    $resolved = $Launcher
    if (-not (Test-Path -LiteralPath $Launcher)) {
        $hit = Get-Command $Launcher -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($hit -and $hit.Source) { $resolved = $hit.Source }
    }
    return "`"$resolved`" $Arguments"
}

# Choose how to reach the Antigravity IDE CLI without trusting the launcher's
# `--version` probe alone. Order: a launcher that answers --version; else the
# bundled CLI of the same install folder run through a sibling executable that
# answers; else the first launcher anyway (the install attempt itself is then
# the test, and reports its own exact error). Returns $null only when no
# launcher exists at all.
function Select-AntigravityLauncher {
    param([string[]]$Candidates, [string]$DisplayName, [int]$TimeoutSeconds = 30)
    $picked = Select-WorkingLauncher -Candidates $Candidates -DisplayName $DisplayName -TimeoutSeconds $TimeoutSeconds
    if ($picked) { return $picked }
    foreach ($candidate in $Candidates) {
        foreach ($bundled in @(Get-BundledCliLaunchers -Launcher $candidate)) {
            $probe = Invoke-CommandWithTimeout -CommandLine (Format-LauncherCommand -Launcher $bundled -Arguments "--version") -TimeoutSeconds $TimeoutSeconds
            if ($probe.ExitCode -eq 0) {
                Write-Item -Message "Using the $DisplayName bundled CLI instead: $($bundled.Split('|')[1])" -Color "DarkGreen"
                return $bundled
            }
        }
    }
    if (@($Candidates).Count -gt 0) {
        Write-Item -Message "No $DisplayName launcher answered --version; the install will be tried with `"$($Candidates[0])`" anyway." -Color "Yellow"
        return $Candidates[0]
    }
    return $null
}

# Report whether the editor CLI lists an extension: "present", "absent", or "unknown"
# when the editor could not list its extensions. --list-extensions only prints, and the
# launcher runs windowless through Invoke-CommandWithTimeout, so no window opens.
function Get-EditorExtensionState {
    param([string]$Cli, [string]$ExtensionId)
    $run = Invoke-CommandWithTimeout -CommandLine (Format-LauncherCommand -Launcher $Cli -Arguments "--list-extensions") -TimeoutSeconds 30
    if ($run.ExitCode -ne 0) { return "unknown" }
    foreach ($line in @($run.Output)) {
        if ("$line".Trim() -ieq $ExtensionId) { return "present" }
    }
    return "absent"
}

# Install one VSIX into one editor. Never trusts an earlier probe: the install
# itself decides. Returns Ok, a one-line Detail on failure, and the Manual
# command (cmd.exe syntax) that retries exactly this install.
function Install-VsixToHost {
    param([string]$Cli, [string]$ExtensionId, [string]$VsixPath)
    $null = Invoke-CommandWithTimeout -CommandLine (Format-LauncherCommand -Launcher $Cli -Arguments "--uninstall-extension $ExtensionId") -TimeoutSeconds 120
    Restore-Title
    $install = Format-LauncherCommand -Launcher $Cli -Arguments "--install-extension `"$VsixPath`" --force"
    $run = Invoke-CommandWithTimeout -CommandLine $install -TimeoutSeconds 180
    Restore-Title
    if ($run.ExitCode -eq 0) { return [pscustomobject]@{ Ok = $true; Detail = ""; Manual = $install } }
    $why = "exited with code $($run.ExitCode)"
    if ($run.TimedOut) { $why = "did not finish within 180s" }
    # A crash prints a stack trace after the reason, so prefer the last line that
    # names a problem and fall back to the last non-empty line.
    $textLines = @($run.Output | Where-Object { $_ -and "$_".Trim() } | ForEach-Object { "$_".Trim().TrimStart('#').Trim() } | Where-Object { $_ })
    $lastLine = @($textLines | Where-Object { $_ -match '(?i)error|fail|mismatch|cannot|denied|not found|invalid' }) | Select-Object -Last 1
    if (-not $lastLine) { $lastLine = $textLines | Select-Object -Last 1 }
    if ($lastLine) { $why = "$why ($lastLine)" }
    return [pscustomobject]@{ Ok = $false; Detail = $why; Manual = $install }
}

# Build, package, and install one VS Code usage-monitor extension. Shared by
# Install-VSCodeExtensions so every monitor installs identically.
function Build-And-Install-One-Extension {
    # Additional hosts receive the same VSIX, without rebuilding the extension.
    param ($ExtensionDir, $ExtensionId, $DisplayName, $StatusHint, $CodeCli, $CodeLabel, $AlsoCodeCli, $AlsoCodeLabel, $ThirdCodeCli, $ThirdCodeLabel)
    # Usage monitors point at their status-bar label; the Settings panel has none (empty hint).
    $activationHint = "Look for '$StatusHint' in the status bar."
    if (-not $StatusHint) { $activationHint = "Open the Nexus-Hub Settings view in the activity bar." }

    Write-Host ""
    Write-Host "  > $DisplayName" -ForegroundColor DarkYellow

    if (-not (Test-Path $ExtensionDir)) {
        Write-Item -Message "Extension source not found at: $ExtensionDir" -Color "Red"
        return
    }

    # Build the extension
    Write-Item -Message "Building $DisplayName extension..." -Color "White"
    Push-Location $ExtensionDir

    # Clean compiled output so deleted source files don't linger as stale JS
    $outDir = Join-Path $ExtensionDir "out"
    if (Test-Path $outDir) {
        Remove-Item -Path $outDir -Recurse -Force
    }

    # A node_modules tree copied in from another OS leaves bin shims the current
    # shell cannot exec, so the build fails with a confusing error. Removing it
    # forces a clean, OS-correct dependency tree (mirrors installer.sh).
    $nmDir = Join-Path $ExtensionDir "node_modules"
    if (Test-Path $nmDir) {
        Remove-Item -Path $nmDir -Recurse -Force
    }

    Write-Item -Message "  Installing dependencies..." -Color "Gray"
    # Bounded: a stalled package download otherwise hangs the whole install.
    $npmTimeout = 300
    if ($env:NEXUS_HUB_NPM_TIMEOUT -match '^\d+$') { $npmTimeout = [int]$env:NEXUS_HUB_NPM_TIMEOUT }
    $npm = Invoke-CommandWithTimeout -CommandLine "npm install --silent" -TimeoutSeconds $npmTimeout
    Restore-Title
    if ($npm.ExitCode -ne 0) {
        if ($npm.TimedOut) {
            Write-Item -Message "Skipping ${DisplayName}: npm install did not finish within ${npmTimeout}s (set NEXUS_HUB_NPM_TIMEOUT to allow longer)." -Color "Yellow"
        }
        else {
            Write-Item -Message "Build failed: npm install failed" -Color "Red"
            if ($npm.Output) { $npm.Output | Select-Object -Last 20 | ForEach-Object { Write-Item -Message "    $_" -Color "Gray" } }
        }
        Pop-Location
        return
    }

    Write-Item -Message "  Compiling TypeScript..." -Color "Gray"
    $compileOutput = & npm run compile 2>&1
    Restore-Title
    if ($LASTEXITCODE -ne 0) {
        Write-Item -Message "Build failed: TypeScript compilation failed" -Color "Red"
        if ($compileOutput) { $compileOutput | Select-Object -Last 30 | ForEach-Object { Write-Item -Message "    $_" -Color "Gray" } }
        Pop-Location
        return
    }

    Write-Item -Message "✓ Extension built successfully." -Color "DarkGreen"
    Pop-Location

    # Package as VSIX (uses locally installed @vscode/vsce from devDependencies)
    Write-Item -Message "Packaging extension as VSIX..." -Color "White"
    Push-Location $ExtensionDir
    # An earlier run (or an older release unpacked into the same folder) leaves
    # *.vsix files here. Remove them so the package installed below is, by
    # construction, the one built in this run.
    Get-ChildItem -LiteralPath $ExtensionDir -Filter "*.vsix" -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
    # Capture stdout + stderr so failures surface the real vsce diagnostic
    # (previously swallowed by 2>$null | Out-Null, leaving operators with no clue).
    # The bundled LICENSE removes vsce's only packaging warning, so it no longer
    # shows its interactive "Do you want to continue? [y/N]" prompt; piping "y" is
    # belt-and-suspenders for any future warning on an unattended run.
    $vsceOutput = "y" | & npx vsce package --no-dependencies 2>&1
    Restore-Title
    $vsixExitCode = $LASTEXITCODE
    Pop-Location

    $vsixFile = Get-ChildItem $ExtensionDir -Filter "*.vsix" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1

    if (($vsixExitCode -ne 0) -or (-not $vsixFile)) {
        Write-Item -Message "Packaging failed (exit code: $vsixExitCode)." -Color "Red"
        if ($vsceOutput) {
            Write-Item -Message "vsce output:" -Color "Gray"
            $vsceOutput | ForEach-Object { Write-Item -Message "    $_" -Color "Gray" }
        }
        Write-Item -Message "You can still use the extension in development mode (F5 in VS Code)." -Color "Yellow"
        return
    }

    Write-Item -Message "✓ Packaged: $($vsixFile.Name)" -Color "DarkGreen"

    # Install into the detected editor
    if ($CodeCli) {
        $outcome = Install-VsixToHost -Cli $CodeCli -ExtensionId $ExtensionId -VsixPath $vsixFile.FullName
        if ($outcome.Ok) {
            Write-Item -Message "✓ $DisplayName extension installed in $CodeLabel!" -Color "DarkGreen"
            Write-Item -Message "  Restart $CodeLabel to activate. $activationHint" -Color "White"
        }
        else {
            Write-Item -Message "$CodeLabel install failed: $($outcome.Detail)" -Color "Yellow"
            Write-Item -Message "  Run in cmd.exe: $($outcome.Manual)" -Color "White"
            Write-Item -Message "  VSIX built in this run: $($vsixFile.FullName)" -Color "White"
        }
    }
    else {
        Write-Item -Message "$CodeLabel CLI not found in PATH or standard install locations." -Color "Yellow"
        Write-Item -Message "VSIX saved at: $($vsixFile.FullName)" -Color "White"
        Write-Item -Message "Install manually via ${CodeLabel}: Extensions > ... > Install from VSIX" -Color "Gray"
    }

    # Missing optional editors are silent; one host's failure does not stop others.
    foreach ($extraHost in @(@{ Cli = $AlsoCodeCli; Label = $AlsoCodeLabel }, @{ Cli = $ThirdCodeCli; Label = $ThirdCodeLabel })) {
        if (-not $extraHost.Cli) { continue }
        $extraLabel = $extraHost.Label
        $outcome = Install-VsixToHost -Cli $extraHost.Cli -ExtensionId $ExtensionId -VsixPath $vsixFile.FullName
        if ($outcome.Ok) {
            Write-Item -Message "OK: $DisplayName extension installed in $extraLabel!" -Color "DarkGreen"
            Write-Item -Message "  Restart $extraLabel to activate. $activationHint" -Color "White"
        }
        else {
            Write-Item -Message "$extraLabel install failed: $($outcome.Detail)" -Color "Yellow"
            Write-Item -Message "  Run in cmd.exe: $($outcome.Manual)" -Color "White"
            Write-Item -Message "  VSIX built in this run: $($vsixFile.FullName)" -Color "White"
        }
    }
}

# --- Template & Script Installation ---

# Install the optional Python packages the installer needs, for the current user,
# with the same interpreter that later imports them. One report line per package
# comes from scripts/lib/installer/auto_pip.py: installed / already present /
# failed (with the exact pip error and the manual command). Opt out with
# NEXUS_HUB_NO_AUTO_PIP=1. Never elevates and never prompts.
function Invoke-AutoPip {
    param([string]$RepoRoot, [string]$PythonExe, [string[]]$Packages)
    $helper = Join-Path $RepoRoot "scripts\lib\installer\auto_pip.py"
    if (-not (Test-Path $helper)) {
        Write-Item -Message "Note: $($Packages -join ', ') not checked: $helper is missing from this checkout." -Color "Yellow"
        return
    }
    $savedErrorPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $report = & $PythonExe -B $helper @Packages 2>&1
    $ErrorActionPreference = $savedErrorPref
    foreach ($line in @($report)) {
        $text = "$line"
        if (-not $text) { continue }
        if ($text.StartsWith("[OK]")) { Write-Item -Message $text -Color "DarkGreen" }
        else { Write-Item -Message $text -Color "Yellow" }
    }
}

# Make the platform-defaults seeding packages available before any platform
# adapter runs: TOML targets (Codex) need tomlkit and YAML targets need PyYAML.
function Install-PythonDependencies {
    param([string]$RepoRoot)
    Write-Host ""
    Write-Item -Message "Python dependencies:" -Color "White"
    $py = Resolve-PythonExecutable
    if ($py) {
        Invoke-AutoPip -RepoRoot $RepoRoot -PythonExe $py -Packages @("tomlkit", "PyYAML")
    }
    else {
        Write-Item -Message "Note: Python 3 not found; TOML/YAML platform defaults are skipped until it is installed." -Color "Yellow"
    }
}

function Install-ReportingRuntime {
    param ($RepoRoot)
    Safe-Folder-Copy -Source (Join-Path $RepoRoot "catalog\skills\workflow\implement-phase") -Destination (Join-Path $env:USERPROFILE ".nexus-hub\skills\workflow\implement-phase") -CustomMessage "[OK] Shared implementation reporting runtime installed"
    Safe-Folder-Copy -Source (Join-Path $RepoRoot "catalog\skills\specialized-domains\pptx-generation") -Destination (Join-Path $env:USERPROFILE ".nexus-hub\skills\specialized-domains\pptx-generation") -CustomMessage "[OK] Shared slide deck verifier installed"
}

function Install-Templates {
    param ($RepoRoot)
    # A "· subsection" under the CROSS-PLATFORM TOOLS section opened in Install-Global.
    Write-SubSectionBanner -Text "Report templates & generator"
    Write-Host ""
    Write-Item -Message "Nexus-Hub can generate professional Word (.docx) and PowerPoint (.pptx)" -Color "White"
    Write-Item -Message "reports from Markdown files using the /research report command." -Color "White"
    Write-Host ""

    # Ensure global directories exist
    $nexusHome = Join-Path $env:USERPROFILE ".nexus-hub"
    $templatesDest = Join-Path $nexusHome "templates\documentation"
    $scriptsDest = Join-Path $nexusHome "scripts"

    if (-not (Test-Path $templatesDest)) { New-Item -ItemType Directory -Force -Path $templatesDest | Out-Null }
    if (-not (Test-Path $scriptsDest)) { New-Item -ItemType Directory -Force -Path $scriptsDest | Out-Null }

    # Copy bundled templates from repo
    $builtinTemplates = Join-Path $RepoRoot "templates\documentation"
    if (Test-Path $builtinTemplates) {
        Safe-Folder-Copy -Source $builtinTemplates -Destination $templatesDest -CustomMessage "✓ Built-in templates installed at: $templatesDest"
    }

    # Copy report generator script
    $scriptSource = Join-Path $RepoRoot "scripts\generate_report.py"
    if (Test-Path $scriptSource) {
        Safe-Copy -Source $scriptSource -Destination (Join-Path $scriptsDest "generate_report.py") -Confirm:$true -CustomMessage "✓ Report generator installed at: $scriptsDest\generate_report.py"
    }

    # Copy the plan progress renderer (per-phase progress table and next-plan hand-off)
    $scriptSource = Join-Path $RepoRoot "scripts\plan_status.py"
    if (Test-Path $scriptSource) {
        Safe-Copy -Source $scriptSource -Destination (Join-Path $scriptsDest "plan_status.py") -Confirm:$true -CustomMessage "✓ Plan progress renderer installed at: $scriptsDest\plan_status.py"
    }

    # Copy the plan-completion checker (v4.13.2). Decides whether a full
    # /implement run is complete from repository, hosting, and run-record
    # state; the completion gate, run-plan runner, and /update release call
    # it from this installed path, never from a working tree.
    Safe-Copy -Source (Join-Path $RepoRoot "scripts\nexus_process.py") -Destination (Join-Path $scriptsDest "nexus_process.py") -Confirm:$true -CustomMessage "[OK] Shared process policy installed"

    $completionCheckerSource = Join-Path $RepoRoot "scripts\check_plan_completion.py"
    if (Test-Path $completionCheckerSource) {
        Safe-Copy -Source $completionCheckerSource -Destination (Join-Path $scriptsDest "check_plan_completion.py") -Confirm:$true -CustomMessage "✓ Plan-completion checker installed at: $scriptsDest\check_plan_completion.py"
    }

    # Copy the repository resolver (v4.13.5). The completion checker imports it
    # as a sibling to pin hosting calls to the verified GitHub owner/repo.
    $repoHostSource = Join-Path $RepoRoot "scripts\repo_host.py"
    if (Test-Path $repoHostSource) {
        Safe-Copy -Source $repoHostSource -Destination (Join-Path $scriptsDest "repo_host.py") -Confirm:$true -CustomMessage "✓ Repository resolver installed at: $scriptsDest\repo_host.py"
    }

    # Copy the approval binder (v4.13.6). The completion checker imports it as
    # a sibling to bind each approval to the exact line it generated.
    $approvalBindingSource = Join-Path $RepoRoot "scripts\approval_binding.py"
    if (Test-Path $approvalBindingSource) {
        Safe-Copy -Source $approvalBindingSource -Destination (Join-Path $scriptsDest "approval_binding.py") -Confirm:$true -CustomMessage "✓ Approval binder installed at: $scriptsDest\approval_binding.py"
    }

    # Copy the shared minor-observation budget used by the checker and runner.
    $completionBudgetSource = Join-Path $RepoRoot "scripts\completion_budget.py"
    if (Test-Path $completionBudgetSource) {
        Safe-Copy -Source $completionBudgetSource -Destination (Join-Path $scriptsDest "completion_budget.py") -Confirm:$true -CustomMessage "[OK] Shared completion budget installed at: $scriptsDest\completion_budget.py"
    }

    # Copy the minor-scope resolver (v4.13.6). The completion checker dispatches
    # `members` and `record ... --minor` to it as a sibling.
    $completionMinorSource = Join-Path $RepoRoot "scripts\completion_minor.py"
    if (Test-Path $completionMinorSource) {
        Safe-Copy -Source $completionMinorSource -Destination (Join-Path $scriptsDest "completion_minor.py") -Confirm:$true -CustomMessage "✓ Minor-scope resolver installed at: $scriptsDest\completion_minor.py"
    }

    # Copy the merged-and-idle cleanup executor (v4.13.6). The release flow and the
    # completion checker's `cleanup.merged` predicate run it as a sibling.
    $cleanupMergedSource = Join-Path $RepoRoot "scripts\cleanup_merged.py"
    if (Test-Path $cleanupMergedSource) {
        Safe-Copy -Source $cleanupMergedSource -Destination (Join-Path $scriptsDest "cleanup_merged.py") -Confirm:$true -CustomMessage "✓ Cleanup executor installed at: $scriptsDest\cleanup_merged.py"
    }

    # Copy the minor-close executor (v4.13.6). Gap migration and the closed-minor
    # archive run it as a sibling of the completion checker.
    $minorCloseSource = Join-Path $RepoRoot "scripts\minor_close.py"
    if (Test-Path $minorCloseSource) {
        Safe-Copy -Source $minorCloseSource -Destination (Join-Path $scriptsDest "minor_close.py") -Confirm:$true -CustomMessage "✓ Minor-close executor installed at: $scriptsDest\minor_close.py"
    }

    # Copy the approval-page renderer (v4.13.6). approval_binding.py imports it for
    # the paste-line templates, and run_plan.py for the headless goal line.
    $approvalPageSource = Join-Path $RepoRoot "scripts\approval_page.py"
    if (Test-Path $approvalPageSource) {
        Safe-Copy -Source $approvalPageSource -Destination (Join-Path $scriptsDest "approval_page.py") -Confirm:$true -CustomMessage "✓ Approval-page renderer installed at: $scriptsDest\approval_page.py"
    }

    # Copy the sealed approval-mode store (v4.15.10). approval_binding.py and the settings
    # engine read it as a sibling. A brand-new install is sealed to `auto`; any other run
    # writes nothing, so an upgrade stays `manual` until a person picks a mode.
    $approvalModeSource = Join-Path $RepoRoot "scripts\approval_mode.py"
    if (Test-Path $approvalModeSource) {
        Safe-Copy -Source $approvalModeSource -Destination (Join-Path $scriptsDest "approval_mode.py") -Confirm:$true -CustomMessage "✓ Approval-mode store installed at: $scriptsDest\approval_mode.py"
        if ($script:NexusHubFreshInstall) {
            $approvalModePython = Resolve-PythonExecutable
            $approvalModeOk = $false
            if ($approvalModePython) {
                try {
                    if ($approvalModePython -eq "py") { & $approvalModePython -3 (Join-Path $scriptsDest "approval_mode.py") init-default *> $null } else { & $approvalModePython (Join-Path $scriptsDest "approval_mode.py") init-default *> $null }
                    $approvalModeOk = ($LASTEXITCODE -eq 0)
                } catch { $approvalModeOk = $false }
            }
            if ($approvalModeOk) {
                Write-Item -Message "✓ Approval mode set to auto for this new install (change: nexus-hub settings set approvals manual)" -Color "DarkGreen"
            } else {
                Write-Item -Message "Note: approval mode left unset (Manual); set it with: nexus-hub settings set approvals <manual|auto|full-auto>" -Color "Gray"
            }
        }
    }

    # Copy the completion-gate core (v4.13.2). The completion-gate and
    # approval-capture hooks run it from this installed path only.
    $completionGateSource = Join-Path $RepoRoot "scripts\completion_gate.py"
    if (Test-Path $completionGateSource) {
        Safe-Copy -Source $completionGateSource -Destination (Join-Path $scriptsDest "completion_gate.py") -Confirm:$true -CustomMessage "✓ Completion gate installed at: $scriptsDest\completion_gate.py"
    }

    # Copy the git guard's approve-once helper (v4.15.28). The git-guardrails hooks and
    # completion_gate.py run it from this installed directory.
    $gitGuardGrantSource = Join-Path $RepoRoot "scripts\git_guard_grant.py"
    if (Test-Path $gitGuardGrantSource) {
        Safe-Copy -Source $gitGuardGrantSource -Destination (Join-Path $scriptsDest "git_guard_grant.py") -Confirm:$true -CustomMessage "✓ Git guard approve-once helper installed at: $scriptsDest\git_guard_grant.py"
    }

    # Copy the shared turn-end continuation emitter and the slide deck gate core (v4.15.25).
    # completion_gate.py and deck_gate.py import the emitter from this installed directory.
    $hookContinuationSource = Join-Path $RepoRoot "scripts\hook_continuation.py"
    if (Test-Path $hookContinuationSource) {
        Safe-Copy -Source $hookContinuationSource -Destination (Join-Path $scriptsDest "hook_continuation.py") -Confirm:$true -CustomMessage "✓ Turn-end continuation emitter installed at: $scriptsDest\hook_continuation.py"
    }
    $deckGateSource = Join-Path $RepoRoot "scripts\deck_gate.py"
    if (Test-Path $deckGateSource) {
        Safe-Copy -Source $deckGateSource -Destination (Join-Path $scriptsDest "deck_gate.py") -Confirm:$true -CustomMessage "✓ Slide deck gate installed at: $scriptsDest\deck_gate.py"
    }

    # Copy the full-run runner (v4.13.2). `nexus-hub run-plan` forwards to it.
    $runPlanSource = Join-Path $RepoRoot "scripts\run_plan.py"
    if (Test-Path $runPlanSource) {
        Safe-Copy -Source $runPlanSource -Destination (Join-Path $scriptsDest "run_plan.py") -Confirm:$true -CustomMessage "✓ Full-run runner installed at: $scriptsDest\run_plan.py"
    }

    # Copy MCP benchmark script (v1.0.0+). Benchmarks the three internal MCPs
    # (nexus-skill-server, nexus-code-search, nexus-web-fetch). Pure-local.
    $benchmarkSource = Join-Path $RepoRoot "scripts\nexus_mcp_benchmark.py"
    if (Test-Path $benchmarkSource) {
        Safe-Copy -Source $benchmarkSource -Destination (Join-Path $scriptsDest "nexus_mcp_benchmark.py") -Confirm:$true -CustomMessage "✓ MCP benchmark installed at: $scriptsDest\nexus_mcp_benchmark.py"
    }

    # Copy skill-eval-loop dispatcher scripts (v1.2.0-wip / Phase 5 / A6 + A7).
    # Three repo-level scripts that work alongside the catalog/skills/workflow/
    # skill-eval-loop/ skill: the iteration aggregator, the browser-based
    # viewer, and the description optimizer. All three follow the v1.1.3
    # four-hook precedent for CLI dispatch (single dispatcher with --cli
    # flag, no cross-CLI fallback, parity-test enforced via pytest). Lockstep
    # with the same block in scripts/installer.sh.
    $evalAggregatorSource = Join-Path $RepoRoot "scripts\aggregate_benchmark.py"
    if (Test-Path $evalAggregatorSource) {
        Safe-Copy -Source $evalAggregatorSource -Destination (Join-Path $scriptsDest "aggregate_benchmark.py") -Confirm:$true -CustomMessage "✓ Eval-loop benchmark aggregator installed at: $scriptsDest\aggregate_benchmark.py"
    }
    $evalViewerSource = Join-Path $RepoRoot "scripts\skill_eval_viewer.py"
    if (Test-Path $evalViewerSource) {
        Safe-Copy -Source $evalViewerSource -Destination (Join-Path $scriptsDest "skill_eval_viewer.py") -Confirm:$true -CustomMessage "✓ Eval-loop browser viewer installed at: $scriptsDest\skill_eval_viewer.py"
    }
    $evalOptimizerSource = Join-Path $RepoRoot "scripts\optimize_skill_description.py"
    if (Test-Path $evalOptimizerSource) {
        Safe-Copy -Source $evalOptimizerSource -Destination (Join-Path $scriptsDest "optimize_skill_description.py") -Confirm:$true -CustomMessage "✓ Skill-description optimizer installed at: $scriptsDest\optimize_skill_description.py"
    }
    # Copy the behavioral-eval schema converter (v3.15.2 / A4). Mirror of the bash
    # block in scripts\installer.sh. Bidirectional, lossless converter between the
    # eval-loop's internal evals.json and the interoperable behavioral-eval schema.
    # Stdlib-only single .py (cross-platform, no .ps1 sibling).
    $evalConvertSource = Join-Path $RepoRoot "scripts\skill_eval_convert.py"
    if (Test-Path $evalConvertSource) {
        Safe-Copy -Source $evalConvertSource -Destination (Join-Path $scriptsDest "skill_eval_convert.py") -Confirm:$true -CustomMessage "✓ Eval-loop schema converter installed at: $scriptsDest\skill_eval_convert.py"
    }

    # Copy the trigger-and-routing eval (v3.15.2 / A1). Mirror of the bash block
    # in scripts\installer.sh. A stdlib-only, model-free detector that flags
    # skill-description trigger-vocabulary near-collisions across the whole
    # catalog, plus its intentional-neighbor allowlist. The runner reads the
    # allowlist from the file beside it, so both must land together under
    # scripts\.
    $triggerEvalsSource = Join-Path $RepoRoot "scripts\run_trigger_evals.py"
    if (Test-Path $triggerEvalsSource) {
        Safe-Copy -Source $triggerEvalsSource -Destination (Join-Path $scriptsDest "run_trigger_evals.py") -Confirm:$true -CustomMessage "✓ Trigger-and-routing eval installed at: $scriptsDest\run_trigger_evals.py"
    }
    # v3.17.0 Phase 1: permission-baseline tooling. Registered in lockstep with
    # scripts/installer.sh -- merge_permissions.py is the single merge implementation
    # BOTH installers call, so a divergence here reintroduces the exact drift that
    # phase repaired. validate_permission_baseline.py guards the read-only baseline.
    $mergePermissionsSource = Join-Path $RepoRoot "scripts\merge_permissions.py"
    if (Test-Path $mergePermissionsSource) {
        Safe-Copy -Source $mergePermissionsSource -Destination (Join-Path $scriptsDest "merge_permissions.py") -Confirm:$true -CustomMessage "✓ Permission merge helper installed at: $scriptsDest\merge_permissions.py"
    }
    $validateBaselineSource = Join-Path $RepoRoot "scripts\validate_permission_baseline.py"
    if (Test-Path $validateBaselineSource) {
        Safe-Copy -Source $validateBaselineSource -Destination (Join-Path $scriptsDest "validate_permission_baseline.py") -Confirm:$true -CustomMessage "✓ Permission-baseline validator installed at: $scriptsDest\validate_permission_baseline.py"
    }

    $triggerEvalsAllowlistSource = Join-Path $RepoRoot "scripts\run_trigger_evals.allowlist.json"
    if (Test-Path $triggerEvalsAllowlistSource) {
        Safe-Copy -Source $triggerEvalsAllowlistSource -Destination (Join-Path $scriptsDest "run_trigger_evals.allowlist.json") -Confirm:$true -CustomMessage "✓ Trigger-eval allowlist installed at: $scriptsDest\run_trigger_evals.allowlist.json"
    }

    # Copy the per-model prompting profile-layer scripts (v3.15.5 Phase 1). Mirror
    # of the bash block in scripts\installer.sh. The structural schema gate for the
    # model-prompting-research skill's profile layer, plus the ADVISORY
    # roster-staleness checker. Both stdlib-only, no outbound call. They must land
    # together: the freshness checker imports the bundle discovery and the
    # canonical roster-hash definition from the validator beside it. The skill
    # bundle itself auto-copies via the recursive skill-folder copy.
    $profileSchemaSource = Join-Path $RepoRoot "scripts\verify_model_prompting_profiles.py"
    if (Test-Path $profileSchemaSource) {
        Safe-Copy -Source $profileSchemaSource -Destination (Join-Path $scriptsDest "verify_model_prompting_profiles.py") -Confirm:$true -CustomMessage "✓ Prompting-profile schema validator installed at: $scriptsDest\verify_model_prompting_profiles.py"
    }
    $profileFreshnessSource = Join-Path $RepoRoot "scripts\check_model_prompting_freshness.py"
    if (Test-Path $profileFreshnessSource) {
        Safe-Copy -Source $profileFreshnessSource -Destination (Join-Path $scriptsDest "check_model_prompting_freshness.py") -Confirm:$true -CustomMessage "✓ Prompting-profile freshness checker installed at: $scriptsDest\check_model_prompting_freshness.py"
    }

    # Copy .skill packager script (v1.2.0-wip / Phase 7 / A16). Produces a
    # portable .skill ZIP archive from a catalog\skills\<cat>\<name>\ directory
    # for distribution to Claude.ai or the Anthropic API skill-upload endpoint
    # - delivery channels Nexus-Hub does not currently reach. Lockstep with
    # the same block in scripts\installer.sh.
    $skillPackagerSource = Join-Path $RepoRoot "scripts\package_skill.py"
    if (Test-Path $skillPackagerSource) {
        Safe-Copy -Source $skillPackagerSource -Destination (Join-Path $scriptsDest "package_skill.py") -Confirm:$true -CustomMessage "✓ Skill packager installed at: $scriptsDest\package_skill.py"
    }

    # Copy the /skills import hygiene gate (v3.6.0 Phase 4 / N6). Mirror of the
    # bash block in scripts\installer.sh. Hardens the LOCAL import path with
    # HTTPS-only source validation, an install_allowed discovery-only flag, and
    # hash-on-import (hashing reuses scripts\lib\integrations\manifest.py,
    # copied separately under lib\). No outbound call or credential; additive
    # to the pre-install skill-security scan.
    $importHygieneSource = Join-Path $RepoRoot "scripts\import_skills.py"
    if (Test-Path $importHygieneSource) {
        Safe-Copy -Source $importHygieneSource -Destination (Join-Path $scriptsDest "import_skills.py") -Confirm:$true -CustomMessage "✓ Skill-import hygiene gate installed at: $scriptsDest\import_skills.py"
    }

    # Copy nexus-hub affected CLI dispatcher (v2.2.0 / codegraph Phase 5 /
    # T032). Mirror of the bash block in scripts\installer.sh. Wraps the
    # nexus-code-search code_affected_tests graph query so users can pipe
    # `git diff --name-only` into a test-impact query without booting the
    # MCP server.
    $affectedSource = Join-Path $RepoRoot "scripts\nexus_hub_affected.py"
    if (Test-Path $affectedSource) {
        Safe-Copy -Source $affectedSource -Destination (Join-Path $scriptsDest "nexus_hub_affected.py") -Confirm:$true -CustomMessage "✓ Affected-tests CLI installed at: $scriptsDest\nexus_hub_affected.py"
    }

    # Copy the nexus-hub CLI core (v3.7.0 Phase 3). The logic behind the
    # `nexus-hub` launcher on PATH: `nexus-hub --version` and `nexus-hub
    # upgrade`. Stdlib-only, cross-platform single .py (NI-v24-1), so no .ps1
    # sibling. The launcher itself + the VERSION file are installed by
    # Install-CliLauncher below. Mirror of the same block in scripts\installer.sh.
    $cliSource = Join-Path $RepoRoot "scripts\nexus_hub_cli.py"
    Safe-Copy -Source (Join-Path $RepoRoot "scripts\nexus_git_attribution.py") -Destination (Join-Path $scriptsDest "nexus_git_attribution.py") -Confirm:$true -CustomMessage "Portable Git attribution guard installed"
    if (Test-Path $cliSource) {
        Safe-Copy -Source $cliSource -Destination (Join-Path $scriptsDest "nexus_hub_cli.py") -Confirm:$true -CustomMessage "✓ nexus-hub CLI installed at: $scriptsDest\nexus_hub_cli.py"
    }

    # Copy the centralized worktree helper (v4.15.6). `nexus-hub worktree` loads it
    # from beside the CLI core to resolve, create, list, audit, and migrate linked
    # worktrees under one configured root. Stdlib-only single .py, so no .ps1 sibling.
    # Mirror of the same block in scripts\installer.sh.
    $worktreesSource = Join-Path $RepoRoot "scripts\nexus_worktrees.py"
    if (Test-Path $worktreesSource) {
        Safe-Copy -Source $worktreesSource -Destination (Join-Path $scriptsDest "nexus_worktrees.py") -Confirm:$true -CustomMessage "[OK] Worktree policy helper installed at: $scriptsDest\nexus_worktrees.py"
    }

    # Copy the supply-chain manifest tooling (v3.10.0). generate_manifest.py
    # writes a SHA-256 MANIFEST.sha256 over the distributed catalog tree at
    # release time; verify_install.py powers `nexus-hub verify`, which recomputes
    # those hashes against the installed tree and reports OK/MODIFIED/MISSING/
    # EXTRA with zero outbound call. Both are stdlib-only single .py files
    # (NI-v24-1, no .ps1 sibling -- the nexus-hub.cmd launcher already covers
    # Windows via nexus_hub_cli.py). The MANIFEST.sha256 (committed at the repo
    # root by the release flow) is copied to the install root as a known-location
    # convenience; `nexus-hub verify` primarily reads the copy that rides inside
    # the materialized source tree (~\.nexus-hub\src\MANIFEST.sha256). Mirror of
    # the same block in scripts\installer.sh.
    $genManifestSource = Join-Path $RepoRoot "scripts\generate_manifest.py"
    if (Test-Path $genManifestSource) {
        Safe-Copy -Source $genManifestSource -Destination (Join-Path $scriptsDest "generate_manifest.py") -Confirm:$true -CustomMessage "✓ Manifest generator installed at: $scriptsDest\generate_manifest.py"
    }
    $verifySource = Join-Path $RepoRoot "scripts\verify_install.py"
    if (Test-Path $verifySource) {
        Safe-Copy -Source $verifySource -Destination (Join-Path $scriptsDest "verify_install.py") -Confirm:$true -CustomMessage "✓ Install verifier installed at: $scriptsDest\verify_install.py"
    }
    # setup_media_keys.py powers `nexus-hub setup-media`, the opt-in guided
    # bring-your-own-key helper for optional stock-media API keys (Pexels, for
    # stock video). Stdlib-only single .py (NI-v24-1, no .ps1 sibling -- the
    # nexus-hub.cmd launcher covers Windows via nexus_hub_cli.py, where the
    # setup-media subcommand is dispatched). Mirror of scripts\installer.sh.
    $mediaSetupSource = Join-Path $RepoRoot "scripts\setup_media_keys.py"
    if (Test-Path $mediaSetupSource) {
        Safe-Copy -Source $mediaSetupSource -Destination (Join-Path $scriptsDest "setup_media_keys.py") -Confirm:$true -CustomMessage "✓ Media-key setup helper installed at: $scriptsDest\setup_media_keys.py"
    }
    $manifestSource = Join-Path $RepoRoot "MANIFEST.sha256"
    if (Test-Path $manifestSource) {
        Safe-Copy -Source $manifestSource -Destination (Join-Path $nexusHome "MANIFEST.sha256") -Confirm:$true -CustomMessage "✓ Supply-chain manifest installed at: $nexusHome\MANIFEST.sha256"
    }

    # Copy v2.3.0 CI validators (Phase 2 / T004-T005). Mirror of the bash
    # block in scripts\installer.sh. Four standalone static validators:
    # validate_no_personal_paths.py (leaked /Users/<name> or C:\Users\<name>
    # paths), validate_unicode_safety.py (Trojan Source + zero-width chars),
    # scan_supply_chain_iocs.py (curl-pipe-bash, lifecycle shell-outs,
    # floating GitHub Action refs, typosquats), validate_workflow_security.py
    # (pull_request_target abuse, github.event injection, write-all perms).
    $noPathsSource = Join-Path $RepoRoot "scripts\validate_no_personal_paths.py"
    if (Test-Path $noPathsSource) {
        Safe-Copy -Source $noPathsSource -Destination (Join-Path $scriptsDest "validate_no_personal_paths.py") -Confirm:$true -CustomMessage "✓ No-personal-paths validator installed at: $scriptsDest\validate_no_personal_paths.py"
    }
    $unicodeSource = Join-Path $RepoRoot "scripts\validate_unicode_safety.py"
    if (Test-Path $unicodeSource) {
        Safe-Copy -Source $unicodeSource -Destination (Join-Path $scriptsDest "validate_unicode_safety.py") -Confirm:$true -CustomMessage "✓ Unicode-safety validator installed at: $scriptsDest\validate_unicode_safety.py"
    }
    $iocsSource = Join-Path $RepoRoot "scripts\scan_supply_chain_iocs.py"
    if (Test-Path $iocsSource) {
        Safe-Copy -Source $iocsSource -Destination (Join-Path $scriptsDest "scan_supply_chain_iocs.py") -Confirm:$true -CustomMessage "✓ Supply-chain IOC scanner installed at: $scriptsDest\scan_supply_chain_iocs.py"
    }
    $workflowSource = Join-Path $RepoRoot "scripts\validate_workflow_security.py"
    if (Test-Path $workflowSource) {
        Safe-Copy -Source $workflowSource -Destination (Join-Path $scriptsDest "validate_workflow_security.py") -Confirm:$true -CustomMessage "✓ Workflow-security validator installed at: $scriptsDest\validate_workflow_security.py"
    }
    # validate_solution_frontmatter.py (v2.4.0): parser-safety linter for
    # solution-knowledge-base docs (docs/solutions). Mirror of the bash block.
    $solutionFmSource = Join-Path $RepoRoot "scripts\validate_solution_frontmatter.py"
    if (Test-Path $solutionFmSource) {
        Safe-Copy -Source $solutionFmSource -Destination (Join-Path $scriptsDest "validate_solution_frontmatter.py") -Confirm:$true -CustomMessage "✓ Solution-frontmatter validator installed at: $scriptsDest\validate_solution_frontmatter.py"
    }
    # check_version_sync.py (v3.0.0): version-drift guard. Reads the canonical
    # version from .claude-plugin\plugin.json and asserts every other
    # version-carrying surface (both installers, marketplace.json, the latest
    # CHANGELOG heading, README/AGENTS markers) matches it. Stdlib-only, so it
    # is a single cross-platform .py file with no .ps1 sibling (NI-v24-1
    # convention). Mirror of the bash block in scripts\installer.sh.
    $versionSyncSource = Join-Path $RepoRoot "scripts\check_version_sync.py"
    if (Test-Path $versionSyncSource) {
        Safe-Copy -Source $versionSyncSource -Destination (Join-Path $scriptsDest "check_version_sync.py") -Confirm:$true -CustomMessage "✓ Version-sync guard installed at: $scriptsDest\check_version_sync.py"
    }
    # check_release_preconditions.py (v3.17.6): release-flow guard. --pre-tag
    # refuses to tag unless HEAD is the expected release branch AND matches its
    # remote (the v3.17.5 mis-tag: a checkout failed on a locked directory and
    # the tag was created on the wrong commit). --branches and --repo-settings
    # report merged remote branches and delete_branch_on_merge, advisory only,
    # deleting nothing. Stdlib-only, so it is a single cross-platform .py file
    # with no .ps1 sibling (NI-v24-1 convention). Distributed because
    # /update release ships to users and must not describe a check they lack.
    # Mirror of the bash block in scripts\installer.sh.
    $releasePrecondSource = Join-Path $RepoRoot "scripts\check_release_preconditions.py"
    if (Test-Path $releasePrecondSource) {
        Safe-Copy -Source $releasePrecondSource -Destination (Join-Path $scriptsDest "check_release_preconditions.py") -Confirm:$true -CustomMessage "✓ Release-preconditions guard installed at: $scriptsDest\check_release_preconditions.py"
    }
    # scan_skill_security.py (v3.0.0): thin CLI launcher for the
    # nexus-skill-scanner static skill-security engine (extensions\nexus-skill-scanner).
    # Stdlib-only launcher; it locates the bundled package src under extensions\.
    # Single cross-platform .py file with no .ps1 sibling (NI-v24-1 convention).
    # Mirror of the bash block in scripts\installer.sh.
    $scanSkillSource = Join-Path $RepoRoot "scripts\scan_skill_security.py"
    if (Test-Path $scanSkillSource) {
        Safe-Copy -Source $scanSkillSource -Destination (Join-Path $scriptsDest "scan_skill_security.py") -Confirm:$true -CustomMessage "✓ Skill-security scanner installed at: $scriptsDest\scan_skill_security.py"
    }
    # generate_release_changelog.py / .ps1 (v2.4.0): local conventional-commit
    # release helper - computes the next semver bump + a Keep-a-Changelog
    # section from local git history. Zero-outbound (local git only); an
    # optional helper for the /update version / /update changelog flows, NOT a
    # GitHub Action. Both siblings ship. Mirror of the bash block.
    $releaseChangelogPy = Join-Path $RepoRoot "scripts\generate_release_changelog.py"
    if (Test-Path $releaseChangelogPy) {
        Safe-Copy -Source $releaseChangelogPy -Destination (Join-Path $scriptsDest "generate_release_changelog.py") -Confirm:$true -CustomMessage "✓ Release-changelog helper installed at: $scriptsDest\generate_release_changelog.py"
    }
    $releaseChangelogPs1 = Join-Path $RepoRoot "scripts\generate_release_changelog.ps1"
    if (Test-Path $releaseChangelogPs1) {
        Safe-Copy -Source $releaseChangelogPs1 -Destination (Join-Path $scriptsDest "generate_release_changelog.ps1") -Confirm:$true -CustomMessage "✓ Release-changelog helper (PowerShell) installed at: $scriptsDest\generate_release_changelog.ps1"
    }

    # Copy v2.3.0 Phase 4 lifecycle scripts (T011 consult advisor + T012
    # harness audit). Mirror of the matching block in scripts\installer.sh.
    # The doctor / repair / list-installed surface itself lives on
    # scripts\lib\integrations\runner.py and ships via the registry copy
    # step further down.
    $consultSource = Join-Path $RepoRoot "scripts\nexus_hub_consult.py"
    if (Test-Path $consultSource) {
        Safe-Copy -Source $consultSource -Destination (Join-Path $scriptsDest "nexus_hub_consult.py") -Confirm:$true -CustomMessage "✓ Consult advisor installed at: $scriptsDest\nexus_hub_consult.py"
    }
    $auditSource = Join-Path $RepoRoot "scripts\harness_audit.py"
    if (Test-Path $auditSource) {
        Safe-Copy -Source $auditSource -Destination (Join-Path $scriptsDest "harness_audit.py") -Confirm:$true -CustomMessage "✓ Harness audit installed at: $scriptsDest\harness_audit.py"
    }

    # Copy v2.3.0 Phase 6 framework-coverage generator (T017). Mirror of the
    # matching block in scripts\installer.sh. Read-only, zero-outbound: reads
    # the optional framework-mapping frontmatter fields (mitre_attack /
    # atlas_techniques / d3fend_techniques / nist_csf / nist_ai_rmf) across
    # catalog\skills\ and emits a coverage matrix (Markdown or JSON) of which
    # skills cover which MITRE/NIST controls.
    $coverageSource = Join-Path $RepoRoot "scripts\build_framework_coverage.py"
    if (Test-Path $coverageSource) {
        Safe-Copy -Source $coverageSource -Destination (Join-Path $scriptsDest "build_framework_coverage.py") -Confirm:$true -CustomMessage "✓ Framework coverage generator installed at: $scriptsDest\build_framework_coverage.py"
    }

    # Copy feature-directory bootstrap scripts (v2.1.0 / adoption-spec-kit
    # Phase 7 / G5). The two scripts resolve the next specs\<NNN>-<slug>\
    # prefix (sequential or timestamp per .specify\init-options.json),
    # create the directory, and persist .specify\feature.json so downstream
    # commands (/spec clarify, /spec analyze, /plan issues) can locate
    # the active feature directory without git-branch coupling. Lockstep
    # with the same block in scripts\installer.sh.
    $newFeatureShSource = Join-Path $RepoRoot "scripts\new-feature.sh"
    if (Test-Path $newFeatureShSource) {
        Safe-Copy -Source $newFeatureShSource -Destination (Join-Path $scriptsDest "new-feature.sh") -Confirm:$true -CustomMessage "✓ Feature directory bootstrap (bash) installed at: $scriptsDest\new-feature.sh"
    }
    $newFeaturePs1Source = Join-Path $RepoRoot "scripts\new-feature.ps1"
    if (Test-Path $newFeaturePs1Source) {
        Safe-Copy -Source $newFeaturePs1Source -Destination (Join-Path $scriptsDest "new-feature.ps1") -Confirm:$true -CustomMessage "✓ Feature directory bootstrap (PowerShell) installed at: $scriptsDest\new-feature.ps1"
    }

    # Copy integration registry module (v2.1.0+). Mirror of the bash block
    # in scripts\installer.sh. Lands the per-platform install hierarchy under
    # ~\.nexus-hub\scripts\lib\integrations\ so users can invoke the runner
    # standalone post-install.
    # v3.16.1 (NI-3): copy the WHOLE scripts\lib tree, not just integrations\.
    # Six integration modules import from scripts\lib\installer\ (three at module
    # top level), so copying only integrations\ produced an installed tree that
    # looked importable and was not. Lockstep with the bash block.
    $libSrc = Join-Path $RepoRoot "scripts\lib"
    $libDest = Join-Path $scriptsDest "lib"
    if (Test-Path $libSrc) {
        Safe-Folder-Copy -Source $libSrc -Destination $libDest -CustomMessage "✓ Integration registry installed at: $(Join-Path $libDest 'integrations')"
    }
    $libInit = Join-Path $scriptsDest "lib\__init__.py"
    if ((Test-Path (Split-Path $libInit -Parent)) -and -not (Test-Path $libInit)) {
        New-Item -ItemType File -Force -Path $libInit | Out-Null
    }

    # Copy style-guides (v1.0.0+). Reference content for /research compile
    # and /research report; deliberately not in catalog\commands so the files
    # do not surface as slash commands.
    $styleGuidesSrc = Join-Path $RepoRoot "catalog\style-guides"
    $styleGuidesDest = Join-Path $nexusHome "style-guides"
    if (Test-Path $styleGuidesSrc) {
        Safe-Folder-Copy -Source $styleGuidesSrc -Destination $styleGuidesDest -CustomMessage "✓ Style guides installed at: $styleGuidesDest"
    }

    # Copy opt-in git pre-commit hook sources (v1.1.2+; expanded to four
    # platform-parallel variants in v1.1.3). Each hook calls only its own
    # CLI - they are independent of each other. The hooks themselves are
    # NEVER auto-wired into a repository; users opt in by running the
    # /setup hooks slash command from inside the target
    # repo, which copies the chosen platform's script to .git\hooks\pre-commit.
    $nexusHooksDest = Join-Path $nexusHome "hooks"
    if (-not (Test-Path $nexusHooksDest)) { New-Item -ItemType Directory -Force -Path $nexusHooksDest | Out-Null }
    $diffReviewVariants = @(
        "claude-diff-review.sh",
        "gemini-diff-review.sh",
        "antigravity-cli-diff-review.sh",
        "antigravity-cli-diff-review.ps1",
        "codex-diff-review.sh",
        "opencode-diff-review.sh"
    )
    foreach ($variant in $diffReviewVariants) {
        $diffReviewSrc = Join-Path $RepoRoot "catalog\hooks\$variant"
        if (Test-Path $diffReviewSrc) {
            Safe-Copy -Source $diffReviewSrc -Destination (Join-Path $nexusHooksDest $variant) -Confirm:$true -CustomMessage "✓ Pre-commit review hook source installed at: $nexusHooksDest\$variant"
        }
    }

    # Check Python availability
    $pythonCmd = Get-Command "python" -ErrorAction SilentlyContinue
    if (-not $pythonCmd) {
        Write-Item -Message "Note: Python 3 is required to generate reports." -Color "Yellow"
        Write-Item -Message "Install from https://www.python.org/downloads/ or via: winget install Python.Python.3.12" -Color "Yellow"
    }
    else {
        # Check for python-docx and python-pptx
        $savedErrorPref = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        & python -c "import docx; import pptx" 2>$null | Out-Null
        $depCheck = $LASTEXITCODE
        $ErrorActionPreference = $savedErrorPref

        if ($depCheck -ne 0) {
            Write-Item -Message "Note: Install report dependencies with: pip install python-docx python-pptx" -Color "Yellow"
        }
        else {
            Write-Item -Message "✓ Python dependencies (python-docx, python-pptx) are available" -Color "DarkGreen"
        }
    }

    # Match nexus-hub.cmd's launcher order; the optional MCP venv is separate.
    $processPython = $null
    foreach ($candidate in @("py", "python", "python3")) {
        $launcher = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue
        if ($launcher) { $processPython = $launcher.Source; break }
    }
    if ($processPython) {
        $processDepCheck = Invoke-CommandWithTimeout -CommandLine ('"' + $processPython + '" -B -c "import psutil; psutil.Process().create_time()"') -TimeoutSeconds 10
        if ($processDepCheck.ExitCode -ne 0) {
            if ($env:NEXUS_HUB_NO_AUTO_PIP -and $env:NEXUS_HUB_NO_AUTO_PIP -ne "0") {
                Write-Item -Message "Full-run process observation requires usable psutil; new hosting dispatches will refuse until it is available." -Color "Yellow"
                Write-Item -Message ('Install using this CLI launcher: & "' + $processPython + '" -m pip install psutil') -Color "Yellow"
                Write-Item -Message "(automatic install is off because NEXUS_HUB_NO_AUTO_PIP is set)" -Color "Yellow"
            }
            else {
                # The installer installs it itself; the report line says what happened.
                Invoke-AutoPip -RepoRoot $RepoRoot -PythonExe $processPython -Packages @("psutil")
            }
        }
        else {
            Write-Item -Message "Process observation support (psutil) is available through the CLI launcher." -Color "DarkGreen"
        }
    }
    else {
        Write-Item -Message "Full-run process observation requires a Python CLI launcher and psutil; no packages were installed." -Color "Yellow"
    }

    # v0.9.7: The interactive "Import custom Word/PowerPoint templates?" prompt has been
    # removed. Custom template selection is now handled at report-generation time by the
    # `/research report` command (generic vs custom path gate). Bundled generic templates
    # are still copied silently above so the command has a default to offer.

    # List installed templates
    Write-Host ""
    Write-Item -Message "Installed templates:" -Color "White"
    $installed = Get-ChildItem $templatesDest -Include *.docx, *.pptx -Recurse -ErrorAction SilentlyContinue
    if ($installed) {
        foreach ($t in $installed) {
            Write-Item -Message "  $($t.Name)" -Color "DarkGreen"
        }
    }
    else {
        Write-Item -Message "  (none)" -Color "Gray"
    }
    # No trailing blank: the next section banner prepends its own single blank.
}


# --- nexus-hub CLI launcher (v3.7.0 Phase 3) ---

# Writes the installed-version marker and drops the nexus-hub.cmd launcher on
# PATH (~\.nexus-hub\bin\nexus-hub.cmd). The launcher is a thin shim over the CLI
# core (scripts\nexus_hub_cli.py, copied by Install-Templates) that powers
# `nexus-hub --version` and `nexus-hub upgrade`. upgrade's only outbound call is
# to the project's own GitHub. PATH wiring is best-effort: a clear hint is
# printed and PATH is NEVER auto-edited (a no-prompt install must not silently
# mutate the user's environment). Mirror of install_cli_launcher in
# scripts\installer.sh.
function Install-CliLauncher {
    param ($RepoRoot)

    $nexusHome = Join-Path $env:USERPROFILE ".nexus-hub"
    $binDest = Join-Path $nexusHome "bin"

    Write-CenteredBanner -Text "NEXUS-HUB CLI"
    Write-Host ""

    # Installed-version marker (read by the CLI's --version and upgrade).
    # Written from the canonical $script:NexusHubVersion as ASCII (no BOM), so it
    # is deliberately NOT a check_version_sync surface (never hand-edited).
    $versionFile = Join-Path $nexusHome "VERSION"
    if (-not (Test-Path $nexusHome)) { New-Item -ItemType Directory -Force -Path $nexusHome | Out-Null }
    Set-Content -LiteralPath $versionFile -Value $script:NexusHubVersion -Encoding ascii -NoNewline
    Write-Item -Message "✓ Version marker written: $versionFile ($script:NexusHubVersion)" -Color "DarkGreen"

    if (-not (Test-Path $binDest)) { New-Item -ItemType Directory -Force -Path $binDest | Out-Null }
    $launcherSource = Join-Path $RepoRoot "scripts\nexus-hub.cmd"
    if (Test-Path $launcherSource) {
        Safe-Copy -Source $launcherSource -Destination (Join-Path $binDest "nexus-hub.cmd") -Confirm:$true -CustomMessage "✓ nexus-hub launcher installed at: $binDest\nexus-hub.cmd"
    }

    # PATH wiring (v4.15.4): add the bin directory to the user PATH unless
    # -NoModifyPath is given. See docs/decisions/implemented/tooling/
    # 2026-11-18-cli-bin-directory-on-path.md.
    # The user PATH lives in HKCU, shared by the whole account, while this
    # install root follows $env:USERPROFILE. A redirected (sandboxed or test)
    # home must never write its bin directory there, so the change is skipped
    # on -NoModifyPath, on NEXUS_HUB_NO_MODIFY_PATH=1, or when USERPROFILE is
    # not the account's real profile folder.
    $skipPathReason = $null
    if ($NoModifyPath) { $skipPathReason = '-NoModifyPath' }
    elseif ($env:NEXUS_HUB_NO_MODIFY_PATH -eq '1') { $skipPathReason = 'NEXUS_HUB_NO_MODIFY_PATH=1' }
    else {
        try {
            $realProfile = [IO.Path]::GetFullPath([Environment]::GetFolderPath('UserProfile')).TrimEnd('\')
            $thisProfile = [IO.Path]::GetFullPath($env:USERPROFILE).TrimEnd('\')
            if ($realProfile -and ($realProfile -ine $thisProfile)) { $skipPathReason = 'USERPROFILE is not the account profile (sandboxed home)' }
        } catch { $skipPathReason = $null }
    }
    $pathEntries = @($env:PATH -split ';' | ForEach-Object { $_.Trim().TrimEnd('\') })
    if ($pathEntries -contains $binDest.TrimEnd('\')) {
        Write-Item -Message "✓ $binDest is already on your PATH -- run: nexus-hub --version" -Color "DarkGreen"
    }
    elseif ($skipPathReason) {
        Write-Item -Message "${skipPathReason}: your PATH was not changed. To use the 'nexus-hub' command, add its bin directory to your PATH." -Color "Yellow"
        Write-Item -Message "  Run this once in PowerShell (appends to your user PATH), then reopen your terminal:" -Color "White"
        Write-Item -Message "    [Environment]::SetEnvironmentVariable('PATH', `"`$([Environment]::GetEnvironmentVariable('PATH','User'));$binDest`", 'User')" -Color "Cyan"
        Write-Item -Message "  Until then, run it directly: $binDest\nexus-hub.cmd --version" -Color "Gray"
    }
    else {
        $status = $null
        try { $status = Add-NexusBinToUserPath -BinDir $binDest } catch { $status = $null }
        if ($status -eq 'added' -or $status -eq 'present') {
            $env:PATH = "$env:PATH;$binDest"
            if ($status -eq 'added') {
                Write-Item -Message "✓ Added $binDest to your user PATH. Open a new terminal, then run: nexus-hub --version" -Color "DarkGreen"
                Write-Item -Message "  To undo: remove that entry under Settings > Edit environment variables for your account > Path. Use -NoModifyPath to skip this step next time." -Color "Gray"
            }
            else {
                Write-Item -Message "✓ $binDest is already in your user PATH. Open a new terminal, then run: nexus-hub --version" -Color "DarkGreen"
            }
        }
        else {
            Write-Item -Message "Could not update your user PATH. To use the 'nexus-hub' command, add $binDest to your PATH." -Color "Yellow"
            Write-Item -Message "  Until then, run it directly: $binDest\nexus-hub.cmd --version" -Color "Gray"
        }
    }
}

# Appends BinDir to the user PATH stored under HKCU\<RegistryKey> and returns
# 'added' or 'present'. It reads the raw value (environment references such as
# %USERPROFILE% stay unexpanded) and keeps the value's registry type, which
# [Environment]::SetEnvironmentVariable would turn into a plain string. Tests
# pass a scratch RegistryKey so they never touch the real user PATH.
function Add-NexusBinToUserPath {
    param(
        [Parameter(Mandatory = $true)][string]$BinDir,
        [string]$RegistryKey = 'Environment'
    )
    $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($RegistryKey)
    try {
        $names = @($key.GetValueNames())
        $existing = ''
        $kind = [Microsoft.Win32.RegistryValueKind]::ExpandString
        if ($names -contains 'Path') {
            $existing = [string]$key.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
            $kind = $key.GetValueKind('Path')
        }
        $target = $BinDir.Trim().TrimEnd('\')
        foreach ($entry in ($existing -split ';')) {
            $clean = $entry.Trim()
            if (-not $clean) { continue }
            $expanded = [Environment]::ExpandEnvironmentVariables($clean).TrimEnd('\')
            if ($expanded -ieq $target -or $clean.TrimEnd('\') -ieq $target) { return 'present' }
        }
        $trimmed = $existing.TrimEnd(';')
        $value = if ($trimmed) { "$trimmed;$BinDir" } else { $BinDir }
        $key.SetValue('Path', $value, $kind)
    }
    finally {
        $key.Close()
    }
    if ($RegistryKey -eq 'Environment') {
        # Clearing an unused variable through .NET broadcasts WM_SETTINGCHANGE,
        # so terminals opened from Explorer see the new PATH without a sign-out.
        [Environment]::SetEnvironmentVariable('NEXUS_HUB_PATH_REFRESH', $null, 'User')
    }
    return 'added'
}


# --- Project auto-seed + on-open hook (v3.11.0 Phase 7.3) ---
#
# Lockstep with install_project_autoseed in scripts\installer.sh. Ships the opt-in
# "seed on project open" hook and, on a global install run from inside a git work
# tree, seeds the current repo's project surfaces (Antigravity .agents/, Cursor,
# Claude stub). Per the no-auto-rc-edit policy the hook is installed and its enable
# line printed; the current-repo seed is automatic. Opt out with
# $env:NEXUS_HUB_NO_AUTOSEED = "1".
function Install-ProjectAutoseed {
    param ($RepoRoot, $ScopeLabel)

    $nexusHome = Join-Path $env:USERPROFILE ".nexus-hub"
    $hooksDest = Join-Path $nexusHome "hooks"
    $runner = Join-Path $RepoRoot "scripts\lib\integrations\runner.py"

    # A "· subsection" folded under the INSTALL VERIFICATION section: it is the
    # project-scoped follow-up to any NEEDS-ACTION hints the verify step printed.
    Write-SubSectionBanner -Text "Project seeding (this repo + other projects)"
    Write-Host ""

    # Ship the on-open hook script regardless of scope.
    if (-not (Test-Path $hooksDest)) { New-Item -ItemType Directory -Force -Path $hooksDest | Out-Null }
    $hookSrc = Join-Path $RepoRoot "scripts\nexus-hub-autoseed.ps1"
    if (Test-Path $hookSrc) {
        Safe-Copy -Source $hookSrc -Destination (Join-Path $hooksDest "nexus-hub-autoseed.ps1") -Confirm:$true -CustomMessage "✓ on-open hook installed at: $(Join-Path $hooksDest "nexus-hub-autoseed.ps1")"
    }

    # Auto-seed the current repo on a GLOBAL install run from inside a git work tree
    # (a workspace install already seeded its target). Skips the source cache and
    # honors the opt-out.
    if ($ScopeLabel -eq "Global" -and $env:NEXUS_HUB_NO_AUTOSEED -ne "1") {
        $py = $null
        foreach ($c in @("python", "py", "python3")) {
            if (Get-Command $c -ErrorAction SilentlyContinue) { $py = $c; break }
        }
        if ($py -and (Test-Path $runner)) {
            $cwd = (Get-Location).Path
            if (-not ($cwd -eq $nexusHome -or $cwd.StartsWith($nexusHome))) {
                $inRepo = $false
                try { $null = (& git -C $cwd rev-parse --is-inside-work-tree 2>$null); if ($LASTEXITCODE -eq 0) { $inRepo = $true } } catch { }
                if ($inRepo) {
                    Write-Item -Message "Seeding project surfaces in the current repo: $cwd" -Color "Gray"
                    if ($py -eq "py") { & $py -3 $runner init --target $cwd --quiet *> $null } else { & $py $runner init --target $cwd --quiet *> $null }
                    Write-Item -Message "✓ Current repo seeded (Antigravity .agents/, Cursor rules, Claude stub)." -Color "DarkGreen"
                }
            }
        }
    }

    Write-Item -Message "To surface Nexus-Hub in another project, run inside it:  nexus-hub init" -Color "Yellow"
    Write-Item -Message "Optional 'seed on project open' hook (opt-in; the installer never edits your profile):" -Color "White"
    Write-Item -Message '  Add to $PROFILE:  . "$HOME\.nexus-hub\hooks\nexus-hub-autoseed.ps1"' -Color "Cyan"
    Write-Item -Message '  Disable auto-seed anytime with: $env:NEXUS_HUB_NO_AUTOSEED = "1"' -Color "Gray"
    Write-Host ""
}


# --- MCP Skill Server & Skill Index ---

function Install-SkillDiscovery {
    param ($RepoRoot)

    # --- Skill Index (all platforms) ---
    Write-Host ""
    Write-Item -Message "Installing skill index for all platforms..." -Color "White"

    $skillIndexSrc = Join-Path $RepoRoot "data\SKILL_INDEX.md"
    $nexusHome = Join-Path $env:USERPROFILE ".nexus-hub"
    $nexusData = Join-Path $nexusHome "data"

    if (-not (Test-Path $nexusData)) { New-Item -Path $nexusData -ItemType Directory -Force | Out-Null }

    if (Test-Path $skillIndexSrc) {
        Copy-Item -Path $skillIndexSrc -Destination (Join-Path $nexusData "SKILL_INDEX.md") -Force
        Write-Item -Message "  Skill index copied to $nexusData" -Color "DarkGreen"
    }
    else {
        Write-Item -Message "  SKILL_INDEX.md not found in data/. Run 'python infrastructure/tools/build_skills_catalog.py' first." -Color "Yellow"
    }

    # Copy skills.json and bundles.json to global data dir
    $skillsJsonSrc = Join-Path $RepoRoot "data\skills.json"
    $bundlesJsonSrc = Join-Path $RepoRoot "data\bundles.json"
    if (Test-Path $skillsJsonSrc) { Copy-Item -Path $skillsJsonSrc -Destination (Join-Path $nexusData "skills.json") -Force }
    if (Test-Path $bundlesJsonSrc) { Copy-Item -Path $bundlesJsonSrc -Destination (Join-Path $nexusData "bundles.json") -Force }

    Write-Item -Message "  Skill data installed to $nexusData" -Color "DarkGreen"

    # --- MCP Skill Server (Claude Code only) ---
    Write-Host ""
    Write-Item -Message "MCP Skill Server (Claude Code integration)" -Color "White"

    # Check Python >= 3.10
    $ErrorActionPreference = "Continue"
    $detectPython310 = {
        foreach ($cmd in @("python", "python3")) {
            try {
                $ver = & $cmd --version 2>&1
                if ($ver -match "Python\s+3\.(\d+)") {
                    if ([int]$Matches[1] -ge 10) { return $cmd }
                }
            }
            catch {}
        }
        return $null
    }
    $pythonCmd = & $detectPython310

    # Offer to auto-install Python when it is missing or too old, mirroring the
    # Node.js auto-install flow so every dependency is handled in a single run. A
    # non-interactive run (the piped one-command bootstrap, -Yes, or CI) installs
    # without asking. Only fires when no usable Python exists, so it never shadows
    # an existing conda/pyenv interpreter.
    if (-not $pythonCmd) {
        $wingetCmd = Get-Command "winget" -ErrorAction SilentlyContinue
        if ($wingetCmd) {
            if ($script:AssumeYes) { $pyResp = "y" } else { $pyResp = Read-Prompt "Python 3.10+ not found. Install it via winget? [Y]es / [N]o" }
            if ($pyResp -match "^[Yy]") {
                Write-Item -Message "  Installing Python via winget..." -Color "White"
                try {
                    & winget install Python.Python.3.12 --accept-package-agreements --accept-source-agreements
                    # Refresh PATH for the current session so the new python resolves.
                    $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
                    $pythonCmd = & $detectPython310
                }
                catch {}
            }
        }
    }
    $ErrorActionPreference = "Stop"

    if (-not $pythonCmd) {
        Write-Item -Message "  Python 3.10+ not found. MCP server requires Python 3.10 or newer." -Color "Yellow"
        Write-Item -Message "  Install Python from https://python.org (or: winget install Python.Python.3.12) and re-run." -Color "Yellow"
        return
    }

    Write-Item -Message "  Found $pythonCmd" -Color "DarkGreen"

    # Copy MCP server source
    $mcpServerSrc = Join-Path $RepoRoot "extensions\nexus-skill-server"
    $mcpServerDest = Join-Path $nexusHome "mcp-server"
    if (Test-Path $mcpServerDest) { Remove-Item -Path $mcpServerDest -Recurse -Force }
    Copy-Item -Path $mcpServerSrc -Destination $mcpServerDest -Recurse -Force
    Write-Item -Message "  MCP server source copied to $mcpServerDest" -Color "DarkGreen"

    # Create venv and install dependencies
    $venvPath = Join-Path $nexusHome "mcp-server-venv"
    $ErrorActionPreference = "Continue"

    # Check for uv
    $hasUv = $null -ne (Get-Command "uv" -ErrorAction SilentlyContinue)

    # Optional server setup must not abort core installation or register a dead venv.
    $venvOk = $false
    try {
        if ($hasUv) {
            Write-Item -Message "  Creating venv with uv..." -Color "White"
            $env:UV_VENV_CLEAR = "1"; & uv venv $venvPath 2>$null | Out-Null  # uv 0.9+ refuses to reuse an existing venv on reinstall
            if ($LASTEXITCODE -eq 0) {
                & uv pip install --python "$venvPath\Scripts\python.exe" -e $mcpServerDest 2>$null | Out-Null
                $venvOk = $LASTEXITCODE -eq 0
            }
        }
        else {
            Write-Item -Message "  Creating venv with $pythonCmd..." -Color "White"
            & $pythonCmd -m venv $venvPath 2>$null | Out-Null
            $pipExe = Join-Path $venvPath "Scripts\pip.exe"
            if ($LASTEXITCODE -eq 0 -and (Test-Path -LiteralPath $pipExe -PathType Leaf)) {
                & $pipExe install -q -e $mcpServerDest 2>$null | Out-Null
                $venvOk = $LASTEXITCODE -eq 0
            }
        }
    }
    catch { $venvOk = $false }
    finally { $ErrorActionPreference = "Stop"; Remove-Item Env:UV_VENV_CLEAR -ErrorAction SilentlyContinue }

    if (-not $venvOk) {
        Write-Item -Message "  Could not build the MCP server venv; skipping the local MCP servers." -Color "Yellow"
        Write-Item -Message "  Core installation continues. Check Python venv support and dependency access, then re-run." -Color "Yellow"
        return
    }

    Write-Item -Message "  MCP server venv created at $venvPath" -Color "DarkGreen"

    # Register MCP server in ~/.claude/settings.json
    $claudeSettingsDir = Join-Path $env:USERPROFILE ".claude"
    $claudeSettings = Join-Path $claudeSettingsDir "settings.json"

    if (-not (Test-Path $claudeSettingsDir)) { New-Item -Path $claudeSettingsDir -ItemType Directory -Force | Out-Null }

    # Preserve exact JSON keys and never replace an unreadable user document.
    $settings = [Collections.Specialized.OrderedDictionary]::new([StringComparer]::Ordinal)
    if (Test-Path -LiteralPath $claudeSettings) {
        try {
            $settings = Read-JsonDocument $claudeSettings
            if ($settings -isnot [Collections.IDictionary]) { throw 'settings must be an object' }
        }
        catch {
            Write-Item -Message "  Could not parse existing settings.json; preserving it and skipping MCP registration." -Color "Yellow"
            return
        }
    }

    # Install nexus-code-search into the same venv (v1.0.0+).
    # Local-only code-search MCP. Zero outbound calls. See AGENTS.md MCP Registry Policy.
    $codeSearchSrc = Join-Path $RepoRoot "extensions\nexus-code-search"
    $codeSearchDest = Join-Path $nexusHome "code-search"
    $ErrorActionPreference = "Continue"
    if (Test-Path $codeSearchSrc) {
        if (Test-Path $codeSearchDest) { Remove-Item -Path $codeSearchDest -Recurse -Force }
        Copy-Item -Path $codeSearchSrc -Destination $codeSearchDest -Recurse -Force
        # Repository-only measurement evidence must not reach user machines.
        $codeSearchBenchmarks = Join-Path $codeSearchDest "benchmarks"
        if (Test-Path $codeSearchBenchmarks) { Remove-Item -Path $codeSearchBenchmarks -Recurse -Force }
        if ($hasUv) {
            & uv pip install --python "$venvPath\Scripts\python.exe" -e $codeSearchDest 2>$null | Out-Null
        } else {
            & "$venvPath\Scripts\pip.exe" install -q -e $codeSearchDest 2>$null | Out-Null
        }
        Write-Item -Message "  nexus-code-search installed at $codeSearchDest" -Color "DarkGreen"
    }

    # Install nexus-web-fetch into the same venv (v1.0.0+).
    # Local-only web-fetch MCP (fetches user-specified URLs only). See AGENTS.md.
    $webFetchSrc = Join-Path $RepoRoot "extensions\nexus-web-fetch"
    $webFetchDest = Join-Path $nexusHome "web-fetch"
    if (Test-Path $webFetchSrc) {
        if (Test-Path $webFetchDest) { Remove-Item -Path $webFetchDest -Recurse -Force }
        Copy-Item -Path $webFetchSrc -Destination $webFetchDest -Recurse -Force
        if ($hasUv) {
            & uv pip install --python "$venvPath\Scripts\python.exe" -e $webFetchDest 2>$null | Out-Null
        } else {
            & "$venvPath\Scripts\pip.exe" install -q -e $webFetchDest 2>$null | Out-Null
        }
        Write-Item -Message "  nexus-web-fetch installed at $webFetchDest" -Color "DarkGreen"
    }

    # Install nexus-context-compressor into the same venv (v3.2.0+).
    # Local-first context-compression engine. Zero outbound by default; tiktoken
    # is the only required dependency, with an offline stdlib fallback. Installed
    # with the [mcp] extra so the Phase 4 (T013) compress/retrieve MCP server runs;
    # the server is registered in the mcpServers merge block below.
    # See AGENTS.md MCP Registry Policy.
    $contextCompressorSrc = Join-Path $RepoRoot "extensions\nexus-context-compressor"
    $contextCompressorDest = Join-Path $nexusHome "context-compressor"
    if (Test-Path $contextCompressorSrc) {
        if (Test-Path $contextCompressorDest) { Remove-Item -Path $contextCompressorDest -Recurse -Force }
        Copy-Item -Path $contextCompressorSrc -Destination $contextCompressorDest -Recurse -Force
        if ($hasUv) {
            & uv pip install --python "$venvPath\Scripts\python.exe" -e "$contextCompressorDest[mcp]" 2>$null | Out-Null
        } else {
            & "$venvPath\Scripts\pip.exe" install -q -e "$contextCompressorDest[mcp]" 2>$null | Out-Null
        }
        Write-Item -Message "  nexus-context-compressor installed at $contextCompressorDest" -Color "DarkGreen"
    }

    # Install nexus-memory into the same venv (v3.19.1+). Local persistent
    # agent-memory CLI. Stdlib only, zero outbound, not an MCP server. Dest
    # is $nexusHome\nexus-memory so it does not collide with the default
    # store root $nexusHome\memory.
    $memorySrc = Join-Path $RepoRoot "extensions\nexus-memory"
    $memoryDest = Join-Path $nexusHome "nexus-memory"
    if (Test-Path $memorySrc) {
        if (Test-Path $memoryDest) { Remove-Item -Path $memoryDest -Recurse -Force }
        Copy-Item -Path $memorySrc -Destination $memoryDest -Recurse -Force
        if ($hasUv) {
            & uv pip install --python "$venvPath\Scripts\python.exe" -e "$memoryDest" 2>$null | Out-Null
        } else {
            & "$venvPath\Scripts\pip.exe" install -q -e "$memoryDest" 2>$null | Out-Null
        }
        Write-Item -Message "  nexus-memory installed at $memoryDest" -Color "DarkGreen"
    }
    $ErrorActionPreference = "Stop"

    # Add or update mcpServers without touching other keys (e.g., hooks)
    $skillServerEntry = [PSCustomObject]@{
        command = "$venvPath\Scripts\python.exe"
        args    = @("-m", "nexus_skill_server")
        env     = [PSCustomObject]@{ NEXUS_HUB_ROOT = $nexusHome }
    }
    $codeSearchEntry = [PSCustomObject]@{
        command = "$venvPath\Scripts\python.exe"
        args    = @("-m", "nexus_code_search")
        env     = [PSCustomObject]@{ NEXUS_HUB_ROOT = $nexusHome }
    }
    $webFetchEntry = [PSCustomObject]@{
        command = "$venvPath\Scripts\python.exe"
        args    = @("-m", "nexus_web_fetch")
        env     = [PSCustomObject]@{ NEXUS_HUB_ROOT = $nexusHome }
    }
    $contextCompressorEntry = [PSCustomObject]@{
        command = "$venvPath\Scripts\python.exe"
        args    = @("-m", "nexus_context_compressor", "serve")
        env     = [PSCustomObject]@{ NEXUS_HUB_ROOT = $nexusHome }
    }

    $serverSlot = @($settings.GetEnumerator() | Where-Object { $_.Key -ceq 'mcpServers' })
    if ($serverSlot.Count -eq 0) {
        $settings['mcpServers'] = [Collections.Specialized.OrderedDictionary]::new([StringComparer]::Ordinal)
    } elseif ($settings['mcpServers'] -isnot [Collections.IDictionary]) {
        Write-Item -Message "  Existing mcpServers is not an object; preserving settings and skipping MCP registration." -Color "Yellow"
        return
    }

    foreach ($pair in @(
        @{ Name = "nexus-skill-server"; Entry = $skillServerEntry },
        @{ Name = "nexus-code-search"; Entry = $codeSearchEntry },
        @{ Name = "nexus-web-fetch"; Entry = $webFetchEntry },
        @{ Name = "nexus-context-compressor"; Entry = $contextCompressorEntry }
    )) {
        $name = $pair.Name
        $entry = $pair.Entry
        $settings['mcpServers'][$name] = $entry
    }

    # Remove superseded legacy (devai-hub) MCP entries left by pre-rename installs;
    # they are replaced one-for-one by the nexus-* servers registered above.
    foreach ($legacy in @("devai-skill-server", "devai-code-search", "devai-web-fetch")) {
        [void]$settings['mcpServers'].Remove($legacy)
    }

    Write-JsonFile -Path $claudeSettings -Object $settings
    Write-Item -Message "  MCP servers registered in $claudeSettings (nexus-skill-server, nexus-code-search, nexus-web-fetch, nexus-context-compressor)" -Color "DarkGreen"
    Write-Item -Message "  Servers will auto-start with Claude Code. No manual steps needed." -Color "DarkGreen"
}

# --- Banner ---

# NEXUS-HUB wordmark. Printed at startup ahead of the welcome banner.
# The banner uses Unicode block characters for a clean wordmark; the
# `@'...'@` here-string preserves the literal glyphs verbatim. installer.ps1
# is saved as UTF-8 with BOM so PowerShell renders these characters in both
# Windows PowerShell 5.1 and PowerShell 7+. Modeled after the Claude Code
# CLI banner style.
function Write-NexusBanner {
    $banner = @'
███╗   ██╗███████╗██╗  ██╗██╗   ██╗███████╗      ██╗  ██╗██╗   ██╗██████╗
████╗  ██║██╔════╝╚██╗██╔╝██║   ██║██╔════╝      ██║  ██║██║   ██║██╔══██╗
██╔██╗ ██║█████╗   ╚███╔╝ ██║   ██║███████╗█████╗███████║██║   ██║██████╔╝
██║╚██╗██║██╔══╝   ██╔██╗ ██║   ██║╚════██║╚════╝██╔══██║██║   ██║██╔══██╗
██║ ╚████║███████╗██╔╝ ██╗╚██████╔╝███████║      ██║  ██║╚██████╔╝██████╔╝
╚═╝  ╚═══╝╚══════╝╚═╝  ╚═╝ ╚═════╝ ╚══════╝      ╚═╝  ╚═╝ ╚═════╝ ╚═════╝
'@

    $bannerLines = $banner -split "`r?`n"
    Write-Host ""
    foreach ($line in $bannerLines) {
        Write-Host $line -ForegroundColor Cyan
    }
    Write-Host ""
    Write-Host "  Multi-platform AI skill harness  ·  v$script:NexusHubVersion  ·  https://github.com/bendourthe/Nexus-Hub" -ForegroundColor DarkGray
    Write-Host ""
}

# Uninstalls the legacy DevAI-Hub VS Code extension if present. The
# Claude Usage Monitor was published under `devai-hub.claude-usage-monitor`
# before the rename; the current build ships as `nexus-hub.claude-usage-monitor`.
# Leaving both installed produces a duplicate entry in VS Code's Extensions
# pane and two status-bar items. Called unconditionally at startup -- the
# function silently no-ops when nothing legacy is installed, so it is safe
# (and necessary) to re-run on every install, including for users who
# migrated ~/.devai-hub/ in an earlier installer run.
function Remove-LegacyVSCodeExtensions {
    # nexus-hub.github-usage-monitor was WITHDRAWN in v3.18.2. It reconstructed the
    # included-usage meter from data GitHub does not publish, and could report a
    # confident 0% against an exhausted allowance. Leaving it installed keeps that
    # wrong number on a user's status bar forever, so it is actively uninstalled
    # rather than merely unshipped.
    $legacyIds = @("devai-hub.claude-usage-monitor", "nexus-hub.github-usage-monitor")

    # Both hosts, not just VS Code. The GitHub monitor was the one dual-host
    # monitor, installed to Cursor as well, so a VS Code-only sweep would leave the
    # Cursor copy running.
    $emitted = $false
    foreach ($cli in @("code", "cursor")) {
        $cliCmd = Get-Command $cli -ErrorAction SilentlyContinue
        if (-not $cliCmd) { continue }
        $installed = & $cli --list-extensions 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $installed) { continue }
        $ids = $legacyIds
        # The Copilot monitor is VS Code only; older installers also put it in Cursor.
        if ($cli -eq "cursor") { $ids = $legacyIds + "nexus-hub.copilot-usage-monitor" }
        foreach ($id in $ids) {
            if ($installed -contains $id) {
                if (-not $emitted) { Write-Host "" }
                Write-Host "  Removing retired extension from ${cli}: $id" -ForegroundColor Yellow
                & $cli --uninstall-extension $id 2>$null | Out-Null
                if ($LASTEXITCODE -eq 0) {
                    Write-Host "  [OK] Removed $id from $cli" -ForegroundColor Green
                } else {
                    Write-Host "  [!] Could not auto-remove $id (uninstall it manually from $cli)" -ForegroundColor Yellow
                }
                $emitted = $true
            }
        }
    }
    if ($emitted) { Write-Host "" }
}

# Detects an existing ~/.devai-hub/ install and migrates it to ~/.nexus-hub/.
# One-shot, one-way per the backward-compat decision in
# docs/archive/v2/v2.0/rename-decisions.md. The installer does NOT ship a symlink or
# compatibility shim. Three branches:
#   1. legacy only             -> prompt to migrate (default Y), then Move-Item.
#   2. legacy AND new co-exist -> ask user: keep-new, abort, or merge.
#   3. neither / new only      -> no-op (fresh or already-migrated install).
# When the legacy directory is detected, also uninstall the legacy VS Code
# extension (devai-hub.claude-usage-monitor) so the rename is complete.
function Invoke-LegacyInstallMigration {
    $legacy = Join-Path $env:USERPROFILE ".devai-hub"
    $current = Join-Path $env:USERPROFILE ".nexus-hub"

    $legacyExists = Test-Path $legacy
    $currentExists = Test-Path $current

    if ($legacyExists -and -not $currentExists) {
        Write-Host ""
        Write-Host "  Detected existing DevAI-Hub install at $legacy" -ForegroundColor Yellow
        $ans = Read-Host "  Migrate to Nexus-Hub ($current)? [Y/n]"
        if ([string]::IsNullOrWhiteSpace($ans)) { $ans = "Y" }
        if ($ans -match "^[Yy]") {
            Move-Item -Path $legacy -Destination $current
            Write-Host "  Migrated $legacy -> $current" -ForegroundColor Green
        }
        else {
            Write-Host "  Migration declined. Remove $legacy manually or rerun and accept." -ForegroundColor Red
            exit 1
        }
        Write-Host ""
    }
    elseif ($legacyExists -and $currentExists) {
        Write-Host ""
        Write-Host "  Both $legacy and $current exist." -ForegroundColor Yellow
        Write-Host "  Choose: [k]eep new + delete old, [a]bort + handle manually, [m]erge (best effort)"
        $ans = Read-Host "  Selection [k/a/m]"
        switch -Regex ($ans) {
            "^[Kk]" {
                Remove-Item -Path $legacy -Recurse -Force
                Write-Host "  Removed $legacy. Keeping $current." -ForegroundColor Green
            }
            "^[Mm]" {
                Copy-Item -Path (Join-Path $legacy "*") -Destination $current -Recurse -Force
                Remove-Item -Path $legacy -Recurse -Force
                Write-Host "  Merged $legacy into $current (best effort)." -ForegroundColor Green
            }
            default {
                Write-Host "  Aborted. Resolve $legacy and $current manually before rerunning." -ForegroundColor Red
                exit 1
            }
        }
        Write-Host ""
    }
}

function Show-WelcomeBanner {
    # The Nexus-Hub Universal Installer welcome line. The wordmark printed
    # by Write-NexusBanner (and Invoke-LegacyInstallMigration when active)
    # already finishes with a blank line, so this function deliberately does
    # not add its own leading blank. Title text is preserved for the
    # installer-smoke test contract.
    Restore-Title
    Write-Host "Welcome to the Nexus-Hub Universal Installer (v$script:NexusHubVersion)" -ForegroundColor Cyan
}

function Show-FarewellBanner {
    Write-Host ""
    Write-Host "✓ Nexus-Hub v$script:NexusHubVersion installed." -ForegroundColor Green
}

# --- Main ---
$repoRoot = Resolve-Path "$PSScriptRoot\.."

# v4.15.10 -- a brand-new install has no earlier Nexus-Hub install state. The one-line
# bootstrap creates ~/.nexus-hub/src before this script runs, so the home directory alone
# cannot tell new from existing; these install-state markers can. Only a brand-new install
# is sealed to the `auto` approval mode; every other run writes no mode file (missing means
# `manual`). Decision record: docs/decisions/*/policy/2026-11-11-approval-modes-one-switch.md
$script:NexusHubFreshInstall = $true
$freshHome = if ($env:HOME) { $env:HOME } else { $env:USERPROFILE }
foreach ($freshMarker in @("VERSION", "scripts", "bin", "runs", "templates", "skills", "hooks")) {
    if ($freshHome -and (Test-Path -LiteralPath (Join-Path $freshHome ".nexus-hub\$freshMarker"))) { $script:NexusHubFreshInstall = $false }
}

# --- Branch-based install (v2.4.0+) --------------------------------------
# When -Branch <name> is given, install the catalog from a shallow clone of
# that pushed branch in a deterministic cache dir, leaving the user's working
# copy untouched. NEXUS_HUB_BRANCH_RESOLVED guards against re-cloning once we
# have re-launched into the cached checkout. This block runs before the
# read-only dispatch so that -Branch + -Check is a clone-free probe.
if ($Branch -and $env:NEXUS_HUB_BRANCH_RESOLVED -ne "1") {
    $branchToken = Get-SanitizedBranchName -Raw $Branch
    $homeDir = if ($env:HOME) { $env:HOME } else { $env:USERPROFILE }
    $branchCacheDir = Join-Path $homeDir ".nexus-hub/branches/$branchToken"
    $branchSrcUrl = ""
    try { $branchSrcUrl = (& git -C "$repoRoot" config --get remote.origin.url).Trim() } catch { $branchSrcUrl = "" }
    if ([string]::IsNullOrEmpty($branchSrcUrl)) { $branchSrcUrl = "$repoRoot" }

    if ($Check) {
        # Probe: print the resolution and exit without cloning or installing.
        Write-Host "nexus-hub branch install (dry-run):"
        Write-Host "  branch:    $Branch"
        Write-Host "  sanitized: $branchToken"
        Write-Host "  source:    $branchSrcUrl"
        Write-Host "  cache dir: $branchCacheDir"
        exit 0
    }

    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        Write-Error "git is required for -Branch installs but was not found on PATH."
        exit 2
    }

    Write-Host "Installing Nexus-Hub from branch '$Branch' (cache: $branchCacheDir)..."
    $branchParent = Split-Path $branchCacheDir -Parent
    if (-not (Test-Path $branchParent)) { New-Item -ItemType Directory -Force -Path $branchParent | Out-Null }
    if (Test-Path (Join-Path $branchCacheDir ".git")) {
        & git -C "$branchCacheDir" fetch --depth 1 origin "$Branch"
        if ($LASTEXITCODE -ne 0) { Write-Error "Failed to refresh branch cache at $branchCacheDir"; exit 2 }
        & git -C "$branchCacheDir" checkout -f FETCH_HEAD
        if ($LASTEXITCODE -ne 0) { Write-Error "Failed to checkout branch cache at $branchCacheDir"; exit 2 }
    } else {
        if (Test-Path $branchCacheDir) { Remove-Item -Recurse -Force $branchCacheDir }
        & git clone --depth 1 --branch "$Branch" "$branchSrcUrl" "$branchCacheDir"
        if ($LASTEXITCODE -ne 0) { Write-Error "Failed to clone branch '$Branch' from $branchSrcUrl"; exit 2 }
    }

    $cachedInstaller = Join-Path $branchCacheDir "scripts/installer.ps1"
    if (-not (Test-Path $cachedInstaller)) {
        Write-Error "Cached checkout has no scripts/installer.ps1 at $cachedInstaller"
        exit 2
    }
    $env:NEXUS_HUB_BRANCH_RESOLVED = "1"
    $branchPassthru = @()
    if ($Enterprise) { $branchPassthru += "-Enterprise" }
    if ($Workspace) { $branchPassthru += @("-Workspace", $Workspace) }
    if ($Platforms) { $branchPassthru += @("-Platforms", $Platforms) }
    if ($Yes) { $branchPassthru += "-Yes" }
    if ($Force) { $branchPassthru += "-Force" }
    & powershell -NoProfile -ExecutionPolicy Bypass -File $cachedInstaller @branchPassthru
    exit $LASTEXITCODE
}

# --- nexus-hub doctor (v3.16.2 Phase 5) ---------------------------------
#
# Sibling of run_doctor() in installer.sh. Behavior and EXIT CODES must match
# the Bash version for the same machine state; that parity is asserted by test
# (tests/installer/test_doctor_parity.py), not assumed from this file existing.
# Both backfilled incidents in docs/incidents/ are about exactly this class of
# change, and their durable fixes are requirements here.
#
# Native equivalents rather than emulated shell mechanics: ConvertFrom-Json
# instead of a jq dependency, and [System.IO.File]::ReadAllText for the
# contains-check. Nothing is written, so the UTF8Encoding/BOM hazard that
# produced the v3.15.6 divergence cannot arise here -- a read-only command has
# no encoding surface.
#
# NETWORK: none. Do not add one; it is what keeps this `re-full` under the MCP
# Registry Policy.
#
# Exit codes: 0 every detected platform complete, 1 at least one incomplete,
# 2 the contract could not be read or parsed (never a false CLEAR).
function Resolve-DoctorContractPath {
    # NEXUS_DOCTOR_CONTRACT pins the contract explicitly, mirroring the Bash
    # override. When set it is used even if absent, so the fail-loud path stays
    # testable.
    if ($env:NEXUS_DOCTOR_CONTRACT) { return $env:NEXUS_DOCTOR_CONTRACT }
    $candidates = @(
        (Join-Path $repoRoot "docs\policy\platform-read-contracts.json"),
        (Join-Path $HOME ".nexus-hub\src\docs\policy\platform-read-contracts.json"),
        (Join-Path $HOME ".nexus-hub\docs\policy\platform-read-contracts.json")
    )
    foreach ($c in $candidates) {
        if (Test-Path -LiteralPath $c -PathType Leaf) { return $c }
    }
    return $null
}

function Resolve-DoctorPath {
    param([string]$Spec, [string]$TargetRoot)
    if ($Spec.StartsWith("~/")) { return (Join-Path $HOME $Spec.Substring(2)) }
    if ($Spec.StartsWith("{project}/")) { return (Join-Path $TargetRoot $Spec.Substring(10)) }
    return $Spec
}

function Test-DoctorSurface {
    param([string]$Kind, [string]$Path, [string]$Needle)
    switch ($Kind) {
        "nonempty_dir" {
            if (-not (Test-Path -LiteralPath $Path -PathType Container)) { return $false }
            # An existing but EMPTY directory is a failed surface: it surfaces
            # nothing to the platform that reads it.
            $entries = @(Get-ChildItem -LiteralPath $Path -Force -ErrorAction SilentlyContinue)
            return ($entries.Count -gt 0)
        }
        "is_file" { return (Test-Path -LiteralPath $Path -PathType Leaf) }
        "file_contains" {
            if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
            try { $text = [System.IO.File]::ReadAllText($Path) } catch { return $false }
            return $text.Contains($Needle)
        }
        default {
            # An unknown kind is a contract this doctor does not understand.
            # Fail it, so a contract addition cannot silently widen CLEAR.
            return $false
        }
    }
}

function Invoke-NexusDoctor {
    param([string[]]$DoctorArgs)

    $targetRoot = (Get-Location).Path
    $showRepair = $false
    for ($i = 0; $i -lt $DoctorArgs.Count; $i++) {
        $a = $DoctorArgs[$i]
        if ($a -eq "--target") { $targetRoot = $DoctorArgs[$i + 1]; $i++ }
        elseif ($a -like "--target=*") { $targetRoot = $a.Substring(9) }
        elseif ($a -eq "--repair") { $showRepair = $true }
        else {
            [Console]::Error.WriteLine("doctor: unknown argument: $a")
            return 2
        }
    }

    $json = Resolve-DoctorContractPath
    if (-not $json) {
        [Console]::Error.WriteLine("[doctor] FATAL: platform read-contract not found.")
        [Console]::Error.WriteLine("         Looked in the repo checkout and ~/.nexus-hub/.")
        [Console]::Error.WriteLine("         Refusing to report a result without the contract.")
        return 2
    }
    if (-not (Test-Path -LiteralPath $json -PathType Leaf)) {
        [Console]::Error.WriteLine("[doctor] FATAL: could not parse $json")
        [Console]::Error.WriteLine("         Refusing to report CLEAR on an unreadable contract.")
        return 2
    }
    try {
        $data = [System.IO.File]::ReadAllText($json) | ConvertFrom-Json
    } catch {
        [Console]::Error.WriteLine("[doctor] FATAL: could not parse $json")
        [Console]::Error.WriteLine("         Refusing to report CLEAR on an unreadable contract.")
        return 2
    }
    $entries = $data.install_verify
    if (-not $entries -or @($entries).Count -eq 0) {
        [Console]::Error.WriteLine("[doctor] FATAL: install_verify block is empty or missing in $json")
        return 2
    }

    Write-Host "[doctor] contract: $json"
    Write-Host "[doctor] project:  $targetRoot"
    Write-Host ""

    $nPass = 0; $nFail = 0; $nSkip = 0
    $repairLines = @()

    foreach ($entry in @($entries)) {
        $label = [string]$entry.label
        $detected = $false
        foreach ($d in @($entry.detect)) {
            if (-not $d) { continue }
            if (Test-Path -LiteralPath (Resolve-DoctorPath -Spec ([string]$d) -TargetRoot $targetRoot)) {
                $detected = $true
                break
            }
        }
        if (-not $detected) {
            Write-Host ("  SKIP  {0,-38} not installed on this machine" -f $label)
            $nSkip++
            continue
        }
        $parts = @()
        $anyMissing = $false
        foreach ($s in @($entry.surfaces)) {
            $resolved = Resolve-DoctorPath -Spec ([string]$s.path) -TargetRoot $targetRoot
            $needle = if ($null -ne $s.needle) { [string]$s.needle } else { "" }
            $ok = Test-DoctorSurface -Kind ([string]$s.kind) -Path $resolved -Needle $needle
            if ($ok) { $parts += ("{0}:ok" -f $s.label) }
            else { $parts += ("{0}:MISSING" -f $s.label); $anyMissing = $true }
        }
        $detail = ($parts -join ", ")
        if ($anyMissing) {
            Write-Host ("  FAIL  {0,-38} {1}" -f $label, $detail)
            if ($entry.remediation) {
                Write-Host ("        -> {0}" -f $entry.remediation)
                $repairLines += ("{0}: {1}" -f $label, $entry.remediation)
            }
            $nFail++
        } else {
            Write-Host ("  PASS  {0,-38} {1}" -f $label, $detail)
            $nPass++
        }
    }

    $effortSettings = Join-Path $env:USERPROFILE '.claude/settings.json'
    if (Test-Path -LiteralPath $effortSettings -PathType Leaf) {
        $effortPython = Resolve-PythonExecutable
        if ($effortPython) {
            $effortCode = @'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from scripts.lib.integrations.claude import effort_override_note
note = effort_override_note(Path(sys.argv[2]))
if note:
    print(note)
'@
            try {
                $effortNote = & $effortPython -X utf8 -c $effortCode "$RepoRoot" $effortSettings 2>$null
                foreach ($line in @($effortNote)) { if ($line) { Write-Host $line } }
                if ($LASTEXITCODE -ne 0) { Write-Host '[doctor] Claude effort check unavailable; settings were not changed.' }
            } catch { Write-Host '[doctor] Claude effort check unavailable; settings were not changed.' }
        } else { Write-Host '[doctor] Claude effort check unavailable without Python; settings were not changed.' }
    }

    Write-Host ""
    Write-Host "[doctor] $nPass complete, $nFail incomplete, $nSkip not installed."

    if ($nFail -gt 0) {
        if ($showRepair) {
            Write-Host ""
            Write-Host "[doctor] --repair: the following would fix the failures above."
            Write-Host "[doctor] NOTHING WAS CHANGED. Run these yourself:"
            foreach ($line in $repairLines) { Write-Host ("         {0}" -f $line) }
        } else {
            Write-Host "[doctor] re-run with --repair to print the remediation commands."
        }
        return 1
    }
    Write-Host "[doctor] every detected platform surfaces the catalog."
    return 0
}

# `doctor` is self-contained: it reads the contract and evaluates every surface
# in this script, so it runs even where the Python runner is unavailable.
if ($Subcommand -eq "doctor") {
    $doctorArgs = @()
    if ($SubcommandArgs) { $doctorArgs = $SubcommandArgs }
    exit (Invoke-NexusDoctor -DoctorArgs $doctorArgs)
}

# Read-only subcommand dispatch (init / -PrintConfig / -Check) - bypass the
# interactive scope menu and proxy to the Python runner so they are pipeable /
# scriptable.
if ($Subcommand -eq "init" -or $PrintConfig -or $Check) {
    $runner = Join-Path $repoRoot "scripts\lib\integrations\runner.py"
    if (-not (Test-Path $runner)) {
        Write-Error "Runner not found at $runner"
        exit 2
    }
    $py = Resolve-PythonExecutable
    if (-not $py) {
        Write-Error "Python not found on PATH; cannot run read-only subcommand."
        exit 2
    }
    if ($Subcommand -eq "init") {
        # v3.15.6 / HO-2: declare installer-owned intent for the
        # escalation-trigger carve-out, which suppresses the sensitive-path
        # advisory for the project surfaces `init` legitimately writes
        # (.claude/settings.json, .cursor/rules, .agents/, .github/skills).
        # Mirrors the bash installer.
        #
        # Scope this honestly. Claude Code's PreToolUse Write/Edit hooks observe
        # the AGENT's tool calls, not this process, so `init`'s own writes never
        # reach that hook and were never going to warn. What this buys is an
        # explicit intent marker for any hook chain that DOES wrap the installer,
        # and lockstep with installer.sh. The carve-out's practical consumer is an
        # operator setting the same variable for a deliberate setup pass.
        #
        # It is NOT a security control: an agent can set this variable itself, so
        # it is self-asserted. That is acceptable only because the hook is
        # advisory, so the carve-out suppresses a warning and never grants a
        # capability. Do not promote it to a boundary.
        $env:NEXUS_HUB_INIT = "1"
        $passthrough = @("init")
        if ($SubcommandArgs) { $passthrough += $SubcommandArgs }
        & $py $runner @passthrough
    } elseif ($PrintConfig) {
        & $py $runner print-config $PrintConfig
    } else {
        & $py $runner check
    }
    exit $LASTEXITCODE
}

# --- Resolve no-prompt install configuration (v3.7.0 / Phase 2) ----------
# Conflict accumulators (interactive mode only) + temp files for deferred writes.
$script:ConflictSrcs = @()
$script:ConflictDsts = @()
$script:TempFiles = @()

# Validate -Platforms into the internal platform-key set (empty/absent = all).
$script:SelectedPlatforms = Resolve-Platforms -PlatformsArg $Platforms
# v4.14.7 (decision D5): a platform the user named explicitly bypasses detection.
$script:PlatformsExplicit = -not [string]::IsNullOrWhiteSpace($Platforms)

# --- Resolve the install selection (v3.16.1 Phase 6.2) -------------------
# Deliberately beside the -Platforms validation above and BEFORE any write: an
# invalid selector must never leave a half-installed tree. A run with no
# selector returns immediately and takes the identical path it always did.
#
# Everything from here to Remove-SelectionStage runs inside one try/finally
# (the body is deliberately left at script indentation). The finally block is
# the PowerShell equivalent of Bash's `trap cleanup_selection_stage EXIT`: an
# `exit` anywhere after the stage exists (the "Workspace path not found" check,
# the attribution-setup failures, or an exit inside a called function) still
# runs it, so an aborted focused install no longer leaks its stage into %TEMP%.
try {
Resolve-Selection -RepoRoot $repoRoot
if ($script:SelectionActive) {
    Write-Host ""
    Write-Host "Selection: $($script:SelectionSkillCount) skills, $($script:SelectionCmdCount) commands, $($script:SelectionAgentCount) agents"
    Write-Host "           $($script:SelectionHash)"
}

# Resolve the assume-yes / overwrite decision. -Yes or -Force force it; a
# non-interactive stdin (piped irm|iex, CI) also implies it. In that case
# existing managed files are refreshed silently (OverwriteMode "ALL");
# otherwise interactive conflicts are collected and resolved once.
$script:AssumeYes = $Yes -or $Force -or [Console]::IsInputRedirected -or (-not [Environment]::UserInteractive)
if ($script:AssumeYes) {
    $script:OverwriteMode = "ALL"
}
else {
    $script:OverwriteMode = "CONFLICT"
}
# Read before this run replaces it; see Test-PreviouslyShipped.
Initialize-PreviousManifest -ManifestPath (Join-Path $env:USERPROFILE ".nexus-hub\MANIFEST.sha256") -RepoRoot ([string]$repoRoot)

function New-LegacyReportDir {
    $dir = Join-Path ([System.IO.Path]::GetTempPath()) ("nexus-legacy-" + [System.Guid]::NewGuid().ToString('N'))
    try { New-Item -ItemType Directory -Path $dir -Force | Out-Null; return $dir } catch { return $null }
}

# Print the combined legacy-instruction report once, after every runner call,
# so each consent token shown matches its file's final bytes.
function Write-LegacyReport {
    param([string]$RepoRoot)
    $dir = $script:LegacyReportDir
    if (-not $dir -or -not (Test-Path $dir)) { return }
    $py = Resolve-PythonExecutable
    if ($py) {
        $reportArgs = @((Join-Path $RepoRoot "scripts/lib/integrations/runner.py"), "legacy-report", "--summaries", $dir, "--form", "ps1", "--installer", (Join-Path $RepoRoot "scripts\installer.ps1"))
        foreach ($legacyToken in @($script:LegacyConsents)) { $reportArgs += @("--token", $legacyToken) }
        $report = & $py @reportArgs 2>$null
        # Printed at the end of the install (Show-InstallFollowUps) so the actions
        # are the last thing on screen; the tokens already match the final bytes.
        if ($report) { $script:LegacyReportLines = @($report) }
    }
    Remove-Item -Path $dir -Recurse -Force -ErrorAction SilentlyContinue
    $script:LegacyReportDir = $null
}

# Follow-ups the installer cannot safely do itself, printed together at the end
# of the install: the legacy instruction blocks (a person removes them with the
# printed token) and a Codex config that points at an uninstalled desktop app.
function Show-InstallFollowUps {
    param([string]$RepoRoot)
    if (@($script:LegacyReportLines).Count -gt 0) {
        Write-CenteredBanner -Text "LEGACY INSTRUCTIONS"
        $script:LegacyReportLines | ForEach-Object { Write-Host $_ }
    }
    $py = Resolve-PythonExecutable
    $helper = Join-Path $RepoRoot "scripts\lib\installer\codex_stale_paths.py"
    if ($py -and (Test-Path $helper)) {
        $savedErrorPref = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        $notice = & $py -B $helper 2>$null
        $ErrorActionPreference = $savedErrorPref
        foreach ($line in @($notice)) { if ("$line") { Write-Item -Message "$line" -Color "Yellow" } }
    }
}

# Validate consent tokens before anything is installed.
$script:LegacyConsents = @()
foreach ($legacyToken in @($RemoveLegacyInstructions)) {
    if ([string]::IsNullOrEmpty($legacyToken)) { continue }
    if ($legacyToken -cnotmatch '\A[0-9a-fA-F]{64}\z') {
        Write-Host "-RemoveLegacyInstructions requires the 64-hex consent token from an install report" -ForegroundColor Red
        exit 2
    }
    $script:LegacyConsents += $legacyToken
}
$script:LegacyReportDir = $null
$script:LegacyReportLines = @()

Write-NexusBanner
Invoke-LegacyInstallMigration
# Idempotent cleanup -- safe to run every install. Catches the case where the
# user already migrated ~/.devai-hub/ in an earlier run (before this cleanup
# existed) but still has devai-hub.claude-usage-monitor installed in VS Code.
Remove-LegacyVSCodeExtensions
Show-WelcomeBanner

# Install the shared runtime before platform adapters audit reporting delivery.
Install-ReportingRuntime -RepoRoot $repoRoot
Install-PythonDependencies -RepoRoot $repoRoot

# Scope is resolved from -Workspace (no interactive scope/platform prompt).
# Default = global install across all platforms.
$scopeLabel = "Global"
if (-not [string]::IsNullOrWhiteSpace($Workspace)) {
    $scopeLabel = "Workspace"
    $workspaceTarget = $Workspace
    if (-not (Test-Path $workspaceTarget)) {
        Write-Host "Workspace path not found: $workspaceTarget" -ForegroundColor Red
        exit 2
    }
    $script:LegacyReportDir = New-LegacyReportDir
    Install-Workspace -RepoRoot $repoRoot -TargetPath $workspaceTarget
    Write-LegacyReport -RepoRoot $repoRoot
}
else {
    $script:LegacyReportDir = New-LegacyReportDir
    Install-Global -RepoRoot $repoRoot
    Write-LegacyReport -RepoRoot $repoRoot
}

# CROSS-PLATFORM TOOLS: for a global install this header (plus the skill-discovery
# and git-hook subsections) was already opened inside Install-Global; a workspace
# install skips those global-only tools, so open the header here so the report
# templates below still render under a section rather than orphaned.
if ($scopeLabel -eq "Workspace") { Write-CenteredBanner -Text "CROSS-PLATFORM TOOLS" }

# Bundled report-generator templates + scripts are user-scope and always install silently.
# Interactive custom-template import moved to /research report at use time (v0.9.7).
Install-Templates -RepoRoot $repoRoot

# Install the nexus-hub CLI launcher + version marker (v3.7.0 Phase 3).
Install-CliLauncher -RepoRoot $repoRoot

# Shared Git enforcement applies to every selected agent platform.
$attributionPython = $null
foreach ($candidate in @("python", "py", "python3")) {
    if (Get-Command $candidate -ErrorAction SilentlyContinue) { $attributionPython = $candidate; break }
}
if (-not $attributionPython) { Write-Error "Attribution setup failed: Python 3 is required. Install it and rerun Nexus-Hub."; exit 1 }
$attributionHelper = Join-Path $env:USERPROFILE ".nexus-hub\scripts\nexus_git_attribution.py"
$attributionArgs = @($attributionHelper, "install")
if ($attributionPython -eq "py") { $attributionArgs = @("-3") + $attributionArgs }
if ($scopeLabel -eq "Workspace") { $attributionArgs += "--workspace"; Push-Location -LiteralPath $workspaceTarget }
try { & $attributionPython @attributionArgs; $attributionExit = $LASTEXITCODE }
finally { if ($scopeLabel -eq "Workspace") { Pop-Location } }
if ($attributionExit -ne 0) { Write-Error "Attribution setup failed; installation is incomplete."; exit 1 }

# --- INSTALL VERIFICATION (with project seeding folded in) ---
# Post-install per-platform verification (v3.11.0 Phase 7.4): report PASS /
# NEEDS-ACTION per detected platform against its real read-path (advisory).
Write-CenteredBanner -Text "INSTALL VERIFICATION"
$verifyRunner = Join-Path $repoRoot "scripts\lib\integrations\runner.py"
$pyVerify = $null
foreach ($c in @("python", "py", "python3")) { if (Get-Command $c -ErrorAction SilentlyContinue) { $pyVerify = $c; break } }
if ($pyVerify -and (Test-Path $verifyRunner)) {
    $verifyArgs = @($verifyRunner, "verify", "--target", (Get-Location).Path)
    if ($script:PlatformsExplicit) { $verifyArgs += @("--integrations", $Platforms) }
    if ($pyVerify -eq "py") { $verifyArgs = @("-3") + $verifyArgs }
    & $pyVerify @verifyArgs 2>$null
}

# Project seeding (v3.11.0 Phase 7.3): seed the current repo on a global install
# run from inside it, ship the opt-in on-open hook, and surface `nexus-hub init`
# for other projects. Folded under INSTALL VERIFICATION as the project-scoped
# follow-up to any NEEDS-ACTION hints above.
Install-ProjectAutoseed -RepoRoot $repoRoot -ScopeLabel $scopeLabel

# Resolve any managed-file conflicts collected during an interactive install
# (single end-of-run prompt). No-op on the non-interactive / -Yes / -Force path.
Resolve-Conflicts

# Clean up temp files created for deferred writes (e.g. the Copilot body).
foreach ($tf in $script:TempFiles) {
    if ($tf -and (Test-Path $tf)) { Remove-Item $tf -Force -ErrorAction SilentlyContinue }
}

Show-InstallFollowUps -RepoRoot $repoRoot

Write-Host ""
Write-Host "✓ Nexus-Hub v$script:NexusHubVersion installed ($scopeLabel scope)." -ForegroundColor Green
Write-Host ""
Write-Host "Restart any running AI assistant sessions (Claude Code, Cursor, Gemini CLI, Codex, Copilot, OpenCode) so they pick up the new settings, hooks, skills, and rules." -ForegroundColor Yellow

}
finally {
    # v3.16.1: remove the filtered-selection staging tree; v4.13.11 (AR-10) moved
    # it into this finally block so every exit path runs it, not only normal
    # completion. Without it the stage leaked a full copy of the selected skills
    # into %TEMP%. A `Register-EngineEvent PowerShell.Exiting` handler was
    # rejected earlier because engine-event actions run in a separate scope where
    # the `$script:` stage path is not reliably visible; a finally block runs in
    # this scope, and Windows PowerShell 5.1 runs it on `exit` (proven by
    # tests/installer/test_installer_stage_cleanup.py).
    Remove-SelectionStage
}

Show-FarewellBanner
# Pause is itself a prompt -- skip it on the non-interactive / -Yes / -Force /
# piped path so a no-prompt install never blocks (v3.7.0 / Phase 2).
if (-not $script:AssumeYes) { Pause }
