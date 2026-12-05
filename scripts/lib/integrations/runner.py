"""Runner CLI for Nexus-Hub integrations.

Invoked from `scripts/installer.sh` and `scripts/installer.ps1` (and usable
standalone). Walks the integration registry and dispatches install / list /
teardown actions per platform.

Usage:
    python scripts/lib/integrations/runner.py list
    python scripts/lib/integrations/runner.py install \\
        --scope workspace --target /path/to/project \\
        --integrations claude,gemini,cursor
    python scripts/lib/integrations/runner.py install \\
        --scope global --integrations all
    python scripts/lib/integrations/runner.py teardown --target /path/to/project

Exit codes:
    0 success, 1 user error, 2 internal error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path, PurePath
from typing import List, Optional

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.nexus_process import install_no_window_default  # noqa: E402

install_no_window_default()

from scripts.lib.integrations import INTEGRATION_REGISTRY, get, list_keys  # noqa: E402
from scripts.lib.integrations.base import InstallContext  # noqa: E402
from scripts.lib.integrations._detection import detect_platform, detection_spec  # noqa: E402
from scripts.lib.integrations._stale import apply_platform, find_stale  # noqa: E402
from scripts.lib.integrations.lifecycle import (  # noqa: E402
    DIAGNOSTIC_DRIFTED,
    DIAGNOSTIC_MISSING,
    DIAGNOSTIC_OK,
    DIAGNOSTIC_UNKNOWN,
    DoctorReport,
    doctor as lifecycle_doctor,
    legacy_report_lines,
    list_installed as lifecycle_list_installed,
    render_stale,
    repair as lifecycle_repair,
    stale_report_lines,
)
from scripts.lib.integrations.manifest import (  # noqa: E402
    InstallManifest,
    ManifestLockTimeout,
    manifest_lock,
)
from scripts.lib.integrations.result import WriteResult  # noqa: E402


_ACTION_PREFIX = {
    "created": "[+]",
    "updated": "[~]",
    "unchanged": "[=]",
    "removed": "[-]",
    "not-found": "[!]",
    "kept": "[k]",
    "detected": "[d]",
    "backed-up": "[b]",
}

_CONSENT = re.compile(r"^[0-9a-f]{64}$")


def _skill_index_mode() -> str:
    """Parse NEXUS_HUB_SKILL_INDEX once: `pointer`, or `full` for anything else."""
    from scripts.lib.integrations.skill_read_paths import index_mode

    return index_mode(os.environ.get("NEXUS_HUB_SKILL_INDEX"))


def _legacy_consents(values: Optional[List[str]]) -> frozenset:
    """Validate repeatable --remove-legacy-instructions values (64 hex chars each)."""
    hashes = set()
    for value in values or []:
        token = value.strip().lower()
        if not _CONSENT.match(token):
            raise ValueError(
                f"--remove-legacy-instructions expects the 64-hex consent token from an install "
                f"report, got {value!r}"
            )
        hashes.add(token)
    return frozenset(hashes)


def _legacy_report(ctx: InstallContext, results: dict) -> dict:
    """Attach the post-write Legacy Instruction Block report to each owner's result.

    Runs after every integration wrote, so each consent token is computed from
    the final bytes and stays valid for the next unchanged install.
    """
    from scripts.lib.installer.instruction_merge import collect_legacy_report, legacy_run
    from scripts.lib.integrations.result import FileAction

    candidates, refused = collect_legacy_report(ctx)
    run = legacy_run(ctx)
    # `consumed` lets an installer that runs one runner call per platform
    # report a token as refused only when NO call used it.
    payload: dict = {
        "files": list(run.touched) if run else [],
        "candidates": [],
        "backups": [],
        "consumed": sorted(run.consumed) if run else [],
        "refused": refused,
    }
    for owner, path, backup in run.backups if run else []:
        payload["backups"].append({"platform": owner, "file": path, "backup": backup})
        if owner in results:
            results[owner].files.append(FileAction(path=backup, action="backed-up", reason=f"of {path}"))
    for owner, message in run.notes if run else []:
        if owner in results:
            results[owner].note(message)
    for candidate in candidates:
        command = f"--remove-legacy-instructions={candidate.consent_sha256}"
        payload["candidates"].append(
            {
                "platform": candidate.owner,
                "file": candidate.path,
                "start_line": candidate.start_line,
                "end_line": candidate.end_line,
                "line_count": candidate.line_count,
                "estimated_tokens": candidate.tokens,
                "consent_sha256": candidate.consent_sha256,
                "command": command,
                "diff": candidate.diff_path,
            }
        )
        if candidate.owner in results:
            results[candidate.owner].files.append(
                FileAction(
                    path=candidate.path,
                    action="detected",
                    reason=(
                        f"legacy lines {candidate.start_line}-{candidate.end_line}, "
                        f"~{candidate.tokens} estimated tokens; remove with {command}"
                        + (f"; diff: {candidate.diff_path}" if candidate.diff_path else "")
                    ),
                )
            )
    return payload


def _render_write_result(integration_key: str, result: WriteResult, quiet: bool) -> None:
    """Print one summary line per FileAction, plus any notes.

    Suppressed entirely when `quiet=True` (the installer uses its own headers).
    """
    if quiet:
        return
    for fa in result.files:
        prefix = _ACTION_PREFIX.get(fa.action, "[?]")
        reason = f" ({fa.reason})" if fa.reason else ""
        print(f"  {prefix} {fa.action:<10} {fa.path}{reason}")
    for note in result.notes:
        print(f"  (note) {note}")


# --- Per-platform install summary (v3.14.5 Phase 1) -------------------------
# The installer runs the runner with --quiet and needs a structured, per-surface
# view of what each platform installed so it can render a checklist (and group
# undetected platforms) instead of an unconditional "Installed" line. The summary
# is built directly from each integration's WriteResult, so it is populated even
# under --quiet; _render_write_result's quiet early-return only suppresses the
# per-file PRINTING, not the data captured here.

# Canonical surface order used by the installer checklist.
_CANONICAL_SURFACES = (
    "instruction",
    "skills",
    "commands",
    "agents",
    "rules",
    "hooks",
    "settings",
)

# Path segments (lowercased) that identify the commands and agents surfaces.
_COMMANDS_SEGMENTS = frozenset({"commands", "workflows", "global_workflows", "prompts"})
_AGENTS_SEGMENTS = frozenset({"agents", "subagents"})

# FileAction actions that mean the surface is present on disk after the install.
_PRESENT_ACTIONS = frozenset({"created", "updated", "unchanged", "kept"})


def _classify_surface(path_str: str, instruction_file: Optional[str]) -> Optional[str]:
    """Map one FileAction path to a canonical surface, or None if uncategorized.

    Classification is by path shape (basename / suffix / segment names) rather
    than a FileAction field, so it works uniformly regardless of how each
    integration computed the path. Order is load-bearing: the instruction file
    is matched by exact basename first, and ``skills`` is checked before
    ``agents`` so a shared ``~/.agents/skills`` path classifies as skills (its
    ``.agents`` container segment is deliberately not treated as the agents
    surface).
    """
    pure = PurePath(path_str)
    name = pure.name
    lower_name = name.lower()
    suffix = pure.suffix.lower()
    segments = {part.lower() for part in pure.parts}

    if instruction_file and name == instruction_file:
        return "instruction"
    if lower_name == "settings.json":
        return "settings"
    if lower_name == "hooks.json":
        return "hooks"
    if "skills" in segments:
        return "skills"
    if segments & _COMMANDS_SEGMENTS or suffix == ".toml" or lower_name.endswith(".prompt.md"):
        return "commands"
    if segments & _AGENTS_SEGMENTS:
        return "agents"
    if "rules" in segments or suffix == ".mdc" or lower_name == ".windsurfrules":
        return "rules"
    if "hooks" in segments:
        return "hooks"
    return None


# Path segments that identify each directory surface, used to trim a FileAction
# path down to its surface directory for display.
_SURFACE_SEGMENTS = {
    "skills": frozenset({"skills"}),
    "commands": _COMMANDS_SEGMENTS,
    "agents": _AGENTS_SEGMENTS,
    "rules": frozenset({"rules"}),
    "hooks": frozenset({"hooks"}),
}


def _surface_root(path_str: str, surface: str) -> str:
    """Return the surface's directory for one FileAction path.

    FileActions within a surface land at inconsistent depths (a flattened skill
    dir ``~/.codex/skills/foo`` vs a command-skill file
    ``~/.codex/skills/bar/SKILL.md``), so trimming each path to the ancestor
    ending at the surface segment (``~/.codex/skills``) is what makes the
    distinct-directory set meaningful. File surfaces (instruction, settings) and
    unmatched paths return the path unchanged.
    """
    segs = _SURFACE_SEGMENTS.get(surface)
    if not segs:
        return path_str
    parts = PurePath(path_str).parts
    for i, part in enumerate(parts):
        if part.lower() in segs:
            return str(PurePath(*parts[: i + 1]))
    return path_str


def _join_distinct(values: List[str]) -> str:
    """Join distinct non-empty values in first-seen order with ', '.

    A surface can span more than one root (Codex writes skills to BOTH
    ``~/.codex/skills`` and ``~/.agents/skills``), so the checklist shows every
    distinct surface directory rather than collapsing to their shared parent.
    """
    seen: List[str] = []
    for v in values:
        if v and v not in seen:
            seen.append(v)
    return ", ".join(seen)


def _build_platform_summary(key: str, integ, result: WriteResult) -> dict:
    """Build the structured per-surface summary for one integration's result.

    ``key`` is the registry key the runner is iterating (the authoritative
    platform identity); ``integ`` supplies the display name and instruction-file
    config. Reading the key from the caller rather than ``integ.key`` keeps this
    robust to minimal integration objects (e.g. test doubles).

    Groups the WriteResult's FileActions by classified surface and reports, per
    surface, a status (``installed`` when any action left the surface present on
    disk, else ``error``) and a representative path. Carries the detection-gate
    outcome (``result.detected``) so the installer can group undetected
    platforms. Surfaces with no FileAction are omitted (the installer renders
    the fixed canonical order, filling absent surfaces itself).
    """
    instruction_file = None
    config = getattr(integ, "config", None)
    if isinstance(config, dict):
        instruction_file = config.get("instruction_file")

    grouped: dict[str, dict] = {}
    for fa in result.files:
        surface = _classify_surface(fa.path, instruction_file)
        if surface is None:
            continue
        entry = grouped.setdefault(
            surface, {"roots": [], "present": False, "refused": False, "reason": ""}
        )
        entry["roots"].append(_surface_root(fa.path, surface))
        if fa.reason and fa.reason.startswith("refuse-"):
            entry["refused"] = True
            if not entry["reason"]:
                entry["reason"] = fa.reason
        if fa.action in _PRESENT_ACTIONS:
            entry["present"] = True

    surfaces = {
        surface: {
            "status": (
                "installed" if entry["present"] and not entry["refused"] else "error"
            ),
            "path": _join_distinct(entry["roots"]),
            **({"reason": entry["reason"]} if entry["reason"] else {}),
        }
        for surface, entry in grouped.items()
    }
    return {
        "platform": key,
        "display_name": getattr(integ, "display_name", key),
        "detected": result.detected,
        **(
            {
                "evidence": result.evidence,
                "remedy": (
                    f"Install {getattr(integ, 'display_name', key)}, then run "
                    f"`nexus-hub upgrade`, or name it with --platforms {key}."
                ),
            }
            if result.detected is False and result.evidence
            else {}
        ),
        "surfaces": surfaces,
        "notes": list(result.notes)
        + list(
            dict.fromkeys(
                fa.reason
                for fa in result.files
                if fa.reason and fa.reason.startswith("refuse-")
            )
        ),
    }


def _resolve_integration_keys(arg: str) -> List[str]:
    if arg == "all":
        return list_keys()
    keys = [k.strip() for k in arg.split(",") if k.strip()]
    bad = [k for k in keys if k not in INTEGRATION_REGISTRY]
    if bad:
        print(f"Unknown integrations: {bad}. Known: {list_keys()}", file=sys.stderr)
        raise SystemExit(1)
    return keys


def _manifest_path(target_root: Path) -> Path:
    return target_root / ".nexus-hub" / "install-manifest.json"


def _resolve_target_root(args: argparse.Namespace) -> Path:
    """Resolve the target root (and therefore the manifest path) for a command.

    Precedence:
        1. An explicit ``--target`` always wins (workspace installs pass it).
        2. Otherwise a ``--scope global`` invocation resolves to the user home,
           so the manifest lands under ``~/.nexus-hub/`` regardless of the
           process CWD. This fixes the ``PermissionError [WinError 5]`` traceback
           that fired when the one-line bootstrap was run from an elevated
           ``C:\\Windows\\System32`` prompt and the manifest write resolved to
           ``C:\\Windows\\System32\\.nexus-hub\\``.
        3. Otherwise fall back to the CWD (standalone workspace CLI use, and any
           subcommand that has no ``--scope`` flag, e.g. init / doctor / repair /
           list-installed -- their behavior is unchanged).
    """
    target = getattr(args, "target", None)
    if target:
        return Path(target).expanduser().resolve()
    if getattr(args, "scope", None) == "global":
        return Path.home().resolve()
    return Path.cwd().resolve()


def _template_vars_from_args(args: argparse.Namespace) -> dict:
    """Build the template-var map from --project-name plus repeated --var pairs.

    --var accepts ``KEY=VALUE`` (value may contain ``=``; only the first ``=``
    splits). The installer threads its detected placeholders (PRIMARY_LANGUAGE,
    BUILD_CMD, OS_CONTEXT, ...) through these so the registry renders the same
    instruction body the legacy bash `render_template` produced (DF-001).
    """
    target_root = _resolve_target_root(args)
    vars_map = {"PROJECT_NAME": args.project_name or target_root.name}
    for pair in getattr(args, "var", None) or []:
        key, sep, value = pair.partition("=")
        if not sep:
            print(f"Ignoring malformed --var (expected KEY=VALUE): {pair!r}", file=sys.stderr)
            continue
        vars_map[key.strip()] = value
    return vars_map


def _languages_from_args(args: argparse.Namespace) -> List[str]:
    """Split the optional --languages CSV into a clean list."""
    raw = getattr(args, "languages", None)
    if not raw:
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]


def cmd_list(args: argparse.Namespace) -> int:
    descriptions = [INTEGRATION_REGISTRY[k].describe() for k in list_keys()]
    if args.json:
        print(json.dumps(descriptions, indent=2, default=str))
    else:
        for d in descriptions:
            print(f"{d['key']:<18} {d['display_name']:<35} {d['class']}")
    return 0


def _selection_from_args(args: argparse.Namespace, manifest: InstallManifest, reuse_recorded: bool):
    """Resolve this invocation's selection, or None for a full install.

    `reuse_recorded` is the difference between `install` and `repair`/`upgrade`:
    an install with no selector means FULL (the compatibility default), while a
    repair with no selector must reinstall the scope the user already chose. A
    repair that silently widened to the full catalog would be the most annoying
    possible way to lose a focused install.
    """
    profile = getattr(args, "profile", None)
    modules = list(getattr(args, "modules", None) or [])
    bundles = list(getattr(args, "bundles", None) or [])

    if not profile and not modules and not bundles:
        if reuse_recorded:
            recorded = manifest.selection()
            if recorded:
                return recorded  # a plain dict; InstallContext accepts either
        return None

    from scripts.lib.installer.selection import (
        SelectionRequest,
        available_from_catalog,
        load_catalog,
        resolve,
    )

    catalog = load_catalog(REPO_ROOT / "data" / "bundles.json")
    available = available_from_catalog(catalog, repo_root=REPO_ROOT)
    request = SelectionRequest.from_args(
        profiles=[profile] if profile else [], modules=modules, bundles=bundles
    )
    return resolve(catalog, request, available)


def _selection_payload(selection) -> Optional[dict]:
    """Serialize a plan (or pass through a recorded dict) for the manifest."""
    if selection is None:
        return None
    return selection.to_dict() if hasattr(selection, "to_dict") else dict(selection)


def cmd_install(args: argparse.Namespace) -> int:
    """Install under the manifest lock (v4.14.7 Phase 1).

    Two concurrent installs used to load, modify, and save the same manifest,
    so the last writer silently dropped the other's tracked entries. A dry run
    writes no manifest and takes no lock.
    """
    if args.dry_run:
        return _cmd_install(args)
    with manifest_lock(_manifest_path(_resolve_target_root(args))):
        return _cmd_install(args)


def _forced_keys(args: argparse.Namespace, keys: List[str]) -> frozenset:
    """Platforms the user named explicitly with --platforms (decision D5).

    The installers pass them as ``--forced``; only keys this run installs count.
    """
    raw = getattr(args, "forced", None) or ""
    named = {token.strip().lower() for token in raw.split(",") if token.strip()}
    return frozenset(named & set(keys))


def _cmd_install(args: argparse.Namespace) -> int:
    keys = _resolve_integration_keys(args.integrations)
    target_root = _resolve_target_root(args)
    manifest_path = _manifest_path(target_root)
    manifest = InstallManifest.load(manifest_path)
    from scripts.lib.installer.selection import SelectionError

    try:
        selection = _selection_from_args(args, manifest, reuse_recorded=False)
    except SelectionError as exc:
        # Fail before any write. Exit 2 is a bad selector, 3 a bad catalog.
        print(f"[error:selection] {exc}", file=sys.stderr)
        return exc.exit_code
    if selection is not None and not args.quiet:
        payload = _selection_payload(selection)
        resolved = payload["resolved"]
        print(
            f"[selection] {len(resolved['skills'])} skills, "
            f"{len(resolved['commands'])} commands, {len(resolved['agents'])} agents "
            f"({payload['hash'][:19]}...)"
        )
        for warning in payload.get("warnings", []):
            print(f"[selection:warn] {warning}", file=sys.stderr)
    try:
        consents = _legacy_consents(getattr(args, "remove_legacy_instructions", None))
    except ValueError as exc:
        print(f"[error:consent] {exc}", file=sys.stderr)
        return 2
    ctx = InstallContext(
        repo_root=REPO_ROOT,
        target_root=target_root,
        scope=args.scope,
        explicit_target=bool(getattr(args, "target", None)),
        overwrite=args.overwrite,
        dry_run=args.dry_run,
        manifest=manifest,
        template_vars=_template_vars_from_args(args),
        languages=_languages_from_args(args),
        instruction_only=args.instruction_only,
        verbose=not args.quiet,
        selection=selection,
        legacy_removal_hashes=consents,
        skill_index_mode=_skill_index_mode(),
        forced_keys=_forced_keys(args, keys),
    )
    from scripts.lib.installer.instruction_merge import legacy_run

    run = legacy_run(ctx)
    # Recorded before the copy loop so a run that fails partway still leaves the
    # scope it was installing, which is what repair and doctor read.
    if not args.dry_run:
        manifest.set_selection(_selection_payload(selection))
    failures = []
    installed: List[tuple] = []
    results: dict = {}
    # v4.15.5 -- each platform's previous per-file record, read before this run
    # replaces it, so copies of items removed from the catalog can be retired.
    previous = {key: manifest.actions_for(key) for key in keys}
    for key in keys:
        try:
            integ = get(key)
            if not args.quiet:
                print(f"[install:{args.scope}] {integ.display_name}")
            run.owner = key
            result = integ.install(ctx)
            # v2.3.0 / Phase 4 / T010 -- record the per-file actions for
            # doctor / repair / list-installed. Skipped on dry-run since
            # the manifest is not saved in that case. v4.14.7: a not-detected
            # result keeps the previous record, whose per-file hashes are what
            # the stale-surface report and verified removal compare against.
            if not args.dry_run and result.detected is not False:
                manifest.record_actions(key, result.files)
                if key in ctx.forced_keys and detection_spec(integ) is not None:
                    # Decision D5: an explicit --platforms choice is kept, so later
                    # default installs keep the platform and doctor never offers
                    # its surfaces for removal.
                    manifest.set_forced(key)
            installed.append((key, integ, result))
            results[key] = result
            _render_write_result(key, result, args.quiet)
        except Exception as exc:  # noqa: BLE001
            print(f"[error:{key}] {exc}", file=sys.stderr)
            failures.append(key)
    # v4.13.3 Phase 5 -- pointer eligibility depends on skills trees that a
    # LATER integration in this run may install (Copilot reads a path another
    # integration writes), so pointer mode re-runs every successful install once
    # after all of them finished. Installs are idempotent; the second pass only
    # re-renders what changed. It also runs for a single integration (the
    # installers call the runner once per platform), because an integration
    # may render its instruction file before it copies its own skills tree.
    if ctx.skill_index_mode == "pointer" and installed:
        for position, (key, integ, _) in enumerate(installed):
            run.owner = key
            result = integ.install(ctx)
            if not args.dry_run and result.detected is not False:
                manifest.record_actions(key, result.files)
            installed[position] = (key, integ, result)
            results[key] = result
    # v4.15.5 -- retire copies of commands, skills and agents the catalog no
    # longer ships, once each platform's final output is known.
    from scripts.lib.integrations._retired import retire_removed_items

    for key, _integ, result in installed:
        if result.detected is False:
            continue
        retired = retire_removed_items(ctx, key, previous.get(key, []), result)
        if retired.files:
            _render_write_result(key, retired, args.quiet)

    # v4.13.3 Phase 4 -- the legacy report is built after every write so each
    # printed consent token matches the file's final bytes.
    before = {key: len(result.files) for key, result in results.items()}
    notes_before = {key: len(result.notes) for key, result in results.items()}
    legacy = _legacy_report(ctx, results)
    if not args.quiet:
        for key, result in results.items():
            _render_write_result(
                key,
                WriteResult(files=result.files[before[key]:], notes=result.notes[notes_before[key]:]),
                quiet=False,
            )
    # A refused token removes nothing and is not an install failure: under the
    # installers, a token for one platform's file is legitimately unused by every
    # other platform's runner call, so they aggregate `consumed` and report.
    for token in [] if args.quiet else legacy["refused"]:
        print(
            f"[refused:legacy] --remove-legacy-instructions={token} matches no current candidate "
            "span (the file changed since that report, or the token belongs to another file); "
            "nothing was removed for it",
            file=sys.stderr,
        )
    # v3.14.5 Phase 1 -- capture the structured per-surface summary from the
    # WriteResult directly (not via _render_write_result, which is print-only
    # and suppressed under --quiet), so the installer can render its
    # per-platform checklist even when it runs us quietly.
    summaries: List[dict] = [_build_platform_summary(k, i, r) for k, i, r in installed]
    # v4.14.7 Phase 5: a skipped platform that still has Nexus-Hub files on disk
    # gets a pointer to the opt-in removal in its one-line remedy.
    for entry in summaries:
        key = entry.get("platform")
        if entry.get("detected") is False and entry.get("remedy") and (
            manifest.files_for(key) or manifest.shared_for(key) or manifest.actions_for(key)
        ):
            entry["remedy"] += " Old Nexus-Hub files remain: review them with `nexus-hub prune-undetected`."
    # Opt-in structured summary channel (v3.14.5 Phase 1). Written regardless of
    # --quiet and of --dry-run (a dry-run summary reflects what WOULD install).
    summary_path = getattr(args, "summary_json", None)
    if summary_path:
        payload = {"scope": args.scope, "platforms": summaries, "legacy": legacy}
        # v3.16.1 Phase 6.3 -- the installers read this file to render their
        # per-platform checklist, so the selection has to travel with it or the
        # legacy summary would describe a full install that did not happen.
        selection_payload = _selection_payload(selection)
        if selection_payload is not None:
            payload["selection"] = selection_payload
        try:
            Path(summary_path).expanduser().write_text(
                json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8"
            )
        except OSError as exc:
            print(
                f"[warn] could not write install summary to {summary_path}: {exc}",
                file=sys.stderr,
            )
    if not args.dry_run:
        try:
            manifest.save(manifest_path)
            if not args.quiet:
                print(f"Manifest written to: {manifest_path}")
        except OSError as exc:
            # The manifest is bookkeeping for upgrade / doctor / repair; a write
            # failure (e.g. a read-only or privileged CWD) must not mask an
            # otherwise-successful install nor emit a scary traceback.
            print(
                f"[warn] could not write install manifest to {manifest_path}: {exc}; "
                "install content is unaffected",
                file=sys.stderr,
            )
    elif not args.quiet:
        print("(dry-run: manifest not written)")
    if failures:
        print(f"Failed integrations: {failures}", file=sys.stderr)
        return 2
    return 0


def aggregate_legacy_summaries(summaries: List[dict], supplied: List[str]) -> dict:
    """Combine the `legacy` blocks of several install summaries, oldest first.

    The installers run one runner call per platform, and two platforms can
    write the same file, so only the LAST call that touched a file describes
    its final bytes: its candidate list replaces any earlier one for that file.
    A supplied token is refused only when no call consumed it.
    """
    candidates: dict = {}
    backups: List[dict] = []
    consumed: set = set()
    for summary in summaries:
        legacy = summary.get("legacy") or {}
        by_file: dict = {}
        for candidate in legacy.get("candidates", []):
            by_file.setdefault(candidate["file"], []).append(candidate)
        for path in legacy.get("files", []):
            candidates[path] = by_file.get(path, [])
        backups.extend(legacy.get("backups", []))
        consumed.update(legacy.get("consumed", []))
    tokens = sorted({t.strip().lower() for t in supplied if t.strip()})
    return {
        "candidates": [c for group in candidates.values() for c in group],
        "backups": backups,
        "refused": [t for t in tokens if t not in consumed],
    }


def cmd_legacy_report(args: argparse.Namespace) -> int:
    """Print the combined Legacy Instruction Block report for an installer run."""
    summaries = []
    for path in sorted(Path(args.summaries).glob("*.json")):
        try:
            summaries.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    # Echo back only well-formed tokens: the value is printed to the terminal.
    tokens = [t for t in args.token or [] if _CONSENT.match(t.strip().lower())]
    report = aggregate_legacy_summaries(summaries, tokens)
    flag = "-RemoveLegacyInstructions " if args.form == "ps1" else "--remove-legacy-instructions="
    if not (report["candidates"] or report["refused"]):
        return 0
    print(
        "Legacy instruction blocks (text outside the managed markers that matches lines an older "
        "Nexus-Hub install shipped; review each diff, it can include lines you kept on purpose):"
    )
    total = sum(int(c.get("estimated_tokens") or 0) for c in report["candidates"])
    for candidate in report["candidates"]:
        print(
            f"  {candidate['file']}: lines {candidate['start_line']}-{candidate['end_line']} "
            f"(~{candidate['estimated_tokens']} estimated tokens loaded every session)"
        )
        if candidate.get("diff"):
            review = (
                f'Get-Content -LiteralPath "{candidate["diff"]}"'
                if args.form == "ps1"
                else f'cat "{candidate["diff"]}"'
            )
            print(f"    review first: {candidate['diff']}")
            print(f"      read-only command: {review}")
        print(f"    to remove, re-run the installer with: {flag}{candidate['consent_sha256']}")
        if args.installer:
            runner = (
                f'powershell -NoProfile -ExecutionPolicy Bypass -File "{args.installer}" '
                if args.form == "ps1"
                else f'bash "{args.installer}" '
            )
            print(f"      full command: {runner}{flag}{candidate['consent_sha256']}")
    if report["candidates"]:
        print(
            f"  Total: ~{total} estimated tokens in {len(report['candidates'])} block(s). "
            "Nothing was removed; removal only happens when you run a command above."
        )
    if report["backups"]:
        print(f"  {len(report['backups'])} verified backup(s) kept under the state backups directory; none are ever deleted.")
    for token in report["refused"]:
        print(f"  refused: {flag}{token} matched no current span (the file changed, or it belongs to another file); nothing was removed.")
    print("  A token binds one file state: copy it from the most recent install report. -y/--yes never removes anything.")
    return 0


def cmd_teardown(args: argparse.Namespace) -> int:
    target_root = Path(args.target).expanduser().resolve()
    manifest_path = _manifest_path(target_root)
    manifest = InstallManifest.load(manifest_path)
    ctx = InstallContext(
        repo_root=REPO_ROOT,
        target_root=target_root,
        scope="workspace",
        overwrite=True,
        dry_run=args.dry_run,
        manifest=manifest,
    )
    keys = args.integrations and _resolve_integration_keys(args.integrations) or manifest.all_keys()
    for key in keys:
        try:
            integ = get(key)
            print(f"[teardown] {integ.display_name}")
            result = integ.teardown(ctx)
            # v4.14.7: removing a platform also forgets an explicit --platforms
            # choice, so a later default install evaluates it normally again.
            manifest.clear_forced(key)
            _render_write_result(key, result, quiet=False)
        except KeyError:
            print(f"[skip:{key}] not in registry", file=sys.stderr)
    if not args.dry_run:
        try:
            manifest.save(manifest_path)
        except OSError as exc:
            print(
                f"[warn] could not write install manifest to {manifest_path}: {exc}; "
                "teardown content is unaffected",
                file=sys.stderr,
            )
    return 0


def cmd_print_config(args: argparse.Namespace) -> int:
    """Dump the Markdown readout of what one integration would install.

    Calls ``integration.print_config(ctx)`` against a dry-run context so no
    disk writes occur. Exit codes: 0 success, 1 unknown key.
    """
    try:
        integ = get(args.integration)
    except KeyError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    target_root = _resolve_target_root(args)
    ctx = InstallContext(
        repo_root=REPO_ROOT,
        target_root=target_root,
        scope=args.scope,
        explicit_target=bool(getattr(args, "target", None)),
        overwrite=False,
        dry_run=True,
        manifest=InstallManifest(),
        template_vars=_template_vars_from_args(args),
        languages=_languages_from_args(args),
    )
    sys.stdout.write(integ.print_config(ctx))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    """Run every integration's dry_run() and exit non-zero on drift.

    Walks ``list_keys()`` (or ``--integrations``) and accumulates the
    ``FileAction`` records each ``dry_run`` returns. Exit 0 if every action
    is ``unchanged`` or ``kept``; exit 1 if any action would create / update
    / remove. Always prints a per-integration summary unless ``--quiet``.
    """
    keys = _resolve_integration_keys(args.integrations) if args.integrations else list_keys()
    target_root = _resolve_target_root(args)
    manifest_path = _manifest_path(target_root)
    manifest = InstallManifest.load(manifest_path)
    ctx = InstallContext(
        repo_root=REPO_ROOT,
        target_root=target_root,
        scope=args.scope,
        explicit_target=bool(getattr(args, "target", None)),
        overwrite=False,
        dry_run=True,
        manifest=manifest,
        template_vars={"PROJECT_NAME": args.project_name or target_root.name},
    )
    drift_actions = {"created", "updated", "removed", "not-found"}
    drift_found = False
    for key in keys:
        try:
            integ = get(key)
            result = integ.dry_run(ctx)
        except Exception as exc:  # noqa: BLE001
            print(f"[error:{key}] {exc}", file=sys.stderr)
            drift_found = True
            continue
        kinds = result.actions_by_kind()
        if any(k in drift_actions for k in kinds):
            drift_found = True
        if not args.quiet:
            label = ", ".join(f"{k}:{v}" for k, v in sorted(kinds.items())) or "(empty)"
            print(f"[check:{key}] {integ.display_name} -> {label}")
            for fa in result.files:
                if fa.action in drift_actions:
                    print(f"  [drift] {fa.action:<10} {fa.path}")
    if drift_found:
        if not args.quiet:
            print("drift detected", file=sys.stderr)
        return 1
    if not args.quiet:
        print("no drift; install matches catalog.")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    """Walk every registered integration and call wire_project_surfaces(ctx).

    Used by `nexus-hub init` to bootstrap project-local surfaces (Cursor's
    .cursor/rules/nexus-hub.mdc, Claude's .claude/settings.json stub, etc.)
    from a *global* install without re-running the full workspace install.
    """
    target_root = _resolve_target_root(args)
    manifest_path = _manifest_path(target_root)
    manifest = InstallManifest.load(manifest_path)
    ctx = InstallContext(
        repo_root=REPO_ROOT,
        target_root=target_root,
        scope="workspace",
        overwrite=args.overwrite,
        dry_run=args.dry_run,
        manifest=manifest,
        template_vars={"PROJECT_NAME": args.project_name or target_root.name},
    )
    any_surfaces = False
    failures = []
    for key in list_keys():
        integ = get(key)
        try:
            result = integ.wire_project_surfaces(ctx)
        except Exception as exc:  # noqa: BLE001
            # Degrade per platform as `install` does: name the platform, keep
            # seeding the others, and still save what was written.
            print(f"[error:{key}] {exc}", file=sys.stderr)
            failures.append(key)
            continue
        if result is None:
            continue
        any_surfaces = True
        if not args.quiet:
            print(f"[init] {integ.display_name}")
        _render_write_result(key, result, args.quiet)
    if not any_surfaces and not args.quiet:
        print("No integration provides a project-local surface.")
    if not args.dry_run:
        manifest.save(manifest_path)
    if failures:
        print(f"Failed integrations: {failures}", file=sys.stderr)
        return 2
    return 0


_DIAGNOSTIC_PREFIX = {
    DIAGNOSTIC_OK: "[ok]      ",
    DIAGNOSTIC_MISSING: "[missing] ",
    DIAGNOSTIC_DRIFTED: "[drifted] ",
    DIAGNOSTIC_UNKNOWN: "[unknown] ",
}


def _render_doctor_report(
    report: DoctorReport,
    json_mode: bool,
    quiet: bool,
    settings_notes: list[str] | None = None,
) -> None:
    if json_mode:
        payload = {
            "integrations_checked": report.integrations_checked,
            "integrations_unknown": report.integrations_unknown,
            "counts": report.counts(),
            "findings": [
                {
                    "integration": f.integration_key,
                    "path": f.path,
                    "recorded_action": f.recorded_action,
                    "diagnostic": f.diagnostic,
                    "recorded_sha256": f.recorded_sha256,
                    "current_sha256": f.current_sha256,
                    "detail": f.detail,
                }
                for f in report.findings
            ],
        }
        if settings_notes:
            payload["settings_notes"] = settings_notes
        print(json.dumps(payload, indent=2, default=str))
        return
    if quiet:
        return
    for note in settings_notes or []:
        print(note)
    counts = report.counts()
    summary = ", ".join(f"{k}:{v}" for k, v in sorted(counts.items())) or "(no records)"
    print(
        f"[doctor] checked {len(report.integrations_checked)} integration(s) -> {summary}"
    )
    for f in report.findings:
        if f.diagnostic == DIAGNOSTIC_OK:
            continue
        prefix = _DIAGNOSTIC_PREFIX.get(f.diagnostic, "[?]")
        detail = f" - {f.detail}" if f.detail else ""
        print(f"  {prefix}{f.integration_key:<14} {f.path}{detail}")
    if report.integrations_unknown:
        print(
            "[doctor] requested but unknown to manifest: "
            + ", ".join(report.integrations_unknown),
            file=sys.stderr,
        )


def cmd_doctor(args: argparse.Namespace) -> int:
    """Diagnose drift / missing managed files against the recorded manifest.

    Exits 0 when everything is `ok` (or `unknown` -- the latter being tree
    summaries that lack a content hash). Exits 1 on any `missing` or
    `drifted` finding so CI can gate on the result.
    """
    target_root = _resolve_target_root(args)
    manifest_path = _manifest_path(target_root)
    from scripts.lib.integrations.claude import effort_override_note

    requested = (
        [k.strip() for k in args.integrations.split(",") if k.strip()]
        if args.integrations
        else None
    )
    note = effort_override_note() if not requested or "claude" in requested else None
    settings_notes = [note] if note else []
    if not manifest_path.exists():
        if args.json:
            print(
                json.dumps(
                    {
                        "error": "no manifest",
                        "manifest_path": str(manifest_path),
                        **(
                            {"settings_notes": settings_notes} if settings_notes else {}
                        ),
                    }
                )
            )
        else:
            for message in settings_notes:
                print(message)
            print(
                f"[doctor] no manifest at {manifest_path} -- run install first",
                file=sys.stderr,
            )
        return 1
    manifest = InstallManifest.load(manifest_path)
    report = lifecycle_doctor(manifest, requested)
    _render_doctor_report(report, args.json, args.quiet, settings_notes)
    if not args.json and not args.quiet:
        # Stale surfaces are a global concept: evaluate the home folder unless
        # an explicit --target names another one.
        _report_stale(Path(args.target).expanduser().resolve() if args.target else Path.home(), requested)
    _report_selector_drift(manifest, args)
    return 1 if report.has_issues() else 0


def _stale_ctx(home: Path, manifest: InstallManifest, dry_run: bool) -> InstallContext:
    return InstallContext(
        repo_root=REPO_ROOT,
        target_root=home,
        scope="global",
        explicit_target=True,
        dry_run=dry_run,
        manifest=manifest,
    )


def _stale_integrations_keys(requested: Optional[List[str]]) -> List[str]:
    return [i.key for i in _stale_integrations(requested)]


def _stale_integrations(requested: Optional[List[str]]) -> list:
    keys = requested or list_keys()
    out = []
    for key in keys:
        try:
            out.append(get(key))
        except KeyError:
            continue
    return out


def _render_stale(stale) -> None:
    """Print one platform's plan (lines built by `lifecycle.render_stale`)."""
    for line in render_stale(stale):
        print(line)


def _report_stale(home: Path, requested: Optional[List[str]] = None) -> None:
    """Doctor's stale-surface section (v4.14.7 Phase 5). Read-only."""
    manifest = InstallManifest.load(_manifest_path(home))
    for key in _stale_integrations_keys(requested):
        if manifest.is_forced(key):
            print(
                f"[doctor] {key}: user-forced (named with --platforms; "
                f"clear with `nexus-hub prune-undetected --unforce {key}`)"
            )
    for line in stale_report_lines(_stale_ctx(home, manifest, dry_run=True), _stale_integrations(requested)):
        print(line)
    for line in legacy_report_lines(home):
        print(line)


def _prune_legacy(home: Path, apply: bool) -> bool:
    """Report obsolete layout trees; with ``apply``, remove the fully recognized ones."""
    from scripts.lib.integrations.legacy import (
        classify_legacy_layout,
        load_layout_fingerprints,
        remove_legacy_layout,
    )

    doc = load_layout_fingerprints()
    if doc is None:
        print("[prune] obsolete-layout fingerprints unavailable; ~/.agent and ~/.opencode not evaluated")
        return False
    verdicts = [classify_legacy_layout(home, layout, doc) for layout in sorted(doc["layouts"])]
    for line in legacy_report_lines(home, verdicts)[1:]:
        print(line)
    found = any(v.status != "absent" for v in verdicts)
    if apply:
        for verdict in verdicts:
            actions = remove_legacy_layout(verdict, dry_run=False)
            if not actions:
                continue
            removed = sum(1 for a in actions if a.action == "removed")
            kept = [a for a in actions if a.action == "kept"]
            state = "partial" if kept else "removed"
            print(f"    {verdict.root}: {state} ({removed} item(s) removed)")
            for action in kept[:10]:
                print(f"      kept: {action.path} ({action.reason})")
    return found


def cmd_prune_undetected(args: argparse.Namespace) -> int:
    """Remove Nexus-Hub files left for tools that are not installed (v4.14.7).

    A dry run unless --yes. Never deletes a file the user changed, a settings
    file, a backup, a link, or anything outside the platform's own folder.
    --unforce clears an explicit --platforms choice first, so that platform is
    evaluated like any other.
    """
    home = Path(args.target).expanduser().resolve() if args.target else Path.home()
    manifest_path = _manifest_path(home)
    with manifest_lock(manifest_path):
        manifest = InstallManifest.load(manifest_path)
        unforced = [k.strip().lower() for k in (args.unforce or "").split(",") if k.strip()]
        for key in unforced:
            if manifest.is_forced(key):
                manifest.clear_forced(key)
                print(f"[unforce] {key}: the explicit --platforms choice is cleared")
            else:
                print(f"[unforce] {key}: not named with --platforms, nothing to clear")
        requested = [k.strip() for k in args.integrations.split(",") if k.strip()] if args.integrations else None
        ctx = _stale_ctx(home, manifest, dry_run=not args.yes)
        stale = find_stale(ctx, _stale_integrations(requested))
        if not stale:
            print("[prune] no stale Nexus-Hub surfaces found.")
        for platform in stale:
            _render_stale(platform)
            if args.yes:
                result = apply_platform(ctx, get(platform.key), platform)
                removed = sum(1 for f in result.files if f.action == "removed")
                print(f"    removed {removed} item(s)")
                for note in result.notes:
                    print(f"    {note}")
                for f in result.files:
                    if f.action == "kept" and f.reason:
                        print(f"    kept: {f.path} ({f.reason})")
        if args.yes or unforced:
            manifest.save(manifest_path)
    # v4.14.7 Phase 6: obsolete ~/.agent and home-root ~/.opencode trees. A run
    # narrowed with --integrations is about those platforms only.
    legacy = _prune_legacy(home, args.yes) if requested is None else False
    if (stale or legacy) and not args.yes:
        print("Dry run: nothing was removed. Re-run with --yes to remove the items marked to remove or trim.")
    return 0


def _report_selector_drift(manifest: InstallManifest, args: argparse.Namespace) -> None:
    """Report selector drift separately from content drift, and never as an error.

    Selector drift is when the recorded selectors still resolve, but now resolve
    to a DIFFERENT set than when they were recorded, because the catalog changed
    underneath. A skill added to a module the user selected is not corruption and
    must not be reported as such: nothing is damaged, the user simply has a
    choice to make about whether to pull the new skills in.

    Conflating the two would train users to ignore doctor output, because a
    routine catalog update would start reporting their install as broken.
    """
    recorded = manifest.selection()
    if not recorded:
        return
    requested = recorded.get("requested") or {}
    if not any(requested.get(k) for k in ("profile", "modules", "bundles")):
        return
    try:
        from scripts.lib.installer.selection import (
            SelectionRequest,
            available_from_catalog,
            load_catalog,
            resolve,
        )

        catalog = load_catalog(REPO_ROOT / "data" / "bundles.json")
        available = available_from_catalog(catalog, repo_root=REPO_ROOT)
        fresh = resolve(
            catalog,
            SelectionRequest.from_args(
                profiles=[requested["profile"]] if requested.get("profile") else [],
                modules=requested.get("modules") or [],
                bundles=requested.get("bundles") or [],
            ),
            available,
        )
    except Exception as exc:  # noqa: BLE001
        # Advisory only. A resolver problem must not turn `doctor` into a
        # failure about something the user did not ask it to check.
        if not args.quiet:
            print(f"[doctor:selection] could not re-resolve recorded selectors: {exc}")
        return

    if fresh.hash() == recorded.get("hash"):
        return
    was = set(recorded.get("resolved", {}).get("skills", []))
    now = set(fresh.skills)
    added, removed = sorted(now - was), sorted(was - now)
    if args.json:
        print(json.dumps({
            "selector_drift": True,
            "added": added,
            "removed": removed,
            "recorded_hash": recorded.get("hash"),
            "current_hash": fresh.hash(),
        }))
    elif not args.quiet:
        print(
            "[doctor:selection] the recorded selectors now resolve differently "
            "(catalog changed, not content drift)."
        )
        if added:
            print(f"  would add   : {', '.join(added)}")
        if removed:
            print(f"  would remove: {', '.join(removed)}")
        print("  run `repair` to install into the current resolution.")


def cmd_repair(args: argparse.Namespace) -> int:
    """Re-run install for every integration the manifest reports as drifted
    or missing. Files marked `ok` are left untouched (`unchanged` action).
    """
    target_root = _resolve_target_root(args)
    manifest_path = _manifest_path(target_root)
    if not manifest_path.exists():
        print(
            f"[repair] no manifest at {manifest_path} -- run install first",
            file=sys.stderr,
        )
        return 1
    manifest = InstallManifest.load(manifest_path)
    from scripts.lib.installer.selection import SelectionError

    try:
        # reuse_recorded=True: a repair with no selector must restore the scope
        # the user already chose. Widening to the full catalog here would be the
        # most annoying possible way to lose a focused install, and it would
        # happen at exactly the moment the user was trying to fix something.
        selection = _selection_from_args(args, manifest, reuse_recorded=True)
    except SelectionError as exc:
        print(f"[error:selection] {exc}", file=sys.stderr)
        return exc.exit_code
    ctx = InstallContext(
        repo_root=REPO_ROOT,
        target_root=target_root,
        scope=args.scope,
        explicit_target=bool(getattr(args, "target", None)),
        overwrite=True,
        dry_run=args.dry_run,
        manifest=manifest,
        template_vars={"PROJECT_NAME": args.project_name or target_root.name},
        verbose=not args.quiet,
        selection=selection,
    )
    if not args.dry_run and _selection_payload(selection) != manifest.selection():
        # An explicit selector on repair replaces the recorded request.
        manifest.set_selection(_selection_payload(selection))
    requested = (
        [k.strip() for k in args.integrations.split(",") if k.strip()]
        if args.integrations
        else None
    )
    result = lifecycle_repair(ctx, requested)
    if not args.quiet:
        if not result.files and not result.notes:
            print("[repair] no integrations needed repair")
        else:
            print(f"[repair] {len(result.files)} action(s)")
            for fa in result.files:
                prefix = _ACTION_PREFIX.get(fa.action, "[?]")
                reason = f" ({fa.reason})" if fa.reason else ""
                print(f"  {prefix} {fa.action:<10} {fa.path}{reason}")
            for note in result.notes:
                print(f"  (note) {note}")
    if not args.dry_run:
        manifest.save(manifest_path)
    return 0


def cmd_list_installed(args: argparse.Namespace) -> int:
    """Enumerate what every integration wrote according to the manifest.

    JSON mode dumps the raw `{integration_key: [action_record, ...]}` map;
    text mode prints one line per recorded file.
    """
    target_root = _resolve_target_root(args)
    manifest_path = _manifest_path(target_root)
    if not manifest_path.exists():
        if args.json:
            print(json.dumps({}, indent=2))
        else:
            print(f"(no manifest at {manifest_path})")
        return 0
    manifest = InstallManifest.load(manifest_path)
    data = lifecycle_list_installed(manifest)
    recorded = manifest.selection()
    if args.json:
        # Nested under a key rather than merged, so an existing consumer that
        # iterates the top level as `{key: actions}` does not suddenly find a
        # "selection" entry among the integration keys.
        payload = {"integrations": data, "selection": recorded} if recorded else data
        print(json.dumps(payload, indent=2, default=str))
        return 0
    if recorded:
        req = recorded.get("requested") or {}
        parts = [f"profile={req['profile']}"] if req.get("profile") else []
        if req.get("modules"):
            parts.append("modules=" + ",".join(req["modules"]))
        if req.get("bundles"):
            parts.append("bundles=" + ",".join(req["bundles"]))
        resolved = recorded.get("resolved", {})
        print(
            f"[selection] {'; '.join(parts) or 'full'} -> "
            f"{len(resolved.get('skills', []))} skills, "
            f"{len(resolved.get('commands', []))} commands, "
            f"{len(resolved.get('agents', []))} agents"
        )
    if not data:
        print("(manifest contains no recorded actions)")
        return 0
    for key in sorted(data):
        records = data[key]
        print(f"[{key}] {len(records)} file(s)")
        for rec in records:
            action = str(rec.get("action", "?"))
            prefix = _ACTION_PREFIX.get(action, "[?]")
            print(f"  {prefix} {action:<10} {rec.get('path', '')}")
    return 0


def _nonempty_dir(p: Path) -> bool:
    """True when `p` is a directory containing at least one entry."""
    try:
        return p.is_dir() and any(p.iterdir())
    except OSError:
        return False


def _file_contains(p: Path, needle: str) -> bool:
    """True when file `p` exists and contains `needle`."""
    try:
        return p.is_file() and needle in p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


# The machine-readable single source shared with scripts/verify_platform_contracts.py
# (its `contract_checks`) and the release freshness guard (its `meta`). This
# function reads the `install_verify` block, so the runtime `[verify]` pass and
# the code-vs-contract guard cannot drift apart.
_CONTRACT_JSON = REPO_ROOT / "docs" / "policy" / "platform-read-contracts.json"


def _resolve_contract_path(spec: str, home: Path, target_root: Path) -> Path:
    """Resolve home, project, and configured OpenClaw workspace path tokens."""
    if spec.startswith("~/"):
        return home / spec[2:]
    if spec.startswith("{project}/"):
        return target_root / spec[len("{project}/"):]
    if spec.startswith("{openclaw_workspace}/"):
        from scripts.lib.integrations.openclaw import _configured_workspace

        workspace = _configured_workspace(home / ".openclaw")
        return workspace / spec[len("{openclaw_workspace}/"):]
    return Path(spec)


def _project_root(target_root: Path, home: Path) -> Path | None:
    """The project that ``target_root`` belongs to, or None when it is not in one.

    v4.15.21: verify used to treat whatever folder it ran in as a project, so a
    run from the home folder reported "this project" NEEDS-ACTION lines for
    Antigravity 2.0 and OpenCode that no action could clear. The home folder is
    never a project. Otherwise the nearest folder at or above ``target_root``
    that holds ``.git`` (a directory or a worktree file) is the project root, so
    a subfolder of a repository resolves to its repository; a folder holding a
    ``*.code-workspace`` file is a project on its own. The walk stops at the
    home folder, so a dotfiles repository in the home never adopts it.
    """
    stops = {home}
    try:
        stops.add(Path.home())
        stops = {p.resolve() for p in stops}
        start = target_root.resolve()
        if start in stops:
            return None
        if any(start.glob("*.code-workspace")):
            return start
        for folder in (start, *start.parents):
            if folder in stops:
                return None
            if (folder / ".git").exists():
                return folder
    except OSError:
        return None
    return None


def _is_project_surface(spec: object) -> bool:
    return str(spec).startswith("{project}/")


def _evaluate_surface(surface: dict, home: Path, target_root: Path) -> tuple:
    """Evaluate one JSON surface check into ``(label, ok_bool)``."""
    label = str(surface.get("label", "?"))
    try:
        path = _resolve_contract_path(
            str(surface.get("path", "")), home, target_root
        )
    except (OSError, ValueError):
        return (label, False)
    kind = surface.get("kind")
    if kind == "nonempty_dir":
        ok = _nonempty_dir(path)
    elif kind == "is_file":
        ok = path.is_file()
    elif kind == "file_contains":
        ok = _file_contains(path, str(surface.get("needle", "")))
    else:
        ok = False
    return (label, ok)


def _verify_checks(home: Path, target_root: Path, skipped: list | None = None,
                   integrations: set[str] | None = None) -> list:
    """Build the per-platform read-path checks from the machine-readable single
    source (docs/policy/platform-read-contracts.json, `install_verify`).

    Each entry is ``(platform_label, [(surface, ok_bool), ...], remediation_or_None)``.
    Only platforms whose detect path(s) are present are included, so the report
    reflects what the user actually has installed. Reading the same JSON that the
    code-vs-contract guard (scripts/verify_platform_contracts.py) uses keeps the
    two verifiers from drifting apart. Fail-soft: an unreadable/absent JSON yields
    no checks (the advisory verify then reports no detected platforms).

    When ``target_root`` is not inside a project (see `_project_root`), every
    ``{project}/`` surface is left out; an entry left with no surface is skipped
    and its label appended to ``skipped``, so the caller can say so in one line
    instead of reporting a false NEEDS-ACTION. Inside a project, ``{project}/``
    resolves to the project root.
    """
    try:
        data = json.loads(_CONTRACT_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = data.get("install_verify")
    if not isinstance(entries, list):
        return []
    checks: list = []
    detect_ctx = None
    project = _project_root(target_root, home)
    project_dir = project or target_root
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if integrations is not None and entry.get("selection", entry.get("integration")) not in integrations:
            continue
        entry_surfaces = [s for s in entry.get("surfaces", []) if isinstance(s, dict)]
        if project is None:
            kept = [s for s in entry_surfaces if not _is_project_surface(s.get("path", ""))]
            if len(kept) < len(entry_surfaces) and skipped is not None:
                skipped.append(str(entry.get("label", "?")))
            if entry_surfaces and not kept:
                continue
            entry_surfaces = kept
        integration_key = entry.get("integration")
        spec_integ = None
        if isinstance(integration_key, str):
            try:
                spec_integ = get(integration_key)
            except KeyError:
                spec_integ = None
        if spec_integ is not None and detection_spec(spec_integ) is not None:
            # v4.14.7 Phase 1: a gated platform is detected by the same rule the
            # installer applies, so verify never tells a user to reinstall a
            # platform the installer would then skip as not detected.
            if detect_ctx is None:
                detect_ctx = InstallContext(
                    repo_root=REPO_ROOT,
                    target_root=home,
                    scope="global",
                    explicit_target=True,
                    manifest=InstallManifest.load(_manifest_path(home)),
                )
            detected = detect_platform(detect_ctx, spec_integ).detected
        elif entry.get("label") == "OpenClaw":
            from scripts.lib.integrations.openclaw import _openclaw_is_active

            try:
                detected = _openclaw_is_active(home / ".openclaw")
            except (OSError, ValueError):
                detected = True
        else:
            detected = any(
                _resolve_contract_path(str(d), home, project_dir).exists()
                for d in entry.get("detect", [])
                if isinstance(d, str)
            )
        if not detected:
            continue
        surfaces = [_evaluate_surface(s, home, project_dir) for s in entry_surfaces]
        checks.append((str(entry.get("label", "?")), surfaces, entry.get("remediation")))
    return checks


def cmd_verify(args: argparse.Namespace) -> int:
    """Post-install per-platform read-path verification (advisory; always exit 0).

    For each detected platform, assert the surfaces it actually reads are populated
    and print PASS / NEEDS-ACTION with a remediation hint. This is what turns a
    silent no-op install (wrong path, or a project-only surface like Antigravity's
    .agents/) into a visible, actionable line. Never fails the install.
    """
    home = Path.home()
    target_root = _resolve_target_root(args)

    # v3.16.1 Phase 7.4 -- report the recorded scope first, so a PASS on a
    # focused install is interpretable. The checks themselves need no change:
    # they assert each read path is POPULATED, not that the whole catalog is
    # present, so an intentional exclusion was never going to be penalized.
    # Stating that here is what stops a future editor from "fixing" verify into
    # a completeness check, which would report every focused install as broken.
    try:
        recorded = InstallManifest.load(_manifest_path(target_root)).selection()
    except Exception:  # noqa: BLE001
        recorded = None
    if recorded and not args.quiet:
        req = recorded.get("requested") or {}
        parts = [f"profile={req['profile']}"] if req.get("profile") else []
        if req.get("modules"):
            parts.append("modules=" + ",".join(req["modules"]))
        if req.get("bundles"):
            parts.append("bundles=" + ",".join(req["bundles"]))
        resolved = recorded.get("resolved", {})
        print(
            f"[verify] focused install ({'; '.join(parts) or 'full'}): "
            f"{len(resolved.get('skills', []))} skills, "
            f"{len(resolved.get('commands', []))} commands, "
            f"{len(resolved.get('agents', []))} agents. "
            "Read-path checks below assert each surface is populated, not that "
            "the full catalog is present."
        )

    requested = (getattr(args, "integrations", None) or "all").strip().lower()
    integrations = None if requested == "all" else set(_resolve_integration_keys(requested))
    skipped: list = []
    checks = _verify_checks(home, target_root, skipped, integrations)
    # Printed under --quiet too: it explains why project checks are absent.
    if skipped:
        where = (
            "the home folder"
            if target_root.resolve() == home.resolve()
            else f"{target_root} (no .git at or above it below the home folder, no *.code-workspace)"
        )
        print(
            f"[verify] skipped project checks: {where} is not a project "
            f"({', '.join(skipped)}); run verify inside a project to check them."
        )
    if not checks:
        if not args.quiet:
            print("[verify] no supported platform config dirs detected under home.")
        return 0
    any_action = False
    for platform, surfaces, remediation in checks:
        ok = all(s_ok for _, s_ok in surfaces)
        if not ok:
            any_action = True
        if args.quiet and ok:
            continue
        status = "PASS        " if ok else "NEEDS-ACTION"
        detail = ", ".join(f"{name}:{'ok' if s_ok else 'MISSING'}" for name, s_ok in surfaces)
        print(f"[verify] {status} {platform} -- {detail}")
        if not ok and remediation:
            print(f"             -> {remediation}")
    # Host interpreter check (v4.3.0). Every surface above can be present and
    # correct while the hooks are still inert, because the HOST launches them as
    # `bash <script>` and Nexus-Hub does not control that resolution. A Windows
    # host whose PATH `bash` is the WSL launcher stub exits non-zero with an empty
    # stderr, so the failure is silent at exactly the moment it matters. Reported
    # here rather than raised: an unusable interpreter is a host condition the
    # user fixes on PATH, not an install error, and it must never fail an install
    # that otherwise delivered every file correctly.
    try:
        from scripts.lib.integrations._interpreters import check_all as _check_interpreters

        for status in _check_interpreters():
            if status.usable:
                if not args.quiet:
                    print(f"[verify] PASS         interpreter {status.name} -- {status.resolved}")
                continue
            any_action = True
            print(f"[verify] NEEDS-ACTION interpreter {status.name} -- cannot run a script")
            print(f"             -> {status.detail}")
    except Exception as exc:  # never let a diagnostic break an otherwise good install
        if not args.quiet:
            print(f"[verify] interpreter check skipped: {exc}")

    if not args.quiet:
        print(
            "[verify] all detected platforms surface the catalog."
            if not any_action
            else "[verify] some platforms need action (see the -> hints above)."
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nexus-hub-integrations")
    sub = parser.add_subparsers(dest="cmd", required=True)

    _SELECTION_HELP = (
        "Install-selection selector (v3.16.1). Repeatable and comma-separated "
        "forms are equivalent. No selector installs the full catalog."
    )

    def _add_selection_args(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--profile", help=f"Profile id. {_SELECTION_HELP}")
        parser.add_argument(
            "--modules", action="append", default=[],
            help=f"Capability module id(s). {_SELECTION_HELP}",
        )
        parser.add_argument(
            "--bundles", action="append", default=[],
            help=f"Role bundle id(s). {_SELECTION_HELP}",
        )

    p_list = sub.add_parser("list", help="List registered integrations.")
    p_list.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_list.set_defaults(func=cmd_list)

    p_install = sub.add_parser("install", help="Install one or more integrations.")
    p_install.add_argument("--scope", choices=["global", "workspace"], default="workspace")
    p_install.add_argument("--target", help="Workspace root. Defaults to CWD for workspace scope; for global scope defaults to the user home (~/.nexus-hub lands under it).")
    p_install.add_argument("--integrations", required=True, help="Comma-separated keys, or 'all'.")
    p_install.add_argument(
        "--forced",
        default="",
        help="Comma-separated keys the user named explicitly with --platforms; they bypass detection and are recorded as user-forced.",
    )
    p_install.add_argument("--overwrite", action="store_true")
    p_install.add_argument("--dry-run", action="store_true")
    _add_selection_args(p_install)
    p_install.add_argument("--project-name", help="Template token PROJECT_NAME.")
    p_install.add_argument(
        "--var",
        action="append",
        metavar="KEY=VALUE",
        help="Instruction-template placeholder (repeatable). The installer threads detected values (PRIMARY_LANGUAGE, BUILD_CMD, OS_CONTEXT, ...) this way.",
    )
    p_install.add_argument(
        "--languages",
        help="Comma-separated language list; appends the matching coding-snippet fragment to the instruction file.",
    )
    p_install.add_argument(
        "--instruction-only",
        action="store_true",
        help="Render only the instruction file; skip the catalog tree mirror (the installer copies catalog/ via its own block).",
    )
    p_install.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress informational output. The installer uses this so it can print its own per-platform headers; errors still go to stderr.",
    )
    p_install.add_argument(
        "--remove-legacy-instructions",
        action="append",
        metavar="CONSENT_SHA256",
        help="Remove one candidate legacy instruction span, identified by the consent token a previous install report printed for that exact file state (repeatable). --yes never implies this.",
    )
    p_install.add_argument(
        "--summary-json",
        metavar="PATH",
        help="Write a structured per-platform, per-surface install summary (JSON) to PATH. Populated regardless of --quiet; the installer consumes it to render the per-platform checklist and to group undetected platforms.",
    )
    p_install.set_defaults(func=cmd_install)

    p_legacy = sub.add_parser(
        "legacy-report",
        help="Combine per-platform install summaries into one legacy instruction block report.",
    )
    p_legacy.add_argument("--summaries", required=True, help="Directory of install summary JSON files.")
    p_legacy.add_argument("--token", action="append", help="A consent token the user supplied (repeatable).")
    p_legacy.add_argument("--form", choices=("sh", "ps1"), default="sh", help="Installer flag spelling to print.")
    p_legacy.add_argument(
        "--installer",
        help="Absolute path of the installer that is running; printed in the ready-to-run removal command.",
    )
    p_legacy.set_defaults(func=cmd_legacy_report)

    p_print = sub.add_parser(
        "print-config",
        help="Dump the Markdown readout of what one integration would install.",
    )
    p_print.add_argument("integration", help="Integration key (e.g., claude).")
    p_print.add_argument("--scope", choices=["global", "workspace"], default="workspace")
    p_print.add_argument("--target", help="Workspace root (defaults to CWD).")
    p_print.add_argument("--project-name", help="Template token PROJECT_NAME.")
    p_print.add_argument(
        "--var",
        action="append",
        metavar="KEY=VALUE",
        help="Instruction-template placeholder (repeatable).",
    )
    p_print.add_argument(
        "--languages",
        help="Comma-separated language list for coding-snippet append.",
    )
    p_print.set_defaults(func=cmd_print_config)

    p_check = sub.add_parser(
        "check",
        help="Dry-run every integration; exit non-zero if anything would change.",
    )
    p_check.add_argument("--scope", choices=["global", "workspace"], default="workspace")
    p_check.add_argument("--target", help="Workspace root (defaults to CWD).")
    p_check.add_argument("--integrations", help="Comma-separated keys, or 'all'. Default: all.")
    p_check.add_argument("--project-name", help="Template token PROJECT_NAME.")
    p_check.add_argument("--quiet", action="store_true")
    p_check.set_defaults(func=cmd_check)

    p_init = sub.add_parser(
        "init",
        help="Bootstrap project-local surfaces (Cursor rules, Claude settings stub, ...).",
    )
    p_init.add_argument(
        "--target",
        help="Project root (defaults to CWD).",
    )
    p_init.add_argument("--overwrite", action="store_true")
    p_init.add_argument("--dry-run", action="store_true")
    p_init.add_argument("--project-name", help="Template token PROJECT_NAME.")
    p_init.add_argument("--quiet", action="store_true")
    p_init.set_defaults(func=cmd_init)

    p_teardown = sub.add_parser("teardown", help="Remove integration files based on the manifest.")
    p_teardown.add_argument("--target", required=True)
    p_teardown.add_argument("--integrations", help="Comma-separated keys; default: all tracked.")
    p_teardown.add_argument("--dry-run", action="store_true")
    p_teardown.set_defaults(func=cmd_teardown)

    # v2.3.0 / Phase 4 / T010 lifecycle subcommands.
    p_doctor = sub.add_parser(
        "doctor",
        help="Diagnose drift / missing managed files against the install manifest.",
    )
    p_doctor.add_argument("--target", help="Workspace root (defaults to CWD).")
    p_doctor.add_argument(
        "--integrations",
        help="Comma-separated keys; default: every integration in the manifest.",
    )
    p_doctor.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_doctor.add_argument("--quiet", action="store_true")
    p_doctor.set_defaults(func=cmd_doctor)

    p_prune = sub.add_parser(
        "prune-undetected",
        help="Preview, then with --yes remove, Nexus-Hub files left for tools that are not installed.",
    )
    p_prune.add_argument("--target", help="Home folder to evaluate (default: the user home).")
    p_prune.add_argument("--integrations", help="Comma-separated keys; default: every gated platform.")
    p_prune.add_argument("--yes", action="store_true", help="Remove; without it the command only previews.")
    p_prune.add_argument("--unforce", default="", help="Comma-separated keys whose explicit --platforms choice to clear first.")
    p_prune.set_defaults(func=cmd_prune_undetected)

    p_repair = sub.add_parser(
        "repair",
        help="Re-install integrations that doctor reports as drifted or missing.",
    )
    p_repair.add_argument("--scope", choices=["global", "workspace"], default="workspace")
    p_repair.add_argument("--target", help="Workspace root (defaults to CWD).")
    p_repair.add_argument(
        "--integrations",
        help="Comma-separated keys; default: every integration in the manifest.",
    )
    p_repair.add_argument("--project-name", help="Template token PROJECT_NAME.")
    p_repair.add_argument("--dry-run", action="store_true")
    _add_selection_args(p_repair)
    p_repair.add_argument("--quiet", action="store_true")
    p_repair.set_defaults(func=cmd_repair)

    p_list_installed = sub.add_parser(
        "list-installed",
        help="Enumerate the files recorded in the install manifest.",
    )
    p_list_installed.add_argument("--target", help="Workspace root (defaults to CWD).")
    p_list_installed.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_list_installed.set_defaults(func=cmd_list_installed)

    p_verify = sub.add_parser(
        "verify",
        help="Post-install per-platform read-path check: PASS / NEEDS-ACTION (advisory).",
    )
    p_verify.add_argument("--target", help="Project root for the .agents/ project-surface check (defaults to CWD).")
    p_verify.add_argument("--integrations", help="Comma-separated integration keys to check. Defaults to all detected.")
    p_verify.add_argument("--quiet", action="store_true", help="Print only NEEDS-ACTION lines.")
    p_verify.set_defaults(func=cmd_verify)

    return parser


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ManifestLockTimeout as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
