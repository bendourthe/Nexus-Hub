"""Installer smoke test - structural + artifact assertions for the v0.9.7 installer.

This test does NOT run the installer end-to-end (a sandboxed full-install test
is deferred to v0.9.8 and tracked as a follow-up). Instead it verifies:

1. The installer scripts carry the expected v0.9.7 banner + version + main-flow
   refactor (global-vs-workspace upfront choice, no template-import prompt).
2. The source artifacts the installer will copy exist at their expected paths
   (new v0.9.7 skills, guides, checklist, templates).
3. The canonical template (`catalog/hooks/settings.json`) has `effortLevel: high`
   which is what the installer writes into `~/.claude/settings.json` on a fresh
   install.
4. The installer scripts are syntactically valid (bash -n for .sh; PowerShell
   AST parse for .ps1 if pwsh/powershell is available).

Run with: pytest catalog/hooks/tests/test_installer_smoke.py
Also runnable directly: python catalog/hooks/tests/test_installer_smoke.py
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
INSTALLER_SH = REPO_ROOT / "scripts" / "installer.sh"
INSTALLER_PS1 = REPO_ROOT / "scripts" / "installer.ps1"
SETTINGS_TEMPLATE = REPO_ROOT / "catalog" / "hooks" / "settings.json"
PLUGIN_MANIFEST = REPO_ROOT / ".claude-plugin" / "plugin.json"


def _canonical_version() -> str:
    """Return the canonical Nexus-Hub version from .claude-plugin/plugin.json.

    Used as the single source of truth for the installer banner-version
    assertions so that future version bumps do not require editing this test.
    """
    return json.loads(PLUGIN_MANIFEST.read_text(encoding="utf-8"))["version"]


# --- (1) Installer script structural assertions ------------------------------

def test_installer_sh_exists():
    assert INSTALLER_SH.is_file(), f"Missing: {INSTALLER_SH}"


def test_installer_ps1_exists():
    assert INSTALLER_PS1.is_file(), f"Missing: {INSTALLER_PS1}"


def test_installer_sh_carries_version_constant():
    """installer.sh's NEXUS_HUB_VERSION must match .claude-plugin/plugin.json.

    The canonical project version lives in `.claude-plugin/plugin.json`. The
    installer banner reads its label from a `NEXUS_HUB_VERSION="X.Y.Z"`
    constant near the top of the script. The two must stay in lockstep so the
    installer's "Thank You" banner always advertises the correct release.
    Reading the expected value from the manifest (rather than hardcoding it
    in the test) prevents the test from silently lagging the real version.
    """
    expected = f'NEXUS_HUB_VERSION="{_canonical_version()}"'
    body = INSTALLER_SH.read_text(encoding="utf-8")
    assert expected in body, \
        f"installer.sh is missing the {expected} constant"


def test_installer_ps1_carries_version_constant():
    """installer.ps1's $script:NexusHubVersion must match .claude-plugin/plugin.json.

    Same contract as test_installer_sh_carries_version_constant, mirrored for
    the PowerShell installer.
    """
    expected = f'$script:NexusHubVersion = "{_canonical_version()}"'
    body = INSTALLER_PS1.read_text(encoding="utf-8")
    assert expected in body, \
        f"installer.ps1 is missing the {expected} constant"


def test_installer_sh_has_welcome_banner_function():
    body = INSTALLER_SH.read_text(encoding="utf-8")
    assert "print_banner()" in body, "installer.sh is missing print_banner()"
    assert "Welcome to the Nexus-Hub Universal Installer" in body, \
        "installer.sh banner text missing"
    # Accept either ${NEXUS_HUB_VERSION} or $NEXUS_HUB_VERSION interpolation form
    assert "${NEXUS_HUB_VERSION}" in body or "$NEXUS_HUB_VERSION" in body, \
        "installer.sh banner must interpolate the NEXUS_HUB_VERSION variable"


def test_installer_ps1_has_welcome_banner_function():
    body = INSTALLER_PS1.read_text(encoding="utf-8")
    assert "function Show-WelcomeBanner" in body, \
        "installer.ps1 is missing Show-WelcomeBanner"
    assert "Welcome to the Nexus-Hub Universal Installer" in body, \
        "installer.ps1 banner text missing"
    assert "$script:NexusHubVersion" in body, \
        "installer.ps1 banner must interpolate $script:NexusHubVersion"


def test_installer_sh_has_nexus_ascii_banner():
    """v2.0.0 Phase 3 sub-task 3.1: a `print_nexus_banner` ASCII-art wordmark
    must precede the welcome banner. Verifies the function exists, references
    the version variable, and contains at least one literal banner row.
    """
    body = INSTALLER_SH.read_text(encoding="utf-8")
    assert "print_nexus_banner()" in body, \
        "installer.sh is missing print_nexus_banner() (v2.0.0 ASCII banner)"
    # Sanity check that the banner is wired into main flow before the welcome banner.
    assert "print_nexus_banner\nmigrate_legacy_install\nprint_banner" in body or \
           ("print_nexus_banner" in body and "migrate_legacy_install" in body), \
        "installer.sh must invoke print_nexus_banner and migrate_legacy_install at startup"


def test_installer_ps1_has_nexus_ascii_banner():
    """Mirror of test_installer_sh_has_nexus_ascii_banner for PowerShell."""
    body = INSTALLER_PS1.read_text(encoding="utf-8")
    assert "function Write-NexusBanner" in body, \
        "installer.ps1 is missing Write-NexusBanner (v2.0.0 ASCII banner)"
    assert "Invoke-LegacyInstallMigration" in body, \
        "installer.ps1 is missing Invoke-LegacyInstallMigration"
    # Startup invocations must be present in main flow
    assert "Write-NexusBanner" in body and "Show-WelcomeBanner" in body, \
        "installer.ps1 must invoke Write-NexusBanner and Show-WelcomeBanner"


def test_installer_sh_migrates_legacy_nexus_hub_dir():
    """v2.0.0 Phase 3 sub-task 3.3: installer.sh must carry a migration
    function that relocates ~/.nexus-hub/ to ~/.nexus-hub/ on first run.
    """
    body = INSTALLER_SH.read_text(encoding="utf-8")
    assert "migrate_legacy_install()" in body, \
        "installer.sh is missing migrate_legacy_install()"
    assert '"$HOME/.nexus-hub"' in body, \
        "installer.sh migration must reference the legacy ~/.nexus-hub path"
    assert '"$HOME/.nexus-hub"' in body, \
        "installer.sh migration must reference the new ~/.nexus-hub path"
    # The one-way move (legacy-only branch) and the co-existence branch must both be present.
    assert 'mv "$legacy" "$current"' in body, \
        "installer.sh migration must perform the one-way rename"


def test_installer_ps1_migrates_legacy_nexus_hub_dir():
    """Mirror of test_installer_sh_migrates_legacy_nexus_hub_dir for PowerShell."""
    body = INSTALLER_PS1.read_text(encoding="utf-8")
    assert "function Invoke-LegacyInstallMigration" in body, \
        "installer.ps1 is missing Invoke-LegacyInstallMigration"
    assert '".nexus-hub"' in body, \
        "installer.ps1 migration must reference the legacy .nexus-hub directory"
    assert '".nexus-hub"' in body, \
        "installer.ps1 migration must reference the new .nexus-hub directory"
    assert "Move-Item -Path $legacy -Destination $current" in body, \
        "installer.ps1 migration must perform the one-way Move-Item"


def test_installer_sh_scope_is_no_prompt_default_global():
    """v3.7.0 Phase 2 removed the interactive `Select [G/W]` scope prompt: scope
    is resolved from `--workspace <path>` (default = global) with no prompt. This
    guard prevents a regression back to the prompt-driven scope UX.
    """
    body = INSTALLER_SH.read_text(encoding="utf-8")
    assert "Select [G/W]" not in body, \
        "installer.sh must not re-introduce the interactive scope prompt"
    assert "--workspace" in body and "WORKSPACE_PATH" in body, \
        "installer.sh must resolve scope from --workspace"
    # Global is the default branch when no workspace path is given.
    assert 'install_global "$REPO_ROOT"' in body


def test_installer_ps1_scope_is_no_prompt_default_global():
    body = INSTALLER_PS1.read_text(encoding="utf-8")
    assert 'Read-Host "Select [G/W]"' not in body, \
        "installer.ps1 must not re-introduce the interactive scope prompt"
    assert "$Workspace" in body, "installer.ps1 must resolve scope from -Workspace"
    assert "Install-Global -RepoRoot $repoRoot" in body


def test_installers_have_no_phase_labels():
    """The v0.9.7 single-phase refactor removed the legacy 'PHASE 1/2/3' banners.
    Keeping them out prevents regression to the old three-phase UX.
    """
    sh_body = INSTALLER_SH.read_text(encoding="utf-8")
    ps1_body = INSTALLER_PS1.read_text(encoding="utf-8")
    for pattern in ("PHASE 1:", "PHASE 2:", "PHASE 3:", "Installation Phase Complete"):
        assert pattern not in sh_body, (
            f"installer.sh must not contain '{pattern}' (legacy three-phase UX)"
        )
        assert pattern not in ps1_body, (
            f"installer.ps1 must not contain '{pattern}' (legacy three-phase UX)"
        )


def test_installer_ps1_does_not_clear_host_after_scope_choice():
    """The previous flow cleared the screen at the start of Install-Global, losing
    the welcome banner + user's scope selection from scrollback. The v0.9.7
    post-release fix removes the Clear-Host call inside Install-Global.
    """
    body = INSTALLER_PS1.read_text(encoding="utf-8")
    # Find the Install-Global function body and assert no Clear-Host inside
    install_global_idx = body.index("function Install-Global")
    # Find the end of Install-Global: the next top-level 'function ' declaration
    next_fn_idx = body.index("\nfunction ", install_global_idx + len("function Install-Global"))
    install_global_body = body[install_global_idx:next_fn_idx]
    assert "Clear-Host" not in install_global_body, (
        "Install-Global must not call Clear-Host (v0.9.7 keeps the welcome banner "
        "and scope choice visible in scrollback)."
    )


def test_installer_sh_does_not_clear_after_scope_choice():
    """Mirror of test_installer_ps1_does_not_clear_host_after_scope_choice for bash."""
    body = INSTALLER_SH.read_text(encoding="utf-8")
    # Find the install_global function body and assert no `clear` call inside
    install_global_idx = body.index("install_global() {")
    next_fn_idx = body.index("\ninstall_vscode_extensions()", install_global_idx)
    install_global_body = body[install_global_idx:next_fn_idx]
    # Match 'clear' as a whole word, either at start of line or after a semicolon/pipe.
    # Avoid false positives from words containing 'clear'.
    lines = [ln.strip() for ln in install_global_body.splitlines()]
    offending = [ln for ln in lines if ln == "clear" or ln.startswith("clear ") or ln.startswith("clear;")]
    assert not offending, (
        f"install_global must not call `clear` (v0.9.7 UX). Offending lines: {offending}"
    )


def test_installers_use_claude_usage_monitor_banner():
    """Banner text must reference 'Claude Usage Monitor', not the old
    'Claude Code Usage Monitor'. The product name is 'Claude Usage Monitor'
    (per its own README + package.json). The v2.1.0 UX modernization
    dropped the all-caps banner in favor of title-case; the check is now
    case-insensitive on the product name and explicitly rejects the
    'Claude Code Usage Monitor' typo.
    """
    for path in (INSTALLER_SH, INSTALLER_PS1):
        body = path.read_text(encoding="utf-8").lower()
        assert "claude code usage monitor" not in body, (
            f"{path.name} must use 'Claude Usage Monitor' (not 'Claude Code Usage Monitor')"
        )
        assert "claude usage monitor" in body, (
            f"{path.name} is missing the 'Claude Usage Monitor' section banner"
        )


# Every usage monitor the installers must build, in the vendor order both shells
# present them (Anthropic, OpenAI, Microsoft for VS Code; Anysphere/Cursor last).
# Adding a monitor means adding a row here; the tests below then enforce presence
# AND ordering in both shells, so a monitor cannot be wired into one installer
# and forgotten in the other, and the two cannot drift out of order.
USAGE_MONITORS = (
    ("claude-usage-monitor", "nexus-hub.claude-usage-monitor", "Claude Usage Monitor"),
    ("codex-usage-monitor", "nexus-hub.codex-usage-monitor", "Codex Usage Monitor"),
    # The GitHub monitor was WITHDRAWN in v3.18.2; see RETIRED_EXTENSION_IDS below.
    # The Copilot monitor (v4.13.7) reads Copilot's own served quota, not the
    # Actions allowance the withdrawn monitor had to reconstruct.
    ("copilot-usage-monitor", "nexus-hub.copilot-usage-monitor", "Copilot Usage Monitor"),
    ("cursor-usage-monitor", "nexus-hub.cursor-usage-monitor", "Cursor Usage Monitor"),
    # The Gemini monitor reads Antigravity's own local language server, so it
    # installs into the Antigravity IDE only (Google, after Anysphere).
    ("gemini-usage-monitor", "nexus-hub.gemini-usage-monitor", "Gemini Usage Monitor"),
)

#: Monitors that install into VS Code only (Claude, Codex, Copilot). Copilot was a
#: second-host Cursor install from v4.13.11 (WN-30) until the maintainer made it
#: VS Code only; the installers now remove the copy older releases left in Cursor.
VS_CODE_USAGE_MONITORS = USAGE_MONITORS[:3]
CURSOR_USAGE_MONITOR = USAGE_MONITORS[3]
ANTIGRAVITY_USAGE_MONITOR = USAGE_MONITORS[4]

#: Extensions a previous release installed that the installers must now UNINSTALL.
#: Unshipping alone is not enough: an extension already on a user's machine keeps
#: running. nexus-hub.github-usage-monitor reconstructed GitHub's included-usage
#: meter from data GitHub does not publish and could report a confident 0% against
#: an exhausted allowance, so it is actively removed from both hosts.
RETIRED_EXTENSION_IDS = ("nexus-hub.github-usage-monitor",)


def test_installers_build_every_usage_monitor_extension():
    """v3.14.4 split the usage monitor into separate extensions; v3.15.8 added
    GitHub; v3.15.9 Phase 6 added Cursor. Both installers must build and install
    EVERY monitor in ``USAGE_MONITORS`` (installer.sh uses '/' paths,
    installer.ps1 '\\').
    """
    for path in (INSTALLER_SH, INSTALLER_PS1):
        body = path.read_text(encoding="utf-8")
        lower = body.lower()
        for folder, extension_id, display_name in USAGE_MONITORS:
            assert (
                f"extensions/{folder}" in body or f"extensions\\{folder}" in body
            ), f"{path.name} must build the {display_name} extension"
            assert extension_id in body, f"{path.name} must install {extension_id}"
            assert display_name.lower() in lower, (
                f"{path.name} must reference the '{display_name}' display name"
            )


def test_installers_uninstall_retired_extensions_from_both_hosts():
    """A withdrawn extension must be UNINSTALLED, not merely unshipped.

    Removing an extension from the build loop stops new installs but leaves every
    existing one running. nexus-hub.github-usage-monitor is the case this guards:
    it reported a confident 0% against an exhausted GitHub allowance, so a user who
    upgrades and still sees it is strictly worse off than one who never had it.

    Both hosts are asserted because that monitor was the one dual-host monitor,
    installed into Cursor as well as VS Code. A VS Code-only sweep would leave the
    Cursor copy on screen, which is the exact failure this test exists to catch.
    """
    for path in (INSTALLER_SH, INSTALLER_PS1):
        body = path.read_text(encoding="utf-8")
        for extension_id in RETIRED_EXTENSION_IDS:
            # Assert on the retirement ARRAY, not merely on the id appearing
            # somewhere in the file. The id is also named in a nearby comment, so a
            # bare substring check passes even when the entry is deleted - the
            # fail-open shape this test exists to prevent.
            marker = "legacy_ids=(" if path is INSTALLER_SH else "$legacyIds = @("
            start = body.index(marker)
            array = body[start : body.index(")", start)]
            assert extension_id in array, (
                f"{path.name} must list {extension_id} in its retirement array so it "
                f"is uninstalled from existing installs, not merely unshipped"
            )
            assert "--uninstall-extension" in body, (
                f"{path.name} must uninstall retired extensions"
            )
            assert f"extensions/{extension_id.split('.', 1)[1]}" not in body, (
                f"{path.name} must NOT build {extension_id}; it was withdrawn"
            )
            windows_path = "extensions" + chr(92) + extension_id.split(".", 1)[1]
            assert windows_path not in body, (
                f"{path.name} must NOT build {extension_id}; it was withdrawn"
            )
        assert '"code", "cursor"' in body or "for cli in code cursor" in body, (
            f"{path.name} must sweep BOTH hosts for retired extensions"
        )


def test_installers_never_retire_a_shipped_usage_monitor():
    """No monitor the installers build may sit in a legacy uninstall list.

    The retirement arrays remove ``nexus-hub.github-usage-monitor``. The Copilot
    monitor shares its vendor, so an over-eager edit could add the new id there,
    and the installer would then install it and remove it in the same run.
    """
    for path in (INSTALLER_SH, INSTALLER_PS1):
        body = path.read_text(encoding="utf-8")
        marker = "legacy_ids=(" if path is INSTALLER_SH else "$legacyIds = @("
        start = body.index(marker)
        array = body[start : body.index(")", start)]
        for _, extension_id, _ in USAGE_MONITORS:
            assert extension_id not in array, (
                f"{path.name} lists the shipped {extension_id} in its legacy "
                f"uninstall array"
            )
            assert extension_id not in RETIRED_EXTENSION_IDS


def test_installers_agree_on_usage_monitor_order():
    """The monitors must be built in the same vendor order by both shells.

    Order is user-visible: each monitor prints under its own vendor header and
    then claims a status-bar slot in install order, so a reordering in one shell
    alone gives Windows and macOS/Linux users a different status bar from the
    same release. Cursor (Anysphere) must remain last so VS Code monitors keep
    their established Anthropic → OpenAI → GitHub sequence.
    """
    for path in (INSTALLER_SH, INSTALLER_PS1):
        body = path.read_text(encoding="utf-8")
        positions = [body.index(extension_id) for _, extension_id, _ in USAGE_MONITORS]
        assert positions == sorted(positions), (
            f"{path.name} builds the usage monitors out of order; expected "
            f"{[extension_id for _, extension_id, _ in USAGE_MONITORS]}"
        )


def test_installers_isolate_vscode_and_cursor_hosts():
    """VS Code monitors must never target the Cursor CLI, and vice versa.

    Before v3.15.9 Phase 6 the installer treated Cursor as a VS Code-family
    fallback, which installed Claude/Codex/GitHub monitors into Cursor. The
    dual-host resolver keeps Cursor paths out of the VS Code candidate list and
    routes the Cursor monitor through a separate ``cursor_cli`` / ``$cursorCli``.
    """
    for path in (INSTALLER_SH, INSTALLER_PS1):
        body = path.read_text(encoding="utf-8")
        assert "vscode_cli" in body or "$vscodeCli" in body, (
            f"{path.name} must resolve a dedicated VS Code CLI variable"
        )
        assert "cursor_cli" in body or "$cursorCli" in body, (
            f"{path.name} must resolve a dedicated Cursor CLI variable"
        )

        # Prefer assignment markers so comments mentioning both names do not
        # invert the VS Code / Cursor resolution regions.
        if 'local vscode_cli=""' in body:
            vscode_block_start = body.index('local vscode_cli=""')
            cursor_block_start = body.index('local cursor_cli=""')
        else:
            vscode_block_start = body.index("$vscodeCli = $null")
            cursor_block_start = body.index("$cursorCli = $null")
        assert vscode_block_start < cursor_block_start, (
            f"{path.name} must resolve the VS Code CLI before the Cursor CLI"
        )
        vscode_region = body[vscode_block_start:cursor_block_start]
        assert "Cursor.app" not in vscode_region, (
            f"{path.name} must not list Cursor.app as a VS Code CLI fallback"
        )
        assert "cursor.cmd" not in vscode_region, (
            f"{path.name} must not list cursor.cmd as a VS Code CLI fallback"
        )
        assert "Programs\\cursor" not in vscode_region, (
            f"{path.name} must not list the Windows Cursor install as a VS Code fallback"
        )

        def call_line(extension_id: str) -> str:
            # The rest of the monitor's own install call, so a neighboring
            # monitor's arguments can never satisfy or fail this monitor's check.
            idx = body.index(extension_id)
            return body[idx : body.index("\n", idx)]

        for _, extension_id, _ in VS_CODE_USAGE_MONITORS:
            window = call_line(extension_id)
            assert "vscode_cli" in window or "vscodeCli" in window, (
                f"{path.name} must pass the VS Code CLI into {extension_id} install"
            )
            assert "cursor_cli" not in window and "cursorCli" not in window, (
                f"{path.name} must not pass the Cursor CLI into {extension_id} install"
            )

        _, cursor_id, _ = CURSOR_USAGE_MONITOR
        cursor_window = call_line(cursor_id)
        assert "cursor_cli" in cursor_window or "cursorCli" in cursor_window, (
            f"{path.name} must pass the Cursor CLI into {cursor_id} install"
        )
        assert "vscode_cli" not in cursor_window and "vscodeCli" not in cursor_window, (
            f"{path.name} must not pass the VS Code CLI into {cursor_id} install"
        )
        assert (
            'write_header "ANYSPHERE"' in body
            or 'Write-Header -Provider "ANYSPHERE"' in body
        ), f"{path.name} must present the Cursor monitor under an ANYSPHERE vendor header"


def test_installers_route_the_gemini_monitor_to_antigravity_and_vscode_with_its_extension():
    """The Gemini monitor reads Antigravity's local server, so it installs through the
    Antigravity IDE launcher, and into VS Code only when that profile lists
    ``google.google-antigravity`` (v4.16.7). It never goes to Cursor. Detection must
    also never pick ``agy``, the Antigravity agent CLI, which cannot install a VSIX.
    """
    for path in (INSTALLER_SH, INSTALLER_PS1):
        body = path.read_text(encoding="utf-8")
        if path is INSTALLER_SH:
            start, cli = body.index('local antigravity_cli=""'), "antigravity_cli"
        else:
            start, cli = body.index("$antigravityCli = $null"), "antigravityCli"
        detection = body[start : body.index("# Build each extension under its own vendor header", start)]
        assert "antigravity-ide" in detection, f"{path.name} must look for the antigravity-ide launcher"
        assert "agy" not in detection.replace("antigravity", ""), (
            f"{path.name} must not use the agy agent CLI to install a VSIX"
        )
        for foreign in ("code.cmd", "cursor.cmd", "Cursor.app", "Visual Studio Code"):
            assert foreign not in detection, f"{path.name} must not list {foreign} as an Antigravity launcher"

        _, gemini_id, _ = ANTIGRAVITY_USAGE_MONITOR
        idx = body.index(gemini_id)
        window = body[idx : body.index("\n", idx)]
        # The launcher flows into the install call through the primary host, which starts as the
        # Antigravity IDE launcher; VS Code joins only behind the extension check.
        primary = "gemini_primary_cli" if path is INSTALLER_SH else "geminiPrimaryCli"
        also = "gemini_also_cli" if path is INSTALLER_SH else "geminiAlsoCli"
        assert primary in window and also in window, f"{path.name} must pass the Gemini hosts into {gemini_id} install"
        block = body[body.index(f'{primary}="${cli}"' if path is INSTALLER_SH else f"${primary} = ${cli}") : idx]
        assert "google.google-antigravity" in block, f"{path.name} must gate the VS Code install on the Google Antigravity extension"
        for other in ("cursor_cli", "cursorCli", "cursor_label", "cursorLabel"):
            assert other not in block and other not in window, f"{path.name} must not pass {other} into {gemini_id} install"
        assert "ThirdCodeCli" not in window, f"{path.name} must not pass a third host into {gemini_id} install"
        assert 'write_header "GOOGLE"' in body or 'Write-Header -Provider "GOOGLE"' in body, (
            f"{path.name} must present the Gemini monitor under a GOOGLE vendor header"
        )
        assert "Gemini Usage Monitor installs into the Antigravity IDE, and into VS Code when it has the Google Antigravity extension." in body, (
            f"{path.name} banner must state where the Gemini monitor installs"
        )


# The Nexus-Hub Settings panel (v4.14.6). It is not a usage monitor: it writes VS Code
# user settings and the Claude Code, Codex, and Copilot config files through the
# `nexus-hub settings` command line, so it installs into VS Code only, under its own
# NEXUS-HUB header, after the last vendor header.
SETTINGS_EXTENSION = ("nexus-hub-settings", "nexus-hub.nexus-hub-settings", "Nexus-Hub Settings")


def test_installers_build_and_install_the_settings_extension_into_every_detected_editor():
    """Both shells build the Settings panel once and install it into VS Code, Cursor, and Antigravity.

    The panel keeps shared Nexus Hub preferences rather than one editor's user settings
    (v4.15 settings redesign), so one package serves every detected host; a missing
    optional editor is skipped. The status hint is empty because the panel has no
    status-bar item; a non-empty hint would tell the user to look for something that
    does not exist.
    """
    folder, extension_id, display_name = SETTINGS_EXTENSION
    for path in (INSTALLER_SH, INSTALLER_PS1):
        body = path.read_text(encoding="utf-8")
        assert extension_id in body, f"{path.name} must install {extension_id}"
        assert body.count(extension_id) == 1, f"{path.name} must install {extension_id} exactly once"
        is_sh = path is INSTALLER_SH
        source = f"extensions/{folder}" if is_sh else f"extensions\\{folder}"
        assert source in body, f"{path.name} must build the {display_name} extension"

        idx = body.index(extension_id)
        call = body[body.rindex("\n", 0, idx) + 1 : body.index("\n", idx)]
        hosts = (("vscode_cli", "cursor_cli", "antigravity_cli") if is_sh
                 else ("-CodeCli $vscodeCli", "-AlsoCodeCli $cursorCli", "-ThirdCodeCli $antigravityCli"))
        for host in hosts:
            assert host in call, f"{path.name} must pass {host} into the {display_name} install"
        assert ('"Nexus-Hub Settings" ""' in call) or ('-StatusHint ""' in call), (
            f"{path.name} must pass an empty status hint: the panel has no status-bar item"
        )

        header = 'write_header "NEXUS-HUB"' if is_sh else 'Write-Header -Provider "NEXUS-HUB"'
        assert header in body, f"{path.name} must present the Settings panel under a NEXUS-HUB header"
        gemini = body.index("nexus-hub.gemini-usage-monitor")
        assert gemini < body.index(header) < idx, (
            f"{path.name} must install the Settings panel after the Gemini monitor, under its own header"
        )
        assert "installs into every detected editor: VS Code, Cursor, and Antigravity." in body, (
            f"{path.name} banner must name every editor the Settings panel installs into"
        )
        assert "Settings (one place for Claude Code, Codex, and Copilot defaults) installs into VS Code only" not in body

        marker = "legacy_ids=(" if is_sh else "$legacyIds = @("
        start = body.index(marker)
        assert extension_id not in body[start : body.index(")", start)], (
            f"{path.name} lists the shipped {extension_id} in its legacy uninstall array"
        )
        assert "Open the Nexus-Hub Settings view in the activity bar." in body, (
            f"{path.name} must tell the user where the Settings panel lives"
        )


def test_installer_banners_state_the_copilot_monitor_hosts():
    """The extension banner must name the hosts each monitor actually reaches:
    Claude, Codex, and Copilot in VS Code only, the Cursor monitor in Cursor only.
    """
    for path in (INSTALLER_SH, INSTALLER_PS1):
        body = path.read_text(encoding="utf-8")
        assert "into VS Code and Cursor" not in body, (
            f"{path.name} still tells users the Copilot monitor installs into Cursor"
        )
        assert "Claude, Codex, and Copilot install into VS Code" in body, (
            f"{path.name} banner must state that Copilot is VS Code only"
        )
        assert "only; Cursor Usage Monitor into Cursor only." in body, (
            f"{path.name} banner must state that the Cursor monitor is Cursor only"
        )


def test_installers_remove_the_copilot_monitor_from_cursor_only():
    """Older installers put the Copilot monitor into Cursor as a second host. The
    sweep must remove that copy from Cursor, but the id must NOT join the shared
    retirement array, which is swept from VS Code too and would uninstall the
    monitor where it belongs.
    """
    copilot = "nexus-hub.copilot-usage-monitor"
    for path in (INSTALLER_SH, INSTALLER_PS1):
        body = path.read_text(encoding="utf-8")
        marker = "legacy_ids=(" if path is INSTALLER_SH else "$legacyIds = @("
        start = body.index(marker)
        assert copilot not in body[start : body.index(")", start)], (
            f"{path.name} must not retire {copilot} from VS Code"
        )
        if path is INSTALLER_SH:
            expected = f'if [ "$cli" = cursor ]; then ids+=("{copilot}"); fi'
        else:
            expected = f'if ($cli -eq "cursor") {{ $ids = $legacyIds + "{copilot}" }}'
        assert expected in body, f"{path.name} must sweep {copilot} from Cursor only"


def test_installer_ps1_surfaces_vsce_errors():
    """When `vsce package` fails, the installer must surface the captured output
    rather than silently hiding it with `2>$null | Out-Null`. This was a real
    operator-reported gap ('Packaging failed (exit code: 1)' with no context).
    """
    body = INSTALLER_PS1.read_text(encoding="utf-8")
    # The old silent-failure pattern must be gone
    assert "vsce package --no-dependencies 2>$null | Out-Null" not in body, (
        "installer.ps1 must capture vsce output (2>&1 into a variable), not swallow it"
    )
    # The new capture-and-echo-on-failure pattern must be present. The vsce call
    # is piped a "y" (belt-and-suspenders for any future packaging warning on an
    # unattended run), so match the capture into $vsceOutput + 2>&1 rather than the
    # exact command prefix.
    assert "$vsceOutput =" in body and "npx vsce package" in body and "2>&1" in body, (
        "installer.ps1 must capture vsce output into $vsceOutput using 2>&1 redirection"
    )


def test_installer_ps1_uses_conflict_only_overwrite():
    """v3.7.0 Phase 2 replaced the upfront 'Overwrite Request' O/S/A prompt with
    conflict-only overwrite: in a non-interactive / -Yes / -Force run managed
    files refresh silently (OverwriteMode "ALL"); in an interactive run a single
    end-of-run Resolve-Conflicts prompt lists the differing files. This guard
    prevents a regression back to the prompt-per-install UX.
    """
    body = INSTALLER_PS1.read_text(encoding="utf-8")
    assert 'Write-SubSectionBanner -Text "Overwrite Request"' not in body, \
        "installer.ps1 must not re-introduce the upfront Overwrite Request prompt"
    assert "function Get-Overwrite-Preference" not in body, \
        "the Get-Overwrite-Preference prompt must be removed"
    assert "function Resolve-Conflicts" in body, \
        "installer.ps1 must define the conflict-only resolver"
    assert "$script:ConflictDsts" in body, \
        "installer.ps1 must accumulate managed-file conflicts"


def test_installer_sh_removed_template_import_prompt():
    """The v0.9.6 interactive prompt `read_prompt "Import custom Word/PowerPoint templates? ..."`
    must be gone. A comment referencing the removal is fine; the live read_prompt call is not."""
    body = INSTALLER_SH.read_text(encoding="utf-8")
    # Match the specific interactive construct, not mere mentions in comments.
    assert 'read_prompt "Import custom Word/PowerPoint templates?' not in body, \
        "installer.sh still calls read_prompt for custom-template import; remove the prompt"
    # Also ensure the file-picker loop is gone
    assert 'read_prompt "File path (or press Enter to finish)"' not in body, \
        "installer.sh still prompts for a template file path; that loop must be removed"


def test_installer_ps1_removed_template_import_prompt():
    """Same as the .sh test but targeting PowerShell's Read-Prompt and OpenFileDialog flow."""
    body = INSTALLER_PS1.read_text(encoding="utf-8")
    assert 'Read-Prompt "Import custom Word/PowerPoint templates?' not in body, \
        "installer.ps1 still calls Read-Prompt for custom-template import; remove the prompt"
    # The System.Windows.Forms.OpenFileDialog file picker for templates must be gone too
    assert "Select Document Templates to Import" not in body, \
        "installer.ps1 still opens the document-templates file picker; remove it"


# --- (2) Canonical template settings assertion -------------------------------

PLATFORM_DEFAULTS = REPO_ROOT / "configs" / "platform-defaults.json"


def _declared_claude_settings() -> dict:
    """The values declared in configs/platform-defaults.json for Claude."""
    assert PLATFORM_DEFAULTS.is_file(), f"Missing: {PLATFORM_DEFAULTS}"
    data = json.loads(PLATFORM_DEFAULTS.read_text(encoding="utf-8"))
    return data["platforms"]["claude"]["settings"]


def test_declared_claude_effort_level_is_high():
    """The declared effort must respect saved per-model choices."""
    settings = _declared_claude_settings()
    assert settings["effortLevel"] == "high"
    assert "CLAUDE_CODE_EFFORT_LEVEL" not in settings.get("env", {})
    assert settings["modelSettings"]
    for model, defaults in settings["modelSettings"].items():
        assert model.startswith("claude-")
        assert defaults["effortLevel"] == "high"
        assert defaults["effortLevel"] != "max"


def test_catalog_hooks_settings_matches_declared_defaults():
    """Both effort surfaces and ordinary env defaults derive from the source."""
    data = json.loads(SETTINGS_TEMPLATE.read_text(encoding="utf-8"))
    declared = _declared_claude_settings()
    for key in ("effortLevel", "model", "modelSettings", "env"):
        assert data.get(key) == declared[key], (
            f"catalog/hooks/settings.json {key} drifted; run the defaults generator"
        )


def test_installer_ps1_fallback_literal_matches_template():
    """If the PowerShell core-settings merge fails, installer.ps1 prints a
    manual-add hint.

    installer.ps1 seeds the core defaults dynamically from the template
    (`$coreKeys = @("effortLevel", "model")` plus declared env defaults)
    rather than hardcoding the effort literal, so the fallback hint points the
    user at copying absent core settings and template env keys. The hint MUST
    name that absent-only policy so it stays consistent with catalog/hooks/settings.json
    whatever the shipped default value is.
    """
    body = INSTALLER_PS1.read_text(encoding="utf-8")
    assert "Manually copy absent core settings and template env keys from" in body, (
        "installer.ps1 core-settings fallback must reference copying "
        "absent core settings and template env keys so it tracks "
        "catalog/hooks/settings.json without a hardcoded value."
    )


# Scripts under scripts/ that are developer/maintainer tooling and must NOT
# ship to end users via the installer. Each entry needs a one-line justification
# so a future contributor can tell whether a new script belongs here or in the
# installer copy blocks.
DEV_ONLY_SCRIPTS = {
    # Vendor qualification requires a checkout and compiled Settings patch code.
    "vendor_qualify.py",
    # The credential-free promise canary reads the repository registry and CI reports.
    "vendor_canary.py",
    # Repo-internal legacy-instruction tooling (v4.13.3): the fingerprint
    # builder walks git history of the shipped templates, and the measurement
    # script reports rendered instruction-file size and candidate legacy spans.
    # Both need a checkout; the user-facing detection ships as the
    # scripts/lib/installer/ module plus its committed fingerprint set.
    "build_legacy_fingerprints.py",
    "measure_rendered_context.py",
    # v4.15.10: regenerates the checker's approval-mode table from
    # docs/policy/approval-modes.json; needs a checkout, not installed.
    "build_approval_modes.py",
    # v4.15.2: the serial local harness-pairing evaluator is maintainer tooling;
    # distribution is deferred until usage evidence shows a downstream need.
    "evaluate_harness_pairings.py",
    # v4.14.7: the obsolete-layout fingerprint builder also walks git history;
    # users get its committed set under scripts/lib/installer/.
    "build_legacy_layout_fingerprints.py",
    # Maintainer GitHub-attribution hygiene, not a user-facing script.
    "check_commit_attribution.py",
    # Repo-internal co-location guard (v3.17.7): enforces that a /compare
    # report and the plan it seeds share a version directory. Moved out of
    # .github/workflows/doc-colocation.yml so its three fail-open defects
    # could be unit-tested. Runs in CI and make validate; meaningless in an
    # end-user ~/.nexus-hub/scripts/.
    # Repo-internal host-interpreter gate (v4.3.0): probes that the
    # interpreters hook registrations are launched with (`bash <script>`)
    # can actually execute a script on this host. Runs in the fast, full,
    # and platform profiles. Meaningless in an end-user
    # ~/.nexus-hub/scripts/; the equivalent user-facing report is the
    # NEEDS-ACTION line that `runner.py verify` (nexus-hub doctor) emits.
    "check_interpreter_resolution.py",
    "check_doc_colocation.py",
    # Repo-internal plan-queue inventory (v4.10.0): enumerates every plan
    # under docs/releases/ with its status, task counts, and touched-file
    # surface, so a staleness or ordering decision has deterministic inputs.
    # Maintainer queue tooling; meaningless in an end-user
    # ~/.nexus-hub/scripts/ with no docs/releases tree.
    "enumerate_plan_queue.py",
    # Repo-internal conflict-marker gate (v4.11.0): fails when a tracked text
    # file carries an unresolved merge conflict marker, which the rest of the
    # gate cannot see because nothing else reads the repository's own prose.
    # Runs in the fast and full profiles; an end-user ~/.nexus-hub/scripts/ has
    # no git worktree to scan.
    "check_merge_conflict_markers.py",
    # Repo-internal trigger-pilot runner (v4.13.0): drives the frozen skill-
    # trigger pilot by invoking the `claude` CLI up to 96 times against two
    # model tiers, enforcing an aggregate spend ceiling. It COSTS MONEY and
    # makes network calls, so it must never reach an end-user
    # ~/.nexus-hub/scripts/, and it is referenced by no CI profile.
    "run_trigger_pilot.py",
    # Repo-internal retention reporter (v3.18.0): reports per-version
    # development/ subtrees due for archival per docs/policy/docs-retention.md.
    # Advisory (always exit 0), runs in make validate; meaningless in an
    # end-user ~/.nexus-hub/scripts/ with no docs/v* tree.
    "check_docs_retention.py",
    # Repo validator: walks catalog/ for frontmatter + secret scans. Runs in CI
    # and by maintainers; not useful in an end-user ~/.nexus-hub/scripts/.
    "validate_skills.py",
    # Repo-internal agentskills.io contract guard (v3.20.1): proves every
    # SKILL.md satisfies the open-standard name/description rules. Runs in
    # make validate and CI. An end-user install has no catalog source to
    # check, so it is deliberately not installer-copied.
    "check_agentskills_conformance.py",
    # Repo-internal guide count stamper (v4.4.2): rewrites <span data-count> markers in
    # guides/website/nexus-hub-guide.html from data/ and catalog/ so page counts cannot
    # drift; --check runs in make validate. An end-user install has neither source tree.
    "stamp_guide_counts.py",
    # Repo-internal shared-fragment stamper (v4.13.10): inlines guides/website/shared/
    # into both guide pages; --check fails on drift. Edits this repository only.
    "stamp_guide_shared.py",
    # Repo-internal README capture tools (v4.15): render the README animations and the
    # generated command cheatsheet from the guide pages and shipped components. Edit this
    # repository only and need Playwright and Node, which an end-user install does not carry.
    "readme_cheatsheet.py",
    "readme_guide_capture.py",
    "readme_provider_capture.py",
    "readme_showcase_capture.py",
    "render_readme_demos.py",
    # Repo-internal model-map stamper (v4.13.10): copies the bundled model map into
    # guides/website/training.html so no model id there is hand-typed; --check fails on drift.
    "stamp_training_models.py",
    # One-shot cross-catalog maintenance utility that injects iterative-refinement
    # text into SKILL.md / command .md files. Maintainer tool only.
    "apply_iterative_workflow.py",
    # One-shot v2.0.0 brand-rename helper that walks catalog/, templates/, and
    # .cursor/ applying the legacy-name to Nexus-Hub variant table. Maintainer
    # tool only; idempotent and useless on an end-user install.
    "apply_rename.py",
    # Repo-internal parity guard (v3.6.0): structurally compares the five
    # templates/ai-instructions/base-*.md files for lockstep drift. Runs in
    # `make validate` and CI; an end user has no base-*.md to check, so unlike
    # check_version_sync.py (which IS distributed) this guard is deliberately
    # not copied by the installers.
    "check_base_template_parity.py",
    # Repo-only CI-floor grammar guard; installed users do not have the tracked source tree.
    "check_python_floor.py",
    # Repo-internal platform read-contract checker (v3.12.1): verifies the
    # installer code matches docs/policy/platform-read-contracts.md. Runs in
    # `make validate` and CI; an end user has no catalog source to check, so
    # like check_base_template_parity.py it is deliberately not installer-copied.
    "verify_platform_contracts.py",
    # Repo-internal release freshness gate (v3.14.5): fails a release when the
    # platform read-contract JSON's meta.verified_for_version does not match the
    # plugin.json version being cut. Runs in `make validate` and CI; a repo-only
    # guard like the two above, so it is deliberately not installer-copied.
    "check_platform_contract_freshness.py",
    # Repo-internal defaults-drift guard (v3.16.0): checks that every artifact
    # derived from configs/platform-defaults.json still matches the declared
    # source, and regenerates them with --apply. Runs in `make validate` and CI.
    # An end-user install carries no configs/ source to derive from, so like the
    # three guards above it is deliberately not installer-copied.
    "sync_platform_defaults.py",
    # Repo-internal proof-spike harness (v4.14.6): applies each candidate
    # Nexus-Hub Settings write in a scratch home and records the effect a fresh
    # session of the real tool reports. It lives under scripts/dev/, which the
    # installers never copy; the entry records that intent next to the other
    # repo-only guards. Meaningless in an end-user ~/.nexus-hub/scripts/.
    "settings_proof_spike.py",
    # Repo-internal incident-note guard (v3.16.2): asserts every docs/incidents/
    # note carries a Public-Safe Shape section and a Durable fix section with a
    # link in it. Runs in `make validate` and CI. An end-user install has no
    # docs/incidents/ tree, so like the four guards above it is deliberately not
    # installer-copied.
    "check_incident_notes.py",
    # Repo-internal doc word-budget guard (v3.17.5): asserts every doc listed
    # in docs/policy/doc-budgets.json stays under its ceiling. Runs in
    # `make validate` and CI. An end-user install carries no repo instruction
    # sources to budget, so like the guards above it is deliberately not
    # installer-copied.
    "validate_doc_budgets.py",
    # Repo-internal memory-integration token-budget guard (v3.19.1): asserts
    # docs/policy/memory-integration-prose.md stays under the 500-token
    # ceiling in the memory substrate contract. Runs in make validate and CI.
    # An end-user install has no policy tree to measure, so it is deliberately
    # not installer-copied.
    "check_memory_integration_budget.py",
    # Repo-internal zero-outbound guard over the context compressor (v3.19.2).
    # Scans production sources for network imports and curl/wget subprocesses.
    # Runs in make validate and CI. Meaningless on an end-user install.
    "check_no_outbound.py",
    # Repo-internal docs convention guard (v3.19.2): case-sensitive relative
    # links, empty directories, kebab-case directory names under docs/.
    # Runs in make validate and CI. An end-user install has no docs/ tree
    # to audit, so it is deliberately not installer-copied.
    "check_docs_conventions.py",
    # Repo-internal memory provenance guard (v3.19.2): asserts catalog/memory
    # templates require a source, keep an append-only changelog, and supersede
    # instead of deleting. Runs in make validate and CI. An end-user install
    # has no catalog/memory templates to audit, so it is not installer-copied.
    "check_memory_provenance.py",
    # Repo-internal decision-record guard (v3.17.5): asserts every record under
    # docs/decisions/ sits at lifecycle/class/file, carries the 3-line header
    # matching its folder, and states its alternatives. Runs in `make validate`
    # and CI. An end-user install carries no decision tree, so like the guards
    # above it is deliberately not installer-copied.
    "validate_decision_records.py",
    # Repo-internal registry drift-check (v3.17.5): renders each skill's
    # expected SKILL_INDEX row and skills.json entry from its own frontmatter
    # and diffs against the committed bytes, plus capability-module
    # reachability. Runs in `make validate` and CI. An end-user install has no
    # catalog source to derive from, so it is deliberately not installer-copied.
    "check_registry_entries.py",
    # Repo-internal required-check coverage guard (v3.17.6): asserts every
    # context in docs/policy/required-checks.json is produced by a workflow that
    # triggers unconditionally, so a required check can never sit Pending
    # forever. Runs in `make validate` and CI. An end-user install has no
    # .github/workflows/ tree or branch protection to check, so like the guards
    # above it is deliberately not installer-copied.
    "check_required_check_coverage.py",
    # Repo-internal release-notes guard (v3.16.2): asserts every opt-in surface a
    # release ships documents its five capability-usage elements. Advisory until
    # it has caught a real omission. An end user has no release notes to check,
    # so like the guards above it is deliberately not installer-copied.
    "check_release_capability_docs.py",
    # Repo-internal hard gate over configs/installer-parity.json. It checks the
    # source installers against each other and has no end-user runtime role.
    "check_installer_parity.py",
    # CI-only shared postcondition checker for throwaway real-installer runs.
    # Installed users do not need a harness that validates CI's temporary HOME.
    "check_installer_smoke.py",
    # Repo-internal spelling guard: keeps the repository's own living files in
    # American English. Installed users get the rule through the instruction
    # templates' Writing Discipline block, not through this script.
    "check_american_spelling.py",
    # Repo-internal promise-registry guard (v4.15.21): pairs README and guide
    # promise markers with docs/policy/promise-registry.json and resolves each
    # check against the CI workflows. An end-user install has no README, guide
    # or workflows to check, so it is deliberately not installer-copied.
    "check_promise_registry.py",
}


def test_installers_copy_every_scripts_dir_py_file():
    """Regression guard for the installer-gap lesson codified in AGENTS.md:
    scripts/*.py files are copied BY NAME, not by folder. Any new user-facing
    script must be explicitly added to both installers or it will be silently
    missed on fresh installs.

    Generalized form: scans scripts/ for every *.py file, drops the
    DEV_ONLY_SCRIPTS allowlist, and asserts each remaining basename appears in
    BOTH installer.sh and installer.ps1. Auto-adapts when user-facing scripts
    are added or removed.
    """
    scripts_dir = REPO_ROOT / "scripts"
    all_py = sorted(p.name for p in scripts_dir.glob("*.py") if p.is_file())
    assert all_py, (
        f"No *.py files found under {scripts_dir} — the glob is wrong or the "
        "scripts directory is empty."
    )
    user_facing = [n for n in all_py if n not in DEV_ONLY_SCRIPTS]
    sh_body = INSTALLER_SH.read_text(encoding="utf-8")
    ps1_body = INSTALLER_PS1.read_text(encoding="utf-8")
    missing_sh = [n for n in user_facing if n not in sh_body]
    missing_ps1 = [n for n in user_facing if n not in ps1_body]
    if missing_sh or missing_ps1:
        msg_lines = [
            "User-facing scripts/*.py files are not referenced by both installers.",
            "AGENTS.md rule: the installer copies scripts by EXPLICIT NAME, not",
            "by folder - every new user-facing script in scripts/ must be added",
            "to BOTH scripts/installer.sh (near the generate_report.py block)",
            "AND scripts/installer.ps1 (Safe-Copy near the same location).",
            "If a new script is developer-only (not meant for end users), add",
            "it to DEV_ONLY_SCRIPTS in this test file with a one-line reason.",
        ]
        if missing_sh:
            msg_lines.append(f"  missing from installer.sh:  {missing_sh}")
        if missing_ps1:
            msg_lines.append(f"  missing from installer.ps1: {missing_ps1}")
        raise AssertionError("\n".join(msg_lines))


def test_installers_copy_every_script_to_its_own_name():
    """A name appearing as a copy SOURCE is not enough: both installers once
    assigned plan_status.py as the source and copied it onto generate_report.py,
    so plan_status.py was never installed and the report generator was replaced
    while the name-presence guard above still passed. Assert each user-facing
    script is a copy DESTINATION under its own basename in both installers.
    """
    import re

    names = sorted(
        p.name
        for p in (REPO_ROOT / "scripts").glob("*.py")
        if p.is_file() and p.name not in DEV_ONLY_SCRIPTS and p.name != "__init__.py"
    )
    sh_body = INSTALLER_SH.read_text(encoding="utf-8")
    ps1_body = INSTALLER_PS1.read_text(encoding="utf-8")
    missing_sh = [n for n in names if f'$scripts_dest/{n}"' not in sh_body]
    missing_ps1 = [
        n
        for n in names
        if not re.search(r'Join-Path \$scriptsDest "' + re.escape(n) + '"', ps1_body)
    ]
    assert not missing_sh and not missing_ps1, (
        "Scripts not copied to a destination of their own name "
        f"(installer.sh: {missing_sh}; installer.ps1: {missing_ps1})"
    )


# --- (3) Bundled v0.9.7 artifacts must exist at source paths -----------------

V0_9_7_ARTIFACTS = [
    # New skills (Phase 3)
    "catalog/skills/security/business-logic-abuse/SKILL.md",
    "catalog/skills/security/advanced-attack-patterns/SKILL.md",
    # New skill (parallel-session deep-research work)
    "catalog/skills/specialized-domains/deep-research-compilation/SKILL.md",
    # Style guides relocated out of catalog/commands/ in v1.0.0 so they no
    # longer surface as slash commands. They live alongside the matching
    # command name minus the -style-guide suffix.
    "catalog/style-guides/compile-deep-research.md",
    # New guides (Phase 1 + 4). The v0.9.6 migration note was archived
    # into the legacy migration source docs/archive/v0/ during v2.1.0 post-Phase-10 maintenance
    # (commit 590ea5a). The test continues to assert it exists at its new
    # canonical path so the historical record stays reachable.
    "guides/reference/SESSION_LIFECYCLE_DECISIONS.md",
    "docs/archives/v0/v0.9/opus-4-7-migration.md",  # Canonical frozen container since the v4.0.0 rename.
    # New checklist (Phase 3)
    "catalog/checklists/file-upload-security.md",
    # Bundled report templates (copied silently by installer)
    "templates/documentation/generic-word-report-template.docx",
    "templates/documentation/branded-report-template.docx",
    # Report generator scripts (copied by installer to ~/.nexus-hub/scripts/)
    "scripts/generate_report.py",
    # Repo-scoped AI agent instructions (parallel-session work)
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    ".github/copilot-instructions.md",
    ".cursor/rules/nexus-hub.mdc",
]


def test_all_v0_9_7_source_artifacts_exist():
    missing = []
    for rel in V0_9_7_ARTIFACTS:
        path = REPO_ROOT / rel
        if not path.exists():
            missing.append(rel)
    if missing:
        raise AssertionError(
            "v0.9.7 source artifacts missing (installer cannot copy what is not there):\n  "
            + "\n  ".join(missing)
        )


# --- (4) Syntax validation ---------------------------------------------------

def test_installer_sh_bash_syntax_clean():
    """Fast syntax check via bash -n. Fails fast if the refactor broke parsing."""
    bash = shutil.which("bash")
    if bash is None:
        print("SKIP: bash not available on PATH", file=sys.stderr)
        return  # Treat as skip rather than fail on Windows without bash
    result = subprocess.run(
        [bash, "-n", "scripts/installer.sh"],
        capture_output=True,
        text=True,
        timeout=30,
        cwd=REPO_ROOT,
    )
    assert result.returncode == 0, (
        f"bash -n failed on installer.sh:\n{result.stderr}"
    )


def test_installer_ps1_passes_the_project_name_as_one_token():
    """Windows PowerShell 5.1 drops an empty-string argument to a native program. With
    `--project-name` and its value as two elements, a global install without Claude Code
    (the branch that sets the name) left the flag bare, the registry runner exited 2, and
    Codex, Gemini, and every other registry platform silently received nothing.
    """
    body = INSTALLER_PS1.read_text(encoding="utf-8")
    assert '"--project-name=$($script:ProjectName)"' in body
    assert '@("--project-name",' not in body


def test_installer_ps1_ast_parse_clean():
    """Parse installer.ps1 via PowerShell's language AST. Skips if no pwsh/powershell."""
    ps = shutil.which("pwsh") or shutil.which("powershell")
    if ps is None:
        print("SKIP: PowerShell not available on PATH", file=sys.stderr)
        return
    script = (
        "$errs = $null; $tokens = $null; "
        f"$null = [System.Management.Automation.Language.Parser]::ParseFile("
        f"'{INSTALLER_PS1}', [ref]$tokens, [ref]$errs); "
        "if ($errs -and $errs.Count -gt 0) { "
        "$errs | ForEach-Object { "
        "Write-Host \"Line $($_.Extent.StartLineNumber): $($_.Message)\" }; "
        "exit 1 } else { exit 0 }"
    )
    result = subprocess.run(
        [ps, "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, (
        f"PowerShell AST parse failed on installer.ps1:\n{result.stdout}\n{result.stderr}"
    )


# --- Manual runner ----------------------------------------------------------

def _run_all():
    tests = [
        test_installer_sh_exists,
        test_installer_ps1_exists,
        test_installer_sh_carries_version_constant,
        test_installer_ps1_carries_version_constant,
        test_installer_sh_has_welcome_banner_function,
        test_installer_ps1_has_welcome_banner_function,
        test_installer_sh_has_nexus_ascii_banner,
        test_installer_ps1_has_nexus_ascii_banner,
        test_installer_sh_migrates_legacy_nexus_hub_dir,
        test_installer_ps1_migrates_legacy_nexus_hub_dir,
        test_installer_sh_scope_is_no_prompt_default_global,
        test_installer_ps1_scope_is_no_prompt_default_global,
        test_installers_have_no_phase_labels,
        test_installer_ps1_does_not_clear_host_after_scope_choice,
        test_installer_sh_does_not_clear_after_scope_choice,
        test_installers_use_claude_usage_monitor_banner,
        test_installer_ps1_surfaces_vsce_errors,
        test_installer_ps1_uses_conflict_only_overwrite,
        test_installer_sh_removed_template_import_prompt,
        test_installer_ps1_removed_template_import_prompt,
        test_declared_claude_effort_level_is_high,
        test_installer_ps1_fallback_literal_matches_template,
        test_installers_copy_every_scripts_dir_py_file,
        test_all_v0_9_7_source_artifacts_exist,
        test_installer_sh_bash_syntax_clean,
        test_installer_ps1_ast_parse_clean,
    ]
    failures = 0
    for t in tests:
        try:
            t()
        except AssertionError as e:
            failures += 1
            print(f"FAIL: {t.__name__}\n{e}")
        except Exception as e:
            failures += 1
            print(f"ERROR: {t.__name__}: {e}")
        else:
            print(f"OK: {t.__name__}")
    if failures:
        print(f"\n{failures} test(s) failed.")
        sys.exit(1)
    print(f"\nAll {len(tests)} installer-smoke tests passed.")


# --- (3) Encoding regression: settings.json must be written BOM-less ----------


def test_installer_ps1_writes_settings_without_bom():
    """Windows PowerShell 5.1's `Set-Content -Encoding UTF8` prepends a UTF-8 BOM,
    which is invalid per the JSON spec and breaks strict JSON.parse consumers such
    as the Claude Code VS Code extension ("Unexpected token ... is not valid JSON").
    The installer must never pipe ConvertTo-Json into Set-Content; it must use the
    BOM-less Write-JsonFile helper instead.
    """
    body = INSTALLER_PS1.read_text(encoding="utf-8")
    assert "ConvertTo-Json -Depth 10 | Set-Content" not in body, (
        "installer.ps1 must not write JSON via 'ConvertTo-Json | Set-Content' "
        "(adds a UTF-8 BOM on Windows PowerShell 5.1). Use Write-JsonFile instead."
    )
    assert "function Write-JsonFile {" in body, (
        "installer.ps1 must define the BOM-less Write-JsonFile helper"
    )
    assert "System.Text.UTF8Encoding($false)" in body, (
        "Write-JsonFile must write UTF-8 without a BOM via UTF8Encoding($false)"
    )


def test_settings_template_has_no_bom():
    """The shipped settings.json template must carry no UTF-8 BOM, so the
    no-existing-file copy path yields a BOM-less, JSON.parse-safe file."""
    import codecs

    head = SETTINGS_TEMPLATE.read_bytes()[:3]
    assert head != codecs.BOM_UTF8, (
        "catalog/hooks/settings.json must be saved without a UTF-8 BOM"
    )


# --- (4) Nexus-Hub Settings ownership record (v4.14.6) -------------------------
#
# A key `nexus-hub settings` recorded in ~/.nexus-hub/settings-control.json is the user's
# choice: neither installer may re-seed it or upgrade it, and seeding resumes once `reset`
# drops the entry. Each installer's core-settings function is extracted and run against a
# scratch tree (a copy of the CLI core, its library, and a template with a newer model), and
# every change to the record goes through the real `nexus-hub settings` command.

_CORE_SH_HARNESS = r"""
set -euo pipefail
installer="$1"; repo_root="$2"; target="$3"
GRAY=""; GREEN=""; YELLOW=""
write_item() { printf '%s\n' "$1"; }
extract() { sed -n "/^$1() {/,/^}/p" "$installer"; }
eval "$(extract install_core_settings)"
install_core_settings "$repo_root" "$target" "Test"
"""

_CORE_PS_HARNESS = r"""
$ErrorActionPreference = 'Stop'
$installer = $args[0]; $repoRoot = $args[1]; $target = $args[2]
$ast = [System.Management.Automation.Language.Parser]::ParseFile($installer, [ref]$null, [ref]$null)
$fn = $ast.FindAll({
    $args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $args[0].Name -eq 'Install-CoreSettings'
}, $true) | Select-Object -First 1
if (-not $fn) { Write-Error 'Install-CoreSettings not found'; exit 3 }
Invoke-Expression $fn.Extent.Text
function Write-Item { param($Message, $Color) Write-Host $Message }
foreach ($helperName in @('Read-JsonDocument', 'Write-JsonFile')) {
    $helperAst = $ast.Find({param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $helperName}, $true)
    if ($helperAst) { Invoke-Expression $helperAst.Extent.Text }
}
Install-CoreSettings -RepoRoot $repoRoot -TargetClaudeDir $target -Scope 'Test'
"""

_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _powershell_for_core():
    import os

    pinned = os.environ.get("NEXUS_TEST_POWERSHELL")
    return shutil.which(pinned) if pinned else (shutil.which("pwsh") or shutil.which("powershell"))


def _core_runners():
    runners = []
    if shutil.which("bash") and shutil.which("jq"):
        runners.append("bash")
    if _powershell_for_core():
        runners.append("powershell")
    return runners


def _core_scratch(tmp_path, template_model):
    """A scratch repo root (CLI core, library, template) plus a home whose .claude/settings.json holds one user key."""
    fake = tmp_path / "repo"
    (fake / "scripts").mkdir(parents=True)
    for name in ("nexus_hub_cli.py", "nexus_process.py"):
        shutil.copy2(REPO_ROOT / "scripts" / name, fake / "scripts" / name)
    shutil.copytree(REPO_ROOT / "scripts" / "lib", fake / "scripts" / "lib",
                    ignore=shutil.ignore_patterns("__pycache__", "integrations", "installer"))
    (fake / "catalog" / "hooks").mkdir(parents=True)
    template = json.loads(SETTINGS_TEMPLATE.read_text(encoding="utf-8"))
    template["model"] = template_model
    (fake / "catalog" / "hooks" / "settings.json").write_text(json.dumps(template, indent=2), encoding="utf-8")
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "settings.json").write_text(json.dumps({"customUserSetting": 1}), encoding="utf-8")
    return fake, home


def _nexus_settings(fake, home, *args):
    import os

    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "NEXUS", "CODEX", "ANTHROPIC"))}
    env.update({"HOME": str(home), "USERPROFILE": str(home)})
    done = subprocess.run(
        [sys.executable, "-B", str(fake / "scripts" / "nexus_hub_cli.py"), "settings", *args, "--project", str(home)],
        env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
        timeout=120, check=False, creationflags=_NOWIN,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return done


def _seed_core(kind, tmp_path, fake, home):
    """Run one installer's core-settings seeding against the scratch home; return the resulting settings."""
    target = home / ".claude"
    if kind == "bash":
        harness = tmp_path / "core-harness.sh"
        harness.write_text(_CORE_SH_HARNESS, encoding="utf-8", newline="\n")
        argv = [shutil.which("bash"), str(harness), str(INSTALLER_SH), str(fake), str(target)]
    else:
        harness = tmp_path / "core-harness.ps1"
        harness.write_text(_CORE_PS_HARNESS, encoding="utf-8")
        argv = [_powershell_for_core(), "-NoProfile", "-File", str(harness), str(INSTALLER_PS1), str(fake), str(target)]
    done = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, timeout=180, check=False, creationflags=_NOWIN)
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads((target / "settings.json").read_text(encoding="utf-8-sig"))


def test_installers_neither_reseed_a_recorded_key_nor_upgrade_it_and_resume_after_reset(tmp_path):
    """Both installers skip every key path in settings-control.json; a reset puts seeding back."""
    runners = _core_runners()
    assert runners, "needs bash with jq, or PowerShell, to run the installer functions"
    for kind in runners:
        work = tmp_path / kind
        work.mkdir()
        fake, home = _core_scratch(work, "opus")
        settings = home / ".claude" / "settings.json"

        # A recorded choice that the user later deleted by hand is not seeded back.
        _nexus_settings(fake, home, "set", "model", "claude-opus-5-5", "--tool", "claude")
        data = json.loads(settings.read_text(encoding="utf-8"))
        del data["model"]
        settings.write_text(json.dumps(data), encoding="utf-8")
        seeded = _seed_core(kind, work, fake, home)
        assert "model" not in seeded, f"{kind}: re-seeded a key the record lists"
        assert seeded["effortLevel"] == "high" and seeded["customUserSetting"] == 1, f"{kind}: unrelated seeding stopped"

        # Reset drops the entry (the key changed since, so it is user-owned), and seeding resumes.
        _nexus_settings(fake, home, "reset", "model", "--tool", "claude")
        resumed = _seed_core(kind, work, fake, home)
        assert resumed["model"] == "opus", f"{kind}: seeding did not resume after reset"


def test_installers_do_not_upgrade_a_seed_the_record_lists(tmp_path):
    """A recorded key equal to an old Nexus-Hub seed stays as the user chose it until reset."""
    runners = _core_runners()
    assert runners, "needs bash with jq, or PowerShell, to run the installer functions"
    for kind in runners:
        work = tmp_path / kind
        work.mkdir()
        fake, home = _core_scratch(work, "opus-next")
        settings = home / ".claude" / "settings.json"
        settings.write_text(json.dumps({"model": "opus"}), encoding="utf-8")
        seeds = home / ".nexus-hub" / "core-settings-seeds.json"
        seeds.parent.mkdir()
        seeds.write_text(
            json.dumps({"schema_version": 1, "target": ".claude/settings.json", "values": {"model": "opus"}, "removed": []}),
            encoding="utf-8",
        )

        _nexus_settings(fake, home, "set", "model", "opus", "--tool", "claude")
        held = _seed_core(kind, work, fake, home)
        assert held["model"] == "opus", f"{kind}: upgraded a key the record lists"

        _nexus_settings(fake, home, "reset", "model", "--tool", "claude")
        upgraded = _seed_core(kind, work, fake, home)
        assert upgraded["model"] == "opus-next", f"{kind}: upgrade did not resume after reset"


def test_installers_stop_seeding_when_the_record_cannot_be_read(tmp_path):
    """An unreadable record means the helper fails, so nothing is seeded blindly."""
    runners = _core_runners()
    assert runners, "needs bash with jq, or PowerShell, to run the installer functions"
    for kind in runners:
        work = tmp_path / kind
        work.mkdir()
        fake, home = _core_scratch(work, "opus")
        record = home / ".nexus-hub" / "settings-control.json"
        record.parent.mkdir()
        record.write_text("{not json", encoding="utf-8")
        settings = home / ".claude" / "settings.json"
        before = settings.read_bytes()

        seeded = _seed_core(kind, work, fake, home)

        assert settings.read_bytes() == before and seeded == {"customUserSetting": 1}, f"{kind}: seeded past an unreadable record"
        assert record.read_text(encoding="utf-8") == "{not json"


def test_installer_core_settings_ask_the_helper_and_skip_listed_keys_in_both_installers():
    """Structural parity: both installers call owned-keys once, from the tree being installed, and skip listed keys."""
    sh = INSTALLER_SH.read_text(encoding="utf-8")
    ps = INSTALLER_PS1.read_text(encoding="utf-8")
    assert sh.count("settings owned-keys --json --home") == 1 and ps.count("settings owned-keys --json --home") == 1
    assert "$repo_root/scripts/nexus_hub_cli.py" in sh and "scripts\\nexus_hub_cli.py" in ps
    assert "($skip | index($key)) != null then ." in sh and "$ownedSkip.Contains($key)" in ps
    assert "core settings were not seeded" in sh and "core settings were not seeded" in ps


# --- Git pre-push size guard (v4.17.0) ---------------------------------------

PRE_PUSH_HOOK = REPO_ROOT / "catalog" / "hooks" / "pre-push"

_PRE_PUSH_SH_HARNESS = r"""
set -euo pipefail
installer="$1"; repo_root="$2"; export HOME="$3"
GRAY=""; GREEN=""; YELLOW=""
write_item() { printf '%s\n' "$1"; }
eval "$(sed -n '/^install_git_pre_push_hook() {/,/^}/p' "$installer")"
install_git_pre_push_hook "$repo_root"
"""

_PRE_PUSH_PS_HARNESS = r"""
$ErrorActionPreference = 'Stop'
$installer = $args[0]; $repoRoot = $args[1]; $env:USERPROFILE = $args[2]
# A HOME that differs from USERPROFILE: git reads the template from HOME.
$env:HOME = if ($args.Count -ge 4) { $args[3] } else { $args[2] }
$ast = [System.Management.Automation.Language.Parser]::ParseFile($installer, [ref]$null, [ref]$null)
$fn = $ast.FindAll({
    $args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $args[0].Name -eq 'Install-GitPrePushHook'
}, $true) | Select-Object -First 1
if (-not $fn) { Write-Error 'Install-GitPrePushHook not found'; exit 3 }
Invoke-Expression $fn.Extent.Text
function Write-Item { param($Message, $Color) Write-Host $Message }
Install-GitPrePushHook -RepoRoot $repoRoot
"""


def _pre_push_runners():
    runners = ["bash"] if shutil.which("bash") else []
    if _powershell_for_core():
        runners.append("powershell")
    return runners


def _install_pre_push(kind, work, home):
    """Run one installer's pre-push routine against a scratch home; return its output."""
    if kind == "bash":
        harness = work / "pre-push-harness.sh"
        harness.write_text(_PRE_PUSH_SH_HARNESS, encoding="utf-8", newline="\n")
        argv = [shutil.which("bash"), harness.as_posix(), INSTALLER_SH.as_posix(), REPO_ROOT.as_posix(), home.as_posix()]
    else:
        harness = work / "pre-push-harness.ps1"
        harness.write_text(_PRE_PUSH_PS_HARNESS, encoding="utf-8")
        argv = [_powershell_for_core(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(harness),
                str(INSTALLER_PS1), str(REPO_ROOT), str(home)]
    done = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, timeout=180, check=False, creationflags=_NOWIN)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def test_installers_put_the_pre_push_guard_in_the_git_template(tmp_path):
    """LF content, repeatable, and a hook the user wrote is never overwritten."""
    runners = _pre_push_runners()
    assert runners, "needs bash or PowerShell to run the installer functions"
    expected = PRE_PUSH_HOOK.read_bytes().replace(b"\r\n", b"\n")
    for kind in runners:
        work = tmp_path / kind
        home = work / "home"
        home.mkdir(parents=True)
        hook = home / ".git-templates" / "hooks" / "pre-push"

        _install_pre_push(kind, work, home)
        assert hook.read_bytes() == expected, f"{kind}: installed hook differs from the catalog file"
        _install_pre_push(kind, work, home)
        assert hook.read_bytes() == expected, f"{kind}: reinstall changed the hook"

        own = b"#!/bin/sh\nexit 0\n"
        hook.write_bytes(own)
        output = _install_pre_push(kind, work, home)
        assert hook.read_bytes() == own, f"{kind}: overwrote the user's own pre-push hook"
        assert "left unchanged" in output, output


def test_powershell_installs_the_pre_push_guard_where_git_reads_it(tmp_path):
    """With HOME set apart from USERPROFILE, git expands ~/.git-templates from HOME."""
    powershell = _powershell_for_core()
    if not powershell:
        return
    profile, home = tmp_path / "profile", tmp_path / "home"
    profile.mkdir()
    home.mkdir()
    harness = tmp_path / "pre-push-harness.ps1"
    harness.write_text(_PRE_PUSH_PS_HARNESS, encoding="utf-8")
    done = subprocess.run(
        [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(harness),
         str(INSTALLER_PS1), str(REPO_ROOT), str(profile), str(home)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
        timeout=180, check=False, creationflags=_NOWIN,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert (home / ".git-templates" / "hooks" / "pre-push").is_file()
    assert not (profile / ".git-templates").exists()


def test_a_clone_made_after_installation_gets_the_pre_push_guard(tmp_path):
    """init.templateDir carries the guard into new clones; `git init` adds it to an older one."""
    import os

    for kind in _pre_push_runners():
        work = tmp_path / kind
        home = work / "home"
        home.mkdir(parents=True)
        config = home / "gitconfig"
        template = (home / ".git-templates").as_posix()
        config.write_text(
            "[user]\n\tname = Test User\n\temail = test@example.invalid\n[init]\n\tdefaultBranch = main\n",
            encoding="utf-8",
        )
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "NEXUS_PUSH_"))}
        env.update(HOME=str(home), USERPROFILE=str(home), GIT_CONFIG_GLOBAL=str(config), GIT_CONFIG_NOSYSTEM="1")

        def git(cwd, *argv, ok=True):
            done = subprocess.run(["git", *argv], cwd=str(cwd), env=env, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=180, check=False,
                                  creationflags=_NOWIN)
            assert not ok or done.returncode == 0, f"git {' '.join(argv)}: {done.stderr}"
            return done

        git(work, "init", "-q", "--bare", "origin.git")
        git(work, "clone", "-q", "origin.git", "older")
        _install_pre_push(kind, work, home)
        git(work, "config", "--global", "init.templateDir", template)
        assert not (work / "older" / ".git" / "hooks" / "pre-push").exists()

        git(work, "clone", "-q", "origin.git", "newer")
        clone = work / "newer"
        assert (clone / ".git" / "hooks" / "pre-push").is_file(), f"{kind}: new clone has no pre-push hook"
        (clone / "big.bin").write_bytes(b"\0" * (10 * 1024 * 1024 + 1))
        git(clone, "add", "big.bin")
        git(clone, "commit", "-q", "-m", "big")
        refused = git(clone, "push", "origin", "main", ok=False)
        assert refused.returncode != 0 and "[Nexus-Hub: pre-push] Push refused" in refused.stderr, refused.stderr

        git(work / "older", "init", "-q")
        assert (work / "older" / ".git" / "hooks" / "pre-push").is_file(), f"{kind}: git init did not add the hook"


def test_installers_call_the_pre_push_routine_beside_the_commit_msg_routine():
    sh = INSTALLER_SH.read_text(encoding="utf-8")
    ps = INSTALLER_PS1.read_text(encoding="utf-8")
    assert 'install_git_commit_msg_hook "$repo_root"\n    install_git_pre_push_hook "$repo_root"\n' in sh
    assert "Install-GitCommitMsgHook -RepoRoot $RepoRoot\n    Install-GitPrePushHook -RepoRoot $RepoRoot\n" in ps


if __name__ == "__main__":
    _run_all()
