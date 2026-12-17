"""Cursor integration.

Cursor (2.4+) reads a broad surface set (verified 2026-07-20, v3.15.0 Phase 1.2;
see docs/policy/platform-read-contracts.md and the parity_verification_v3_15_0
block in the sibling .json):

  - **Rules**: project ``.cursor/rules/<name>.mdc`` (Markdown + YAML frontmatter)
    plus ``AGENTS.md`` at repo root as the canonical instruction file.
  - **Commands**: the exact legacy ``.cursor/commands`` and
    ``~/.cursor/commands`` directories are retained as compatibility writes, but
    current official documentation no longer proves either discovery path. Both
    are UNVERIFIED and must not be release evidence. Every command is also emitted
    through Cursor's verified command-as-skill path under ``skills/<name>/SKILL.md``.
  - **Skills**: folder-per-skill ``SKILL.md``, discovered one level deep, at
    ``~/.cursor/skills/<name>/`` (global) and ``.cursor/skills/<name>/`` (project).
    Cursor ALSO reads the shared ``~/.agents/skills`` and ``~/.claude/skills``
    aliases, but this integration writes ONLY Cursor's native ``skills`` dir: the
    shared ``~/.agents/skills`` is populated by the codex integration on a full
    install, and writing it here too would let ``uninstall --platforms cursor``
    delete codex's skills (both track the same paths). Native-only avoids that
    shared-path teardown conflict while a Cursor-only install still gets skills.
  - **Subagents**: ``~/.cursor/agents/<name>.md`` (global) and ``.cursor/agents/``
    (project) -- plain ``.md`` with YAML frontmatter, exactly the shape of the
    catalog's ``catalog/agents/*.md`` files (NOT ``.agent.md``).
  - **Hooks**: ``~/.cursor/hooks.json`` (global) and ``<project>/.cursor/hooks.json``
    (project), in Cursor's own schema (``{"version": 1, "hooks": {...}}``), with the
    hook scripts under ``.cursor/hooks/``. Gated on ``hooks_supported``.

Cursor's hook event model differs from Claude's and hooks receive a Cursor-shaped
stdin JSON. The four Settings guards use generic ``preToolUse`` events, and
``postToolUse`` records the edit-preservation ledger. Completion uses ``stop``.
The installer copies both shell siblings and registers the one native to the
installing host, so Windows never depends on Bash or WSL path translation.
"""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path


from ._catalog_adapters import (
    catalog_skill_names,
    commands_to_skills,
    flatten_skills,
)
from ._command_surface import mirror_command_surface
from ._hooks_common import (
    command_for as host_command_for,
)
from ._hooks_common import (
    is_windows_host,
    script_for_host,
    sibling_scripts,
)
from ._hooks_json_merge import merge_flat_hooks, prune_flat_hooks
from .base import (
    InstallContext,
    MarkdownIntegration,
    SkillsIntegration,
    YamlIntegration,
    long_path,
)
from .result import FileAction, WriteResult


class CursorIntegration(MarkdownIntegration, YamlIntegration, SkillsIntegration):
    key = "cursor"
    display_name = "Cursor"
    instruction_mode = "shared"
    config = {
        "global_dir": None,
        "workspace_dir": ".cursor",
        "instruction_file": "AGENTS.md",
        "instruction_template": "templates/ai-instructions/base-cursor.md",
        # Skills discovered one level deep (folder-per-skill SKILL.md), so flatten
        # the catalog's <category>/ layer and surface each command as a skill too.
        "skills_subdir": "skills",
        "flatten_skills_layout": True,
        # Subagents keep their prompts and metadata except Claude-only model aliases.
        "agents_subdir": "agents",
        # Project-scoped slash commands (in addition to the global ~/.cursor/commands/).
        "commands_subdir": "commands",
        "rules_subdir": "rules",
        # hooks.json + hooks/ script dir; gated on hooks_supported (v3.15.0).
        "hooks_subdir": "hooks",
        "hooks_supported": True,
    }

    # The native Cursor surface uses generic tool events and completion events.
    # Cursor separately imports the broader Claude-compatible hook set from
    # settings.json; the compatibility launcher normalizes those event responses.
    # `_notify_common.sh` is a MODULE, not a registered hook: notify-on-complete.sh
    # sources it from its own directory for label resolution and suppression, so
    # shipping the hook without it makes the hook exit silently on every run.
    _CURATED_HOOK_SCRIPTS = (
        "cursor-hook-compat.py",
        "git-guardrails.sh",
        "secret-scan.sh",
        "user-edit-guard.sh",
        "large-file-guard.sh",
        "_notify_common.sh",
        "notify-on-complete.sh",
        # v4.13.2: prompt capture (`beforeSubmitPrompt`). The completion gate's
        # `stop` registration was removed from the defaults (2026-10-28).
        "approval-capture.sh",
        "implementation-state.sh",
        # v4.15.25: the slide deck gate (beforeSubmitPrompt baseline, stop check).
        "deck-gate.sh",
        # v4.13.7: the usage-limit hand-off guard and the probe it imports.
        "usage-guard.py",
        "_usage_probe.py",
        # v4.16.3: the `/usage context` report and the transcript reader it uses.
        "_transcript_reader.py",
        "_context_report.py",
    )

    def _hook_registration(self, command_for) -> dict:
        """Return the Cursor hooks.json body (schema: version 1, hooks object).

        Settings guards self-filter their inputs on generic preToolUse; the
        dedicated shell registration is omitted to avoid running Git checks twice.
        postToolUse records reads and successful writes for edit preservation.

        `stop` carries the end-of-task completion notification (v3.15.10). Verified
        2026-08-04, and re-verified 2026-08-06 against cursor.com/docs/hooks (the
        docs moved there from cursor.com/docs/agent/hooks), which documents `stop` as
        "Handle agent completion".

        Only ONE of the two notification triggers ships here. Cursor's documented
        event set has no equivalent of Claude Code's `Notification` event, i.e. no
        event meaning "the agent is blocked on the human". `beforeShellExecution`
        can return an "ask" permission status, but it fires before EVERY shell
        command rather than only when input is genuinely required, so wiring a
        notifier there would recreate the per-turn storm this release removed.
        Approximating a trigger is worse than omitting it.

        `subagentStop` also exists in Cursor and is deliberately NOT wired: a
        sub-task milestone is not a reason to interrupt a human.

        `usage-guard` (v4.13.7) runs on `postToolUse` (answered with
        `additional_context`) and `stop` (answered with `followup_message`).
        `beforeSubmitPrompt` captures typed answers without injecting context;
        the first tool call after the prompt carries a new directive. This native
        registration is the only Cursor path: the guard is silent when Cursor runs
        it from an imported `.claude/hooks/` registration, so one event never
        injects the directive twice.
        """
        return {
            "version": 1,
            "hooks": {
                "preToolUse": [
                    {"command": command_for(script), "failClosed": True}
                    for script in ("git-guardrails.sh", "secret-scan.sh", "user-edit-guard.sh", "large-file-guard.sh")
                ] + [{"command": command_for("implementation-state.sh"), "timeout": 10}],
                "postToolUse": [
                    {"command": command_for("usage-guard.py"), "timeout": 10},
                    {"command": command_for("implementation-state.sh"), "timeout": 10},
                    {"command": command_for("user-edit-guard.sh")},
                ],
                "stop": [
                    {"command": command_for("usage-guard.py"), "timeout": 10},
                    {"command": command_for("implementation-state.sh"), "timeout": 10},
                    {"command": command_for("deck-gate.sh"), "timeout": 60},
                    {"command": command_for("notify-on-complete.sh")},
                ],
                "beforeSubmitPrompt": [
                    {"command": command_for("approval-capture.sh")},
                    {"command": command_for("usage-guard.py"), "timeout": 10},
                    {"command": command_for("deck-gate.sh"), "timeout": 15},
                ],
            },
        }

    # ----- install entry points -------------------------------------------

    def install_global(self, ctx: InstallContext) -> WriteResult:
        """Mirror the global Cursor surfaces from ``~/.cursor/``.

        The legacy global command mirror is retained for compatibility but is
        UNVERIFIED. Skills provide the verified command surface; agents and hooks
        land in their documented native directories.
        """
        result = super().install_global(ctx)  # instruction no-op (global_dir=None)
        cursor_root = (ctx.global_root / ".cursor").resolve()
        self._ensure_dir(cursor_root, ctx)
        result.files.extend(self._install_global_rules_plugin(cursor_root, ctx))
        commands_dir = cursor_root / self.config["commands_subdir"]
        self._ensure_dir(commands_dir, ctx)
        result.files.extend(
            mirror_command_surface(ctx, self.key, commands_dir, suffix=".md")
        )
        if not ctx.instruction_only:
            result.files.extend(self._mirror_catalog_surfaces(cursor_root, ctx, scope="global"))
            self._attribution_notice(result)
        return result

    def install_workspace(self, ctx: InstallContext) -> WriteResult:
        result = WriteResult()
        target_root = ctx.target_root.resolve()
        if not ctx.dry_run:
            target_root.mkdir(parents=True, exist_ok=True)
        # v4.15.2: the project-root AGENTS.md is the shared project block. The only
        # Cursor-specific line in the old template was the skills-folder pointer;
        # `.cursor/rules/nexus-hub.mdc` below still carries the Cursor template.
        shared = self.write_shared_agents(target_root, ctx)
        if shared is not None:
            result.files.append(shared)

        cursor_root = (target_root / self.config["workspace_dir"]).resolve()
        self._ensure_dir(cursor_root, ctx)
        result.files.extend(self._install_rules(cursor_root, ctx))
        if not ctx.instruction_only:
            # Project-scoped slash commands (in addition to the global surface).
            commands_dir = cursor_root / self.config["commands_subdir"]
            self._ensure_dir(commands_dir, ctx)
            result.files.extend(
                mirror_command_surface(ctx, self.key, commands_dir, suffix=".md")
            )
            result.files.extend(self._mirror_catalog_surfaces(cursor_root, ctx, scope="workspace"))
            self._attribution_notice(result)
        return result

    # ----- surface helpers -------------------------------------------------

    # Cursor documents no global instruction file (User Rules live only in its
    # settings UI), and Cursor 3.24 never requests the documented sessionStart
    # hook, so its additional_context is not a working channel. A user-level local
    # plugin with alwaysApply rules (cursor.com/docs/plugins) is the global surface
    # observed to load in every workspace.
    PLUGIN_DIR = Path("plugins/local/nexus-hub")
    # Written by the v4.14 sessionStart attempt; removed so no stale copy lingers.
    SUPERSEDED_INSTRUCTIONS = "nexus-hub-instructions.md"

    def _install_global_rules_plugin(self, cursor_root: Path, ctx: InstallContext) -> list[FileAction]:
        template = ctx.repo_root / self.config["instruction_template"]
        if not template.exists():
            return [FileAction(path=str(template), action="not-found")]
        plugin = cursor_root / self.PLUGIN_DIR
        manifest = {
            "name": "nexus-hub",
            "description": "Nexus-Hub global instructions and attribution policy for every workspace.",
        }
        rules = {"nexus-hub-instructions.mdc": ("Nexus-Hub global instructions", self._render(template, ctx))}
        attribution = ctx.repo_root / "catalog" / "style-guides" / "git-attribution.md"
        if attribution.is_file():
            rules["nexus-hub-attribution.mdc"] = (
                "Nexus-Hub user attribution policy",
                attribution.read_text(encoding="utf-8"),
            )
        actions = [
            self._write_generated(
                plugin / ".cursor-plugin" / "plugin.json", json.dumps(manifest, indent=2) + "\n", ctx, self.key
            )
        ]
        for name, (description, body) in rules.items():
            rule = f"---\ndescription: {description}\nalwaysApply: true\n---\n\n{body}"
            actions.append(self._write_generated(plugin / "rules" / name, rule, ctx, self.key))
        superseded = cursor_root / self.SUPERSEDED_INSTRUCTIONS
        if superseded.is_file():
            if not ctx.dry_run:
                superseded.unlink()
            actions.append(FileAction(path=str(superseded), action="removed"))
        return actions

    @staticmethod
    def _attribution_notice(result: WriteResult) -> None:
        if any(Path(action.path).name == "hooks.json" and action.action == "kept" for action in result.files):
            result.note("NEEDS SETUP: Existing Cursor hooks.json was preserved; verify its sessionStart hook loads the installed git-attribution policy before relying on global instruction coverage.")

    def _install_rules(self, cursor_root: Path, ctx: InstallContext) -> list[FileAction]:
        """Flatten catalog/rules/**.md into ``<cursor_root>/rules/<flat>.mdc``."""
        actions: list[FileAction] = []
        rules_dst = cursor_root / self.config["rules_subdir"]
        if not ctx.dry_run:
            rules_dst.mkdir(parents=True, exist_ok=True)
        rules_src_root = ctx.repo_root / "catalog" / "rules"
        if not rules_src_root.exists():
            actions.append(FileAction(path=str(rules_src_root), action="not-found"))
            return actions
        for md in sorted(rules_src_root.rglob("*.md")):
            rel = md.relative_to(rules_src_root)
            flat_name = "-".join(rel.with_suffix("").parts) + ".mdc"
            dst = rules_dst / flat_name
            content = self._md_to_mdc(md, scope="auto")
            content_bytes = content.encode("utf-8")
            if dst.exists() and not ctx.overwrite:
                if dst.read_bytes() == content_bytes:
                    ctx.manifest.track(self.key, str(dst))
                    actions.append(FileAction(path=str(dst), action="unchanged"))
                else:
                    ctx.manifest.log(self.key, f"skip-existing: {dst}")
                    actions.append(FileAction(path=str(dst), action="kept"))
                continue
            existed = dst.exists()
            if not ctx.dry_run:
                dst.write_bytes(content_bytes)
            ctx.manifest.track(self.key, str(dst))
            actions.append(
                FileAction(path=str(dst), action="updated" if existed else "created")
            )
        return actions

    def _mirror_catalog_surfaces(
        self, cursor_root: Path, ctx: InstallContext, scope: str
    ) -> list[FileAction]:
        """Write skills (flattened + command-skills), agents, and hooks to ``cursor_root``.

        Skills go ONLY to Cursor's native ``skills`` dir (see the module docstring
        for why the shared ``~/.agents/skills`` is deliberately not written here).
        """
        actions: list[FileAction] = []
        src_skills = ctx.repo_root / "catalog" / "skills"
        src_commands = ctx.repo_root / "catalog" / "commands"
        skills_dst = cursor_root / self.config["skills_subdir"]
        actions.extend(flatten_skills(ctx, self.key, src_skills, skills_dst))
        actions.extend(
            commands_to_skills(
                ctx, self.key, src_commands, skills_dst, catalog_skill_names(src_skills)
            )
        )
        # Subagents retain their prompts but omit Claude-only model aliases.
        agents_subdir = self.config.get("agents_subdir")
        if agents_subdir:
            from ._catalog_adapters import CLAUDE_ONLY_AGENT_KEYS, agents_dropping_keys

            actions.extend(
                agents_dropping_keys(
                    ctx, self.key, ctx.repo_root / "catalog" / "agents",
                    cursor_root / agents_subdir, CLAUDE_ONLY_AGENT_KEYS,
                )
            )
        if self.config.get("hooks_supported"):
            actions.extend(self._install_hooks(cursor_root, ctx, scope))
        return actions

    def _install_hooks(
        self, cursor_root: Path, ctx: InstallContext, scope: str
    ) -> list[FileAction]:
        """Copy the curated hook scripts and write Cursor's hooks.json."""
        src_hooks = ctx.repo_root / "catalog" / "hooks"
        if not src_hooks.exists():
            ctx.manifest.log(self.key, f"missing-tree: {src_hooks}")
            return [FileAction(path=str(src_hooks), action="not-found")]
        hooks_dst = cursor_root / self.config["hooks_subdir"]
        self._ensure_dir(hooks_dst, ctx)
        actions: list[FileAction] = []
        for script in self._CURATED_HOOK_SCRIPTS:
            variants = (script,) if script.endswith(".py") else sibling_scripts(script)
            for sibling in variants:
                actions.append(
                    self._copy_file(
                        src_hooks / sibling, hooks_dst / sibling, ctx, self.key
                    )
                )
        actions.append(self._write_hooks_json(cursor_root, hooks_dst, ctx, scope))
        return actions

    def _write_hooks_json(
        self, cursor_root: Path, hooks_dst: Path, ctx: InstallContext, scope: str
    ) -> FileAction:
        """Render and write ``<cursor_root>/hooks.json`` in Cursor's schema.

        Workspace hooks reference scripts by a project-relative path
        (``.cursor/hooks/<script>``); global hooks reference the resolved absolute
        path. The host-native sibling runs under PowerShell on Windows and Bash
        elsewhere. An existing user-edited hooks.json is preserved unless
        ``--overwrite`` is set.
        """
        if scope == "workspace":
            base = f"{self.config['workspace_dir']}/{self.config['hooks_subdir']}"
        else:
            base = hooks_dst.as_posix()

        windows = is_windows_host()

        def command_for(script: str) -> str:
            host_script = script_for_host(script, windows)
            hook_command = host_command_for(host_script, base, windows)
            python_runner = "python" if windows else "python3"
            if host_script.endswith(".py"):
                # Quoted like the launcher path: a global hooks dir under a user
                # profile can contain a space.
                hook_command = f'{python_runner} "{base}/{host_script}"'
            compat_path = f'{base}/cursor-hook-compat.py'
            return f'{python_runner} "{compat_path}" {hook_command}'

        registration = self._hook_registration(command_for)
        # Cursor has no global Markdown instruction file. Its documented
        # sessionStart context response supplies the shared attribution policy.
        # Cursor 3.24 never requests sessionStart, so the global rules plugin
        # carries the same policy; this entry stays for versions that do fire it.
        home = ctx.global_root if scope == "global" else Path.home()
        helper = (home / ".nexus-hub/scripts/nexus_git_attribution.py").as_posix()
        context_command = (
            f'"{Path(sys.executable).as_posix()}" "{helper}" context'
            if windows
            else shlex.join([sys.executable, helper, "context"])
        )
        registration["hooks"]["sessionStart"] = [{"command": context_command}]
        content = json.dumps(registration, indent=2) + "\n"
        content_bytes = content.encode("utf-8")
        dst = cursor_root / "hooks.json"
        if dst.exists():
            if dst.read_bytes() == content_bytes:
                ctx.manifest.track_shared(self.key, str(dst))
                return FileAction(path=str(dst), action="unchanged")
            if not ctx.overwrite:
                # v4.13.2: merge ours in and keep every user entry, instead of
                # keeping the whole file and silently skipping new hooks.
                return merge_flat_hooks(
                    ctx, self.key, dst, registration, self._owned_predicate(base, helper)
                )
        existed = dst.exists()
        if not ctx.dry_run:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(content_bytes)
        ctx.manifest.track_shared(self.key, str(dst))
        return FileAction(path=str(dst), action="updated" if existed else "created")

    @staticmethod
    def _owned_predicate(base: str, helper: str):
        """An entry is Nexus-Hub's when its command points into our hooks dir or helper."""

        def owned(entry: dict) -> bool:
            command = entry.get("command")
            return isinstance(command, str) and (base in command or helper in command)

        return owned

    def teardown(self, ctx: InstallContext) -> WriteResult:
        """Prune only Nexus-Hub entries from each shared hooks.json, then tear down.

        hooks.json is shared with the user's own hooks, so it must never reach the
        base teardown, which would unlink an owned file or strip Markdown markers
        from a shared one.
        """
        result = WriteResult()
        for dst_str in list(ctx.manifest.shared_for(self.key)):
            dst = Path(dst_str)
            if dst.name != "hooks.json":
                continue
            base = (dst.parent / self.config["hooks_subdir"]).as_posix()
            relative = f"{self.config['workspace_dir']}/{self.config['hooks_subdir']}"
            helper = ".nexus-hub/scripts/nexus_git_attribution.py"

            def owned(entry: dict, base=base, relative=relative, helper=helper) -> bool:
                command = entry.get("command")
                return isinstance(command, str) and any(s in command for s in (base, relative, helper))

            result.files.append(prune_flat_hooks(dst, owned, ctx.dry_run))
            ctx.manifest.untrack_shared(self.key, dst_str)
        result.extend(super().teardown(ctx))
        return result

    def wire_project_surfaces(self, ctx: InstallContext) -> WriteResult:
        """Seed the project-scoped Cursor surfaces for ``nexus-hub init``.

        A global Cursor user keeps the catalog at ``~/.cursor/`` but each project
        still needs (a) the ``.cursor/rules/nexus-hub.mdc`` stub Cursor scans and
        (b) the legacy project-scoped ``.cursor/commands/`` compatibility mirror,
        whose current discovery contract is UNVERIFIED. This hook drops both without rendering AGENTS.md
        or re-mirroring every catalog rule/skill. The global ``~/.cursor/commands/``
        mirror is written separately by ``install_global``.
        """
        result = WriteResult()
        workspace_root = (ctx.target_root / self.config["workspace_dir"]).resolve()
        result.files.append(self._write_project_rules_stub(workspace_root, ctx))
        if not ctx.instruction_only:
            commands_dir = workspace_root / self.config["commands_subdir"]
            self._ensure_dir(commands_dir, ctx)
            result.files.extend(
                mirror_command_surface(ctx, self.key, commands_dir, suffix=".md")
            )
        return result

    def _write_project_rules_stub(
        self, workspace_root: Path, ctx: InstallContext
    ) -> FileAction:
        """Write the single ``.cursor/rules/nexus-hub.mdc`` project stub."""
        rules_dst = workspace_root / self.config["rules_subdir"]
        if not ctx.dry_run:
            long_path(rules_dst).mkdir(parents=True, exist_ok=True)
        dst = rules_dst / "nexus-hub.mdc"
        body = (
            "---\n"
            "name: nexus-hub\n"
            "scope: auto\n"
            "---\n\n"
            "# Nexus-Hub project rules\n\n"
            "This project participates in the Nexus-Hub catalog. The agent\n"
            "should defer to the skills, commands, and rules installed under\n"
            "`~/.cursor/` for catalog-level guidance.\n"
        )
        body_bytes = body.encode("utf-8")
        dst_io = long_path(dst)  # AR-11: a deep project root passes MAX_PATH
        if dst_io.exists():
            if dst_io.read_bytes() == body_bytes:
                ctx.manifest.track(self.key, str(dst))
                return FileAction(path=str(dst), action="unchanged")
            if not ctx.dry_run:
                dst_io.write_bytes(body_bytes)
            ctx.manifest.track(self.key, str(dst))
            return FileAction(path=str(dst), action="updated")
        if not ctx.dry_run:
            dst_io.write_bytes(body_bytes)
        ctx.manifest.track(self.key, str(dst))
        return FileAction(path=str(dst), action="created")
