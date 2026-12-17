"""Profile definitions: what each profile runs, expressed as data.

A profile is an ordered list of groups; a group is an ordered list of commands.
Nothing here executes anything -- `run.py` does that -- so a test can assert the
CONTENTS of a profile in microseconds without paying for a real run. That
separation is the reason `--list` exists and is cheap.

Two rules govern what may appear here:

1. **Reuse, never reimplement.** Every command must already be a repository
   command a developer can run by hand. A profile that reimplements a validator
   has created a second source of truth, which is the exact defect the engine
   exists to remove.
2. **Host differences are explicit.** A command that only makes sense on one
   platform declares it in `platforms`, rather than being silently skipped by a
   `shutil.which` check somewhere. A skip nobody can see is indistinguishable
   from a pass.
"""

from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

#: The repository root, for shard lists derived from files on disk.
REPO_ROOT = Path(__file__).resolve().parents[2]

#: Host classes a command can be scoped to. `posix` is the union of linux and
#: macos, kept because most shell tooling cares about that boundary rather than
#: about the specific kernel.
PLATFORMS = ("linux", "macos", "windows")

#: The interpreter running this engine. Using `sys.executable` rather than the
#: bare string "python" matters on Windows, where "python" can resolve to the
#: Microsoft Store shim, and inside a virtualenv, where it can resolve outside
#: the environment that has the test dependencies installed.
PY = sys.executable

#: PowerShell interpreter, preferring cross-platform pwsh 7 and falling back to
#: Windows PowerShell 5.1. Resolving the INTERPRETER is not the same thing as
#: skipping a check: when neither is present the name below stays unresolvable
#: and the command reports MISSING, which is a visible failure rather than a
#: silent pass. The platform profile genuinely requires a PowerShell.
PWSH = "pwsh" if shutil.which("pwsh") else "powershell"


@dataclass(frozen=True)
class Command:
    """One executable step.

    `argv` is a list, never a shell string: the engine never invokes a shell, so
    a path containing a space cannot be re-split and a value cannot be
    interpreted as an operator. Nexus-Hub lives under a OneDrive path with a
    space in it, so this is a live concern rather than a theoretical one.
    """

    name: str
    argv: Sequence[str]
    #: Working directory relative to the repository root. "." is the root.
    cwd: str = "."
    #: Seconds. A command that hangs must FAIL, not wait forever.
    timeout: int = 900
    #: Restrict to these host classes. Empty means every host.
    platforms: tuple[str, ...] = ()
    #: A failure is reported but does not fail the group or the run.
    advisory: bool = False
    #: An unavailable optional vendor CLI is a visible skip, never a silent pass.
    skip_if_missing: bool = False
    #: Extra environment for this command only.
    env: Mapping[str, str] = field(default_factory=dict)
    #: Per-host-class timeout overrides in seconds; `timeout` applies elsewhere.
    #: Use only with a recorded measurement on that host class.
    platform_timeouts: Mapping[str, int] = field(default_factory=dict)

    def runs_on(self, platform: str) -> bool:
        return not self.platforms or platform in self.platforms

    def timeout_on(self, platform: str) -> int:
        return self.platform_timeouts.get(platform, self.timeout)


@dataclass(frozen=True)
class Group:
    """An ordered set of commands sharing a change-scope key.

    `scope_key` names the `change_scope` group that makes this group relevant.
    `None` means always relevant. A group is only ever SKIPPED with a recorded
    reason; it is never silently dropped.
    """

    name: str
    commands: Sequence[Command]
    scope_key: str | None = None
    #: When true, a failure here stops the profile. Use for cheap gates whose
    #: failure makes every later result meaningless (a catalog that will not
    #: parse, say). Everything else keeps running so one run reports every
    #: independent failure instead of only the first.
    blocking: bool = False
    #: Run only when named by --only; use for provisioned tools such as Chromium.
    explicit_only: bool = False
    #: Shard family. `--only <family>` selects every member in profile order, so
    #: the workflow names a shard set once and the profile owns its membership.
    #: A family name is never also a group name (`run.py` rejects that).
    family: str | None = None


def _py(name: str, *args: str, **kw) -> Command:
    """A repository Python script, run with the current interpreter."""
    script = args[0] if args and args[0].endswith(".py") else f"scripts/{name}.py"
    argv = [PY, script, *args[1:]] if args and args[0].endswith(".py") else [PY, script, *args]
    return Command(name=name, argv=argv, **kw)


def _pytest(name: str, target: str, *extra: str, cwd: str = ".", **kw) -> Command:
    return Command(name=name, argv=[PY, "-m", "pytest", target, "-q", *extra], cwd=cwd, **kw)


def _local_src_env(*paths: str) -> dict[str, str]:
    """Build an isolated, host-correct import path for a src-layout command."""
    return {"PYTHONPATH": os.pathsep.join(paths)}


# ---------------------------------------------------------------------------
# Groups
# ---------------------------------------------------------------------------

CATALOG_PARSE = Group(
    name="catalog-parse",
    blocking=True,  # nothing downstream means anything if the catalog will not load
    commands=(
        Command(
            name="skills.json parses",
            argv=[PY, "-c", "import json;json.load(open('data/skills.json',encoding='utf-8'))"],
            timeout=60,
        ),
        Command(
            name="bundles.json parses",
            argv=[PY, "-c", "import json;json.load(open('data/bundles.json',encoding='utf-8'))"],
            timeout=60,
        ),
        Command(
            name="workflows.json parses",
            argv=[PY, "-c", "import json;json.load(open('data/workflows.json',encoding='utf-8'))"],
            timeout=60,
        ),
        Command(
            name="templates.json parses",
            argv=[PY, "-c", "import json;json.load(open('data/templates.json',encoding='utf-8'))"],
            timeout=60,
        ),
    ),
)

HYGIENE = Group(
    name="hygiene",
    commands=(
        _py("check_commit_attribution", "--head", "--root", ".", timeout=120),
        _py("validate_unicode_safety", "--strict", timeout=300),
        _py("check_american_spelling", timeout=120),
        _py("validate_no_personal_paths", timeout=300),
        _py("check_merge_conflict_markers", timeout=120),
        _py("check_docs_conventions", timeout=300),
        _py("validate_doc_budgets", timeout=120),
        _py("check_memory_integration_budget", timeout=120),
        # v4.15.10: the checker's copy of the approval-mode table must equal
        # docs/policy/approval-modes.json (the one owner).
        _py("build_approval_modes", "--check", timeout=120),
    ),
)

# Every instruction line Nexus-Hub ever shipped, hashed for the legacy-span
# detector. Unscoped because a template or skill-index edit anywhere must fail
# the gate until the set is regenerated. Needs full history (CI clones with
# fetch-depth 0 for the attribution check).
LEGACY_FINGERPRINTS = Group(
    name="legacy-fingerprints",
    commands=(
        _py("build_legacy_fingerprints", "--check", timeout=120),
        # v4.14.7: every file Nexus-Hub wrote into the obsolete ~/.agent and
        # home-root ~/.opencode layouts. Its source ranges are closed history,
        # so it drifts only if the builder itself changes.
        _py("build_legacy_layout_fingerprints", "--check", timeout=120),
    ),
)

CATALOG = Group(
    name="catalog",
    scope_key="catalog",
    commands=(
        _py("validate_skills", "--bundles-only", timeout=600),
        _py("check_agentskills_conformance", timeout=300),
        _py("build_framework_coverage", "--check", timeout=300),
        _py("run_trigger_evals", "--gate", timeout=600),
        _py("check_registry_entries", "--check", "--strict", timeout=300),
        _py(
            "scan_skill_security",
            "catalog/skills",
            "catalog/mcp-configs",
            "--fail-on",
            "high",
            "--format",
            "sarif",
            "--output",
            "reports/skill-security.sarif",
            timeout=600,
        ),
    ),
)

SECURITY = Group(
    name="security",
    commands=(
        _py("scan_supply_chain_iocs", timeout=300),
        _py("validate_permission_baseline", timeout=120),
        _py("check_no_outbound", timeout=120),
    ),
)

WORKFLOWS = Group(
    name="workflows",
    scope_key="workflows",
    commands=(
        _py("validate_workflow_security", timeout=300),
        _py("check_required_check_coverage", timeout=120),
    ),
)

# v4.15.21: every README and guide claim carries a promise marker matched to a
# registry entry whose check CI collects on each operating system it names.
# Unscoped on purpose: a README, guide, test or workflow edit can each break the
# pairing, and the guard reads them all in about a second.
PROMISES = Group(
    name="promises",
    commands=(_py("check_promise_registry", timeout=120),),
)

# CI's `report` job selects this after downloading every profile's reports: it
# records each promise's last outcome in reports/promise-results.json, which the
# aggregate artifact carries. Explicit-only because it reads CI artifacts.
PROMISE_RESULTS = Group(
    name="promise-results",
    explicit_only=True,
    commands=(
        _py(
            "check_promise_registry",
            "--results",
            "reports/inputs",
            "--results-out",
            "reports/promise-results.json",
            timeout=120,
        ),
    ),
)

CLAUDE_PLUGIN = Group(
    name="claude-plugin",
    commands=(
        Command(
            name="claude plugin validate",
            argv=["claude", "plugin", "validate", "."],
            timeout=120,
            skip_if_missing=True,
        ),
    ),
)

PLATFORM_CONTRACTS = Group(
    name="platform-contracts",
    scope_key="platforms",
    commands=(
        _py("check_installer_parity", timeout=300),
        _py("check_base_template_parity", timeout=120),
        _pytest("instruction-contracts", "tests/validators/test_communication_contract_rollout.py", timeout=120),
        _py("verify_platform_contracts", timeout=300),
        _py("check_platform_contract_freshness", timeout=120),
        _py("sync_platform_defaults", "--check", timeout=120),
        _py("verify_model_prompting_profiles", timeout=300),
    ),
)

DOCS = Group(
    name="docs",
    scope_key="docs",
    commands=(
        _py("check_doc_colocation", timeout=300),
        _py("validate_solution_frontmatter", timeout=120),
        _py("check_incident_notes", timeout=120),
        _py("validate_decision_records", timeout=120),
        # v4.4.2: the guide may not carry a hand-typed catalog count; every count is a
        # data-count marker stamped from data/ and catalog/, and this is the drift gate.
        _py("stamp_guide_counts", "--check", timeout=120),
        # v4.13.10: both guide pages inline the sources in guides/website/shared/ and src/,
        # and training.html inlines the bundled model map. A hand edit inside a stamped
        # region, or a source edited without restamping, drifts silently; these are the gates.
        _py("stamp_guide_shared", "--check", timeout=120),
        _py("stamp_training_models", "--check", timeout=120),
        _py("check_memory_provenance", timeout=120),
        # v4.11.0: the living handbooks are generated, so an edit to the builder
        # silently invalidates them - the same sources stop producing the same
        # bytes. This is read-only and hash-only: it launches no browser and
        # runs in about a second, so it costs the docs group nothing and is a
        # hard gate. It was unwired until Phase 7, and in that window both
        # repository handbooks went stale against two Phase 6 builder fixes
        # without anything reporting it.
        Command(
            name="check_handbooks",
            argv=[
                PY,
                "catalog/skills/documentation/technical-documentation/scripts/check_handbooks.py",
            ],
            timeout=300,
        ),
        # Advisory by design: archiving repairs references repo-wide, so it
        # belongs in a reviewed pass. A hard gate here would stop an unrelated
        # release the moment a minor version aged out.
        _py("check_docs_retention", advisory=True, timeout=120),
    ),
)

VERSION = Group(
    name="version",
    commands=(_py("check_version_sync", timeout=120),),
)

# Windows full guide owners are complementary; new files stay in the rest command.
# Complementary quarters of tests/validators by file name: test_a* to test_c*
# except test_co*; test_co*; test_d* to test_o*; test_p* to test_z*. The
# Windows platform jobs further split the d-o quarter into test_d* to test_l*,
# test_m* to test_o* except test_minor_e*, and test_minor_e* (the native
# execution family).
# Shard A collects tests/validators/test_a* to test_c* by glob, so a new file there (such as
# test_approval_reply_classifier.py, v4.15.30) needs no list entry; the collection guards confirm it.
VALIDATORS_SHARD_A_IGNORES = ("--ignore-glob=*/test_co*", "--ignore-glob=*/test_[d-z]*")
VALIDATORS_SHARD_B_IGNORES = ("--ignore-glob=*/test_[!c]*", "--ignore-glob=*/test_c[!o]*")
VALIDATORS_SHARD_C_IGNORES = ("--ignore-glob=*/test_[!d-o]*",)
VALIDATORS_SHARD_DL_IGNORES = ("--ignore-glob=*/test_[!d-l]*",)
VALIDATORS_SHARD_M_IGNORES = ("--ignore-glob=*/test_[!m-o]*", "--ignore-glob=*/test_minor_*")
# The rest of the test_minor_* family (amendment, entry, scope), moved out of
# m-o into windows-validators-5; the minor-execution files keep their own job.
VALIDATORS_SHARD_MINOR_REST_IGNORES = (
    "--ignore-glob=*/test_[!m]*",
    "--ignore-glob=*/test_m[!i]*",
    "--ignore-glob=*/test_mi[!n]*",
    "--ignore-glob=*/test_min[!o]*",
    "--ignore-glob=*/test_mino[!r]*",
    "--ignore-glob=*/test_minor[!_]*",
    "--ignore-glob=*/test_minor_e*",
)
VALIDATORS_SHARD_E_IGNORES = (
    "--ignore-glob=*/test_[!m]*",
    "--ignore-glob=*/test_m[!i]*",
    "--ignore-glob=*/test_mi[!n]*",
    "--ignore-glob=*/test_min[!o]*",
    "--ignore-glob=*/test_mino[!r]*",
    "--ignore-glob=*/test_minor[!_]*",
    "--ignore-glob=*/test_minor_[!e]*",
)
VALIDATORS_SHARD_D_IGNORES = ("--ignore-glob=*/test_[!p-z]*",)
# The Windows p-z shard without the v4.15 authority bridge files, which run as
# their own shard (test_v415*) in a fifth job.
VALIDATORS_SHARD_P_IGNORES = (*VALIDATORS_SHARD_D_IGNORES, "--ignore-glob=*/test_v415*")
VALIDATORS_SHARD_V415_IGNORES = (
    "--ignore-glob=*/test_[!v]*",
    "--ignore-glob=*/test_v[!4]*",
    "--ignore-glob=*/test_v4[!1]*",
    "--ignore-glob=*/test_v41[!5]*",
)


FULL_WINDOWS_GUIDE_FILES = (
    "tests/guides/test_training_game_engine.py",
    "tests/guides/test_page_openings_and_outline.py",
    "tests/guides/test_training_reward_mockup.py",
    "tests/guides/test_models_learning_lab.py",
)

# The hook suite runs as two shards so each Linux and Windows job stays far below
# the 60-minute cap, and CI jobs are split, never given a longer timeout. The four
# heavy files are the PowerShell-sibling tests: each launches a .ps1 variant per
# case, which dominates wall time on both hosts. Estimated cost per file is the
# local pytest time plus 0.75 s per variant skipped locally for lack of
# PowerShell; summed over the suite that gives 1232 s against the 1236 s measured
# in CI (run 43457589235, `tests-hooks`), and the heavy four come to about 621 s
# of it. Everything else, including any hook test file added later, falls into
# the catch-all shard because it ignores the heavy files instead of listing the
# rest. tests/validators/test_ci_partition_proof.py proves the split by
# collection. The scope key is shared with the tests family on purpose.
HOOK_TESTS_ROOT = "catalog/hooks/tests"
HOOK_HEAVY_FILES = (
    f"{HOOK_TESTS_ROOT}/test_hook_sibling_parity.py",
    f"{HOOK_TESTS_ROOT}/test_git_guardrails.py",
    f"{HOOK_TESTS_ROOT}/test_user_edit_guard.py",
    f"{HOOK_TESTS_ROOT}/test_settings_guardrail_switches.py",
    # v4.15.10: about 70 PowerShell launches (the .ps1 half of each case).
    f"{HOOK_TESTS_ROOT}/test_approval_mode_guard.py",
)
_HOOK_REST_IGNORES = tuple(f"--ignore={path}" for path in HOOK_HEAVY_FILES)


def _hook_shard(name: str, junit: str, *args: str, **kw) -> Command:
    """A hook-suite shard that also writes a JUnit file, for per-shard rebalancing."""
    return _pytest(name, *args, f"--junitxml=reports/junit/{junit}.xml", **kw)


# These are enforceable CI safety bounds, not local performance SLOs. A contended
# workstation may exceed them; do not tune shared limits from that observation.
# Recalibrate only from quiet CI measurements. Exception, approved in v4.13.11:
# a Windows-only override (hook-tests 2400 s from a 2096.9 s run, v4.13.9 WN-38),
# kept on each shard. Linux and macOS keep the shared cap.
HOOK_TESTS_HEAVY = Group(
    name="hook-tests-heavy",
    scope_key="tests",
    family="hook-tests",
    commands=(
        _hook_shard(
            "hook-tests-heavy",
            "hook-tests-heavy",
            *HOOK_HEAVY_FILES,
            timeout=1800,
            platform_timeouts={"windows": 2400},
        ),
    ),
)

HOOK_TESTS_REST = Group(
    name="hook-tests-rest",
    scope_key="tests",
    family="hook-tests",
    commands=(
        _hook_shard(
            "hook-tests-rest",
            "hook-tests-rest",
            HOOK_TESTS_ROOT,
            *_HOOK_REST_IGNORES,
            timeout=1800,
            platform_timeouts={"windows": 2400},
        ),
    ),
)

HOOK_TESTS_SHARDS = (HOOK_TESTS_HEAVY, HOOK_TESTS_REST)

TESTS_CORE = Group(
    name="tests-core",
    scope_key="tests",
    family="tests",
    commands=(
        # Keep the repository corpus complete but split it at stable ownership
        # boundaries. The former monolith could time out after an hour while
        # naming only a percentage; these partitions retain every collected
        # root/domain target and identify the slow owner without raising a cap.
        _pytest("repo-tests-skills", "tests/skills", timeout=2700),
        _pytest("repo-tests-installer", "tests/installer", timeout=1800),
        _pytest(
            "repo-tests-integrations-platform-a",
            "tests/integrations/test_aider_windsurf.py",
            "tests/integrations/test_antigravity.py",
            "tests/integrations/test_antigravity_commands.py",
            "tests/integrations/test_antigravity_editor_defaults.py",
            "tests/integrations/test_codex.py",
            "tests/integrations/test_codex_invocation_policy.py",
            "tests/integrations/test_codex_native.py",
            "tests/integrations/test_consult.py",
            "tests/integrations/test_gemini_cli_workspace.py",
            timeout=1800,
        ),
        _pytest(
            "repo-tests-integrations-platform-b",
            "tests/integrations/test_copilot_hermes_native.py",
            "tests/integrations/test_copilot_skills_surface.py",
            "tests/integrations/test_cursor.py",
            "tests/integrations/test_hermes.py",
            "tests/integrations/test_kimi_native.py",
            "tests/integrations/test_kimi_qwen_openclaw.py",
            "tests/integrations/test_opencode.py",
            timeout=1800,
        ),
        _pytest(
            "repo-tests-integrations-adapter-contracts",
            "tests/integrations/test_agent_model_delivery.py",
            "tests/integrations/test_base_writeresult.py",
            "tests/integrations/test_catalog_adapters.py",
            "tests/integrations/test_contract.py",
            "tests/integrations/test_cross_platform_flatten.py",
            "tests/integrations/test_global_command_surface.py",
            "tests/integrations/test_owned_root_preflight.py",
            "tests/integrations/test_skill_path_provider_order.py",
            "tests/integrations/test_windows_long_paths.py",
            platforms=("linux", "macos"),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-integrations-adapter-contracts-contract (Windows full)",
            "tests/integrations/test_contract.py",
            platforms=("windows",),
            timeout=2700,
        ),
        _pytest(
            "repo-tests-integrations-adapter-contracts-delivery-surface (Windows full)",
            "tests/integrations/test_agent_model_delivery.py",
            "tests/integrations/test_base_writeresult.py",
            "tests/integrations/test_catalog_adapters.py",
            "tests/integrations/test_cross_platform_flatten.py",
            "tests/integrations/test_global_command_surface.py",
            "tests/integrations/test_owned_root_preflight.py",
            "tests/integrations/test_skill_path_provider_order.py",
            "tests/integrations/test_windows_long_paths.py",
            platforms=("windows",),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-integrations-repository-contracts",
            "tests/integrations/test_harness_audit.py",
            "tests/integrations/test_harness_pairing_contract.py",
            "tests/integrations/test_harness_pairings.py",
            "tests/integrations/test_manifest_log_cap.py",
            "tests/integrations/test_nexus_ai_version.py",
            "tests/integrations/test_registry.py",
            "tests/integrations/test_result.py",
            "tests/integrations/test_runner_target_root.py",
            timeout=1800,
        ),
        _pytest(
            "repo-tests-integrations-install",
            "tests/integrations/test_completion_gate_registration.py",
            "tests/integrations/test_completion_plugins.py",
            "tests/integrations/test_hooks_supported_gate.py",
            "tests/integrations/test_implementation_reconciliation.py",
            "tests/integrations/test_implementation_state_hook.py",
            "tests/integrations/test_native_owner_continuation.py",
            "tests/integrations/test_install_summary.py",
            "tests/integrations/test_install_workspace.py",
            "tests/integrations/test_legacy_cleanups.py",
            "tests/integrations/test_legacy_instruction_block_cleanup.py",
            "tests/integrations/test_markdown_integration.py",
            "tests/integrations/test_owned_file_modes.py",
            "tests/integrations/test_parity_with_legacy_installer.py",
            "tests/integrations/test_template_includes.py",
            "tests/integrations/test_skill_index_pointer.py",
            "tests/integrations/test_usage_guard_delivery.py",
            "tests/integrations/test_notify_contract_guard.py",
            "tests/integrations/test_notify_helper_delivery.py",
            "tests/integrations/test_status_reporting.py",
            "tests/integrations/test_progress_verbatim_rule.py",
            timeout=1800,
        ),
        _pytest(
            "repo-tests-integrations-lifecycle",
            "tests/integrations/test_detection.py",
            "tests/integrations/test_lifecycle.py",
            "tests/integrations/test_lifecycle_block_rendering.py",
            "tests/integrations/test_retired_items.py",
            "tests/integrations/test_selective_install.py",
            "tests/integrations/test_settings_hooks.py",
            "tests/integrations/test_stale_surfaces.py",
            "tests/integrations/test_teardown.py",
            timeout=1800,
        ),
        # The map CLI test imports nexus_code_search, which resolves only with the
        # extension's src on the path (registered in v4.13.11, AR-08).
        _pytest(
            "repo-tests-integrations-map",
            "tests/integrations/test_map_cli.py",
            timeout=900,
            env=_local_src_env("extensions/nexus-code-search/src"),
        ),
        _pytest("repo-tests-plans", "tests/plans", timeout=900),
        # Added in v4.14.6 (settings engine): no profile collected this root, so on
        # every operating system the read-side tests ran only by hand. The Windows
        # validator --ignore-glob quarters below target tests/validators only and
        # neither drop nor double-count this root.
        _pytest("repo-tests-settings-control", "tests/settings_control", timeout=900),
        _pytest(
            "repo-tests-ci",
            "tests/ci",
            "--cov=scripts.ci",
            "--cov-report=xml:reports/coverage-ci.xml",
            timeout=900,
        ),
        _pytest("repo-tests-guides", "tests/guides", platforms=("linux", "macos"), timeout=1800),
        _pytest(
            "repo-tests-guides-heavy (Windows full)",
            *FULL_WINDOWS_GUIDE_FILES,
            platforms=("windows",),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-guides-rest (Windows full)",
            "tests/guides",
            *(f"--ignore={path}" for path in FULL_WINDOWS_GUIDE_FILES),
            platforms=("windows",),
            timeout=1800,
        ),
    ),
)

# Split from TESTS_CORE so the governance corpus (1041 s of the 1704 s `tests`
# job, measured in run 43457589235) runs on its own runners. The two commands
# below partition the former `repo-tests-governance` roots: tests/validators here,
# everything else in TESTS_GOVERNANCE. tests/validators/test_ci_partition_proof.py
# proves by collection that nothing is dropped or run twice.
# Fixed Windows full targets; future files stay in their original family remainder.
FULL_WINDOWS_VALIDATORS_C_FILES = (
    "tests/validators/test_canonical_tokens.py",
    "tests/validators/test_capture_demo.py",
    "tests/validators/test_check_american_spelling.py",
    "tests/validators/test_check_base_template_parity.py",
    "tests/validators/test_check_doc_colocation.py",
    "tests/validators/test_check_docs_conventions.py",
    "tests/validators/test_check_docs_retention.py",
    "tests/validators/test_check_incident_notes.py",
    "tests/validators/test_check_installer_parity.py",
    "tests/validators/test_check_memory_integration_budget.py",
    "tests/validators/test_check_memory_provenance.py",
    "tests/validators/test_check_minor_actions.py",
    "tests/validators/test_check_model_prompting_freshness.py",
    "tests/validators/test_check_no_outbound.py",
    "tests/validators/test_check_platform_contract_freshness.py",
    "tests/validators/test_check_python_floor.py",
    "tests/validators/test_check_registry_entries.py",
    "tests/validators/test_check_release_capability_docs.py",
    "tests/validators/test_check_release_preconditions.py",
    "tests/validators/test_check_required_check_coverage.py",
    "tests/validators/test_check_version_sync.py",
    "tests/validators/test_checker_budget_observations.py",
    "tests/validators/test_ci_changes_classifier.py",
    "tests/validators/test_ci_partition_proof.py",
    "tests/validators/test_ci_required_gate.py",
    "tests/validators/test_ci_workflow_contract.py",
    "tests/validators/test_claude_plugin_manifests.py",
    "tests/validators/test_cleanup_merged.py",
)
FULL_WINDOWS_VALIDATORS_DL_FILES = (
    "tests/validators/test_declared_member_rules.py",
    "tests/validators/test_decline_evaluation_flow.py",
    "tests/validators/test_devlog_index_format.py",
    "tests/validators/test_docs_layout_prescription.py",
    "tests/validators/test_egress_redaction_boundaries.py",
    "tests/validators/test_end_of_task_rule.py",
    "tests/validators/test_enumerate_plan_queue.py",
    "tests/validators/test_eval_harness_cli_flags.py",
    "tests/validators/test_followon_patch_provenance.py",
    "tests/validators/test_framework_field_shape.py",
    "tests/validators/test_framework_standards_files.py",
    "tests/validators/test_fulfilled_native_requests.py",
    "tests/validators/test_generate_release_changelog.py",
    "tests/validators/test_goal_restatements.py",
    "tests/validators/test_historical_authority.py",
    "tests/validators/test_historical_reconciliation.py",
    "tests/validators/test_historical_scope_supplement.py",
    "tests/validators/test_import_skills.py",
    "tests/validators/test_interpreter_resolution.py",
    "tests/validators/test_invocation_policy.py",
    "tests/validators/test_legacy_blocker_resolution.py",
    "tests/validators/test_legacy_fingerprints.py",
    "tests/validators/test_legacy_gap_provenance.py",
    "tests/validators/test_legacy_instruction_block.py",
    "tests/validators/test_loop_engineering_bundle.py",
)
FULL_WINDOWS_VALIDATORS_E_FILES = (
    "tests/validators/test_minor_entry_replan_step.py",
    "tests/validators/test_minor_execution_history.py",
    "tests/validators/test_minor_execution_lifecycle.py",
    "tests/validators/test_minor_execution_permission.py",
    "tests/validators/test_minor_execution_started.py",
)
FULL_WINDOWS_VALIDATORS_PR_FILES = (
    "tests/validators/test_patch_migration_identity.py",
    "tests/validators/test_plan_amendment.py",
    "tests/validators/test_plan_carry_and_archive.py",
    "tests/validators/test_plan_closure_classes.py",
    "tests/validators/test_plan_queue_status.py",
    "tests/validators/test_plan_rebind.py",
    "tests/validators/test_plan_rebind_credentials.py",
    "tests/validators/test_plan_rebind_merge_twin.py",
    "tests/validators/test_plan_rebind_review.py",
    "tests/validators/test_plan_renumber_references.py",
    "tests/validators/test_plan_status.py",
    "tests/validators/test_plan_worktree_isolation.py",
    "tests/validators/test_planned_followon_gaps.py",
    "tests/validators/test_platform_defaults_levers.py",
    "tests/validators/test_platform_defaults_seeding.py",
    "tests/validators/test_private_request_paths.py",
    "tests/validators/test_process_policy.py",
    "tests/validators/test_record_discovery_batch.py",
    "tests/validators/test_recorded_followon_gaps.py",
    "tests/validators/test_registry_consistency.py",
    "tests/validators/test_release_runs_canonicalize.py",
    "tests/validators/test_repo_host.py",
    "tests/validators/test_review_grouping_coverage.py",
    "tests/validators/test_run_plan.py",
    "tests/validators/test_run_trigger_evals.py",
    "tests/validators/test_task_status_start_ancestry.py",
)

TESTS_VALIDATORS = Group(
    name="tests-validators",
    scope_key="tests",
    family="tests",
    commands=(
        _pytest(
            "repo-tests-governance-validators",
            "tests/validators",
            timeout=2700,
            platforms=("linux", "macos"),
        ),
        # Isolate current heavy files; retain one original-family catch-all with exact root exclusions.
        _pytest(
            "repo-tests-governance-validators-a-c-check-plan (Windows full)",
            "tests/validators/test_check_plan_completion.py",
            platforms=("windows",),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-governance-validators-a-c-c-files (Windows full)",
            *FULL_WINDOWS_VALIDATORS_C_FILES,
            platforms=("windows",),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-governance-validators-a-c-rest (Windows full)",
            "tests/validators",
            *VALIDATORS_SHARD_A_IGNORES,
            "--ignore=tests/validators/test_check_plan_completion.py",
            *(f"--ignore={path}" for path in FULL_WINDOWS_VALIDATORS_C_FILES),
            platforms=("windows",),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-governance-validators-co-minor-record (Windows full)",
            "tests/validators/test_completion_minor_record.py",
            platforms=("windows",),
            timeout=2400,
        ),
        _pytest(
            "repo-tests-governance-validators-co-minor-verdict (Windows full)",
            "tests/validators/test_completion_minor_verdict.py",
            platforms=("windows",),
            timeout=2400,
        ),
        _pytest(
            "repo-tests-governance-validators-co-rest (Windows full)",
            "tests/validators",
            *VALIDATORS_SHARD_B_IGNORES,
            "--ignore=tests/validators/test_completion_minor_record.py",
            "--ignore=tests/validators/test_completion_minor_verdict.py",
            platforms=("windows",),
            timeout=2400,
        ),
        _pytest(
            "repo-tests-governance-validators-d-o-gap-migration (Windows full)",
            "tests/validators/test_gap_migration_and_archive.py",
            platforms=("windows",),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-governance-validators-d-o-d-l-files (Windows full)",
            *FULL_WINDOWS_VALIDATORS_DL_FILES,
            platforms=("windows",),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-governance-validators-d-o-m5 (Windows full)",
            "tests/validators/test_m5_manifest_permission.py",
            platforms=("windows",),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-governance-validators-d-o-member (Windows full)",
            "tests/validators/test_member_archive.py",
            "tests/validators/test_member_checkpoint_reconciliation.py",
            "tests/validators/test_merged_scope_supplement.py",
            platforms=("windows",),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-governance-validators-d-o-minor-execution-files (Windows full)",
            *FULL_WINDOWS_VALIDATORS_E_FILES,
            platforms=("windows",),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-governance-validators-d-o-rest (Windows full)",
            "tests/validators",
            *VALIDATORS_SHARD_C_IGNORES,
            "--ignore=tests/validators/test_gap_migration_and_archive.py",
            "--ignore=tests/validators/test_m5_manifest_permission.py",
            "--ignore=tests/validators/test_member_archive.py",
            "--ignore=tests/validators/test_member_checkpoint_reconciliation.py",
            "--ignore=tests/validators/test_merged_scope_supplement.py",
            *(f"--ignore={path}" for path in FULL_WINDOWS_VALIDATORS_DL_FILES),
            *(f"--ignore={path}" for path in FULL_WINDOWS_VALIDATORS_E_FILES),
            platforms=("windows",),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-governance-validators-p-z-parallel (Windows full)",
            "tests/validators/test_parallel_member_implementation.py",
            platforms=("windows",),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-governance-validators-p-z-permit (Windows full)",
            "tests/validators/test_permit_member_paths.py",
            platforms=("windows",),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-governance-validators-p-z-p-r-files (Windows full)",
            *FULL_WINDOWS_VALIDATORS_PR_FILES,
            platforms=("windows",),
            timeout=1800,
        ),
        _pytest(
            "repo-tests-governance-validators-p-z-rest (Windows full)",
            "tests/validators",
            *VALIDATORS_SHARD_D_IGNORES,
            "--ignore=tests/validators/test_parallel_member_implementation.py",
            "--ignore=tests/validators/test_permit_member_paths.py",
            *(f"--ignore={path}" for path in FULL_WINDOWS_VALIDATORS_PR_FILES),
            platforms=("windows",),
            timeout=1800,
        ),
    ),
)

TESTS_GOVERNANCE = Group(
    name="tests-governance",
    scope_key="tests",
    family="tests",
    commands=(
        _pytest(
            "repo-tests-governance-checks",
            "tests/e2e",
            "tests/verification",
            "tests/workflows",
            "tests/test_git_attribution.py",
            "tests/test_removed_autonomy_surface.py",
            "tests/test_continuation_state.py",
            "tests/test_reporting_runtime_delivery.py",
            "tests/test_status_report.py",
            "tests/test_status_snapshot.py",
            "tests/test_lane_health.py",
            "tests/test_lane_idle.py",
            timeout=2700,
            platforms=("linux", "macos"),
        ),
        _pytest(
            "repo-tests-governance-rest (Windows full)",
            "tests/e2e",
            "tests/verification",
            "tests/workflows",
            "tests/test_git_attribution.py",
            "tests/test_removed_autonomy_surface.py",
            "tests/test_continuation_state.py",
            "tests/test_reporting_runtime_delivery.py",
            "tests/test_status_report.py",
            "tests/test_status_snapshot.py",
            "tests/test_lane_health.py",
            "tests/test_lane_idle.py",
            platforms=("windows",),
            timeout=2700,
        ),
    ),
)

EXTENSION_TESTS = Group(
    name="extension-tests",
    scope_key="extensions",
    # Target `tests` explicitly, never `.`.
    #
    # Every extension declares `testpaths = ["tests"]` in its pyproject.toml. A
    # BARE `pytest` honors that; an explicit `pytest .` OVERRIDES it and walks
    # the whole package, which pulls in benchmark fixture corpora that import
    # modules deliberately absent from the environment. `make test` runs bare
    # pytest and was fine; this profile passed `.` and was not, so the two
    # looked equivalent and were not. Naming the configured path keeps them so.
    commands=(
        _pytest(
            "skill-server",
            "tests",
            cwd="extensions/nexus-skill-server",
            timeout=900,
            env=_local_src_env("src"),
        ),
        _pytest(
            "code-search",
            "tests",
            cwd="extensions/nexus-code-search",
            timeout=900,
            env=_local_src_env("src"),
        ),
        _pytest(
            "web-fetch",
            "tests",
            cwd="extensions/nexus-web-fetch",
            timeout=900,
            env=_local_src_env("src"),
        ),
        _pytest(
            "skill-scanner",
            "tests",
            cwd="extensions/nexus-skill-scanner",
            timeout=900,
            env=_local_src_env("src"),
        ),
        _pytest(
            "context-compressor",
            "tests",
            cwd="extensions/nexus-context-compressor",
            timeout=900,
            env=_local_src_env("src", "../nexus-code-search/src"),
        ),
        _pytest(
            "memory",
            "tests",
            cwd="extensions/nexus-memory",
            timeout=900,
            env=_local_src_env("src"),
        ),
        Command(
            name="compression-accuracy-gate",
            argv=[PY, "-m", "evals", "--check"],
            cwd="extensions/nexus-context-compressor",
            timeout=900,
            env=_local_src_env("src", "../nexus-code-search/src"),
        ),
    ),
)

# --- platform-scoped -------------------------------------------------------

SHELL_LINT = Group(
    name="shell-lint",
    commands=(
        Command(
            name="shellcheck catalog",
            argv=["bash", "-c", "find catalog -name '*.sh' -print0 | xargs -0 shellcheck --severity=warning"],
            platforms=("linux", "macos"),
            timeout=300,
        ),
        Command(
            name="shellcheck installers",
            argv=["shellcheck", "--severity=warning", "scripts/installer.sh", "install.sh"],
            platforms=("linux", "macos"),
            timeout=300,
        ),
    ),
)

#: The PowerShell AST-parse one-liner, assembled with an EXPLICIT join.
#:
#: Written as adjacent string literals this reads as implicit concatenation,
#: which CodeQL flags as a possible missing comma in a list -- a fair warning,
#: because in an argv list that mistake silently merges two arguments into one
#: and the failure appears far from its cause. Joining explicitly says the
#: concatenation is intended.
_PS_AST_PARSE_PARTS = (
    "$f=$false;",
    "@(Get-ChildItem catalog/hooks -Filter *.ps1 -File) +",
    "@(Get-ChildItem scripts -Filter *.ps1 -File) +",
    "@(Get-ChildItem . -Filter install.ps1 -File) | ForEach-Object {",
    "$e=$null;",
    "$null=[System.Management.Automation.Language.Parser]::ParseFile($_.FullName,[ref]$null,[ref]$e);",
    'if ($e -and $e.Count -gt 0) { Write-Host "FAIL $($_.Name)"; $f=$true }',
    'else { Write-Host "OK   $($_.Name)" } };',
    "if ($f) { exit 1 }",
)
_PS_AST_PARSE = " ".join(_PS_AST_PARSE_PARTS)

POWERSHELL_PARSE = Group(
    name="powershell-parse",
    commands=(
        # The v3.11.0 lesson: a .ps1 sibling shipped with a parse error and was
        # dead on Windows for four minor versions because nothing parsed catalog
        # PowerShell. This is the unconditional syntax floor.
        Command(
            name="powershell AST parse",
            argv=[PWSH, "-NoProfile", "-NonInteractive", "-Command", _PS_AST_PARSE],
            # Deliberately NOT scoped to windows. The v3.11.0 defect (a .ps1
            # sibling that would not parse, dead on Windows for four minor
            # versions) is catchable anywhere a PowerShell exists, and the
            # ubuntu leg is where it is cheapest to catch. The Windows-only
            # coverage that pwsh 7 CANNOT provide is the 5.1 BEHAVIOR leg
            # below, which is a different claim.
            timeout=600,
        ),
    ),
)

# The Windows 5.1 hook suite is two shards in two jobs (`tests-windows` and
# `tests-windows-hooks-rest`), so the 1542 s single command becomes two of about
# 770 s. The four heavy files are the shared HOOK_HEAVY_FILES; see its comment for
# the estimate. The other Windows-only commands are placed to even the jobs.
WINDOWS_HOOKS = Group(
    name="windows-hooks",
    commands=(
        # NEXUS_TEST_POWERSHELL pins the EDITION. The Windows image carries both
        # 5.1 and 7, the fixture prefers 7, and the defect class this leg exists
        # for (Add-Content -Encoding utf8 emitting a BOM) reproduces only on 5.1.
        _hook_shard(
            "hook-tests heavy (Windows PowerShell 5.1)",
            "windows-hook-tests-heavy",
            *HOOK_HEAVY_FILES,
            platforms=("windows",),
            timeout=2400,
            env={"NEXUS_TEST_POWERSHELL": "powershell"},
        ),
        # Separate the independently owned attribution module from the corpus:
        # the combined quiet-CI selection exhausted 1800 s near its tail.
        # The installer + validators corpus lives in WINDOWS_INSTALLER below.
        _pytest(
            "Git attribution (Windows)",
            "tests/test_git_attribution.py",
            platforms=("windows",),
            timeout=1800,
            env={"NEXUS_TEST_POWERSHELL": "powershell"},
        ),
        _pytest(
            "native integrations (Windows)",
            "tests/integrations/test_codex_native.py",
            "tests/integrations/test_copilot_hermes_native.py",
            "tests/integrations/test_kimi_native.py",
            "tests/integrations/test_settings_hooks.py",
            "tests/integrations/test_catalog_adapters.py",
            "tests/integrations/test_codex_invocation_policy.py",
            "--junitxml=reports/junit/windows-native.xml",
            platforms=("windows",),
            timeout=1200,
            env={"NEXUS_TEST_POWERSHELL": "powershell"},
        ),
    ),
)

WINDOWS_HOOKS_REST = Group(
    name="windows-hooks-rest",
    commands=(
        _hook_shard(
            "hook-tests rest (Windows PowerShell 5.1)",
            "windows-hook-tests-rest",
            HOOK_TESTS_ROOT,
            *_HOOK_REST_IGNORES,
            platforms=("windows",),
            timeout=2400,
            env={"NEXUS_TEST_POWERSHELL": "powershell"},
        ),
        # Exercise the native Windows evidence boundaries before merge (QG-1).
        _pytest(
            "security-audit evidence (Windows)",
            "tests/validators/test_validate_unicode_safety.py",
            "tests/skills/test_safe_artifact.py",
            "tests/skills/test_target_manifest.py",
            "tests/skills/test_strict_json.py",
            "tests/skills/test_security_scanner_contract.py",
            "tests/skills/test_graph_receipts.py",
            "tests/skills/test_application_audit_envelope.py",
            "tests/skills/test_security_review_sarif.py",
            "tests/skills/test_security_audit_benchmark.py",
            "tests/skills/test_security_audit_benchmark_lifecycle.py",
            "tests/skills/test_security_audit_contract_e2e.py",
            platforms=("windows",),
            timeout=1200,
            env={"NEXUS_TEST_POWERSHELL": "powershell"},
        ),
        _pytest(
            "prune transcript digest (Windows)",
            "tests/skills/test_prune_transcript.py",
            platforms=("windows",),
            timeout=600,
            env={"NEXUS_TEST_POWERSHELL": "powershell"},
        ),
    ),
)

# Its own CI job: with this corpus (about 1800 s) inside windows-hooks, the
# group measured 3534 s against the job's 3600 s cap and two runs timed out.
WINDOWS_INSTALLER = Group(
    name="windows-installer",
    commands=(
        _pytest(
            "installer (Windows)",
            "tests/installer",
            platforms=("windows",),
            timeout=1800,
            env={"NEXUS_TEST_POWERSHELL": "powershell"},
        ),
    ),
)


def _validators_shard(name: str, ignores: tuple[str, ...]) -> Command:
    return _pytest(
        name,
        "tests/validators",
        *ignores,
        "-o",
        "faulthandler_timeout=300",
        platforms=("windows",),
        timeout=1800,
        env={"NEXUS_TEST_POWERSHELL": "powershell"},
    )


# The validator corpus, in its own CI job so it runs beside the installer
# corpus instead of after it. Two file-name halves still ran past the 1800 s
# command bound on slow runners: the co-z half took 1259-1527 s on passing runs
# and timed out at 66% and 92% on others, with no single test stalled (a stall
# would end the output with the faulthandler dump). A first three-shard split by
# test count still timed out: a-c took 569 s and p-z 491 s, but co-o reached 98%
# at its 1800 s bound, because test time on Windows follows process launches,
# not test count. Four shards split co-o at test_co* versus test_d* to test_o*,
# which divides its process-heavy files roughly evenly; each keeps the bound,
# and every new test_*.py file lands in exactly one
# (tests/workflows/test_ci_native_profile_parity.py proves it). Four shards in
# one job would approach the 60-minute job cap on a slow runner, so they run as
# groups in parallel jobs (see WINDOWS_VALIDATORS_2 for the measured balance).
# The native execution tests (test_minor_execution_*) then pushed d-o to about
# 2800 s, reaching only 64% at its 1800 s bound: they launch many git and
# helper processes per test. d-o is split at test_m*, and that family runs as
# its own shard in a third job, so no shard or job nears its bound.
WINDOWS_VALIDATORS = Group(
    name="windows-validators",
    commands=(
        _validators_shard("validators a-c (Windows)", VALIDATORS_SHARD_A_IGNORES),
        _validators_shard("validators co (Windows)", VALIDATORS_SHARD_B_IGNORES),
    ),
)

# d-l and p-z measured 644 s and 486 s in CI run 43457589235, so the pair fit
# one job; m-o (1132 s) took its own job. Before that split the three shared one
# job at 2261 s, the longest Windows job on the critical path. The v4.15
# authority bridge tests (operations ~384 s, publication ~597 s, recovery ~690 s
# locally) then sorted into p-z and raised it to 1161, 1196, 1474 and 1789 s, with
# two timeouts at 1800 s (runs 46044926745 and 46056844908); d-l took ~890 s. They
# now run as the test_v415* shard in windows-validators-5, which leaves p-z with
# headroom under its bound. m-o itself then reached the 1800 s bound (run
# 46168868865, after the merged-scope and plan-amendment checker tests landed),
# so its test_minor_* files other than minor-execution moved to
# windows-validators-5, which ran in 13 to 16 minutes.
WINDOWS_VALIDATORS_2 = Group(
    name="windows-validators-2",
    commands=(
        _validators_shard("validators d-l (Windows)", VALIDATORS_SHARD_DL_IGNORES),
        _validators_shard("validators p-z (Windows)", VALIDATORS_SHARD_P_IGNORES),
    ),
)

WINDOWS_VALIDATORS_3 = Group(
    name="windows-validators-3",
    commands=(
        _validators_shard("validators minor-execution (Windows)", VALIDATORS_SHARD_E_IGNORES),
    ),
)

WINDOWS_VALIDATORS_4 = Group(
    name="windows-validators-4",
    commands=(
        _validators_shard("validators m-o (Windows)", VALIDATORS_SHARD_M_IGNORES),
    ),
)

WINDOWS_VALIDATORS_5 = Group(
    name="windows-validators-5",
    commands=(
        _validators_shard("validators v415 authority bridge (Windows)", VALIDATORS_SHARD_V415_IGNORES),
        _validators_shard("validators minor amendment and scope (Windows)", VALIDATORS_SHARD_MINOR_REST_IGNORES),
    ),
)

WINDOWS_INSTALLER_CORE = Group(
    name="windows-installer-core",
    commands=(
        Command(
            name="PowerShell 7 runtime",
            argv=["pwsh", "-NoProfile", "-NonInteractive", "-Command", "if ($PSVersionTable.PSVersion.Major -lt 7) { exit 1 }; $PSVersionTable.PSVersion.ToString()"],
            platforms=("windows",),
            timeout=60,
        ),
        _pytest(
            "installer JSON and hook boundaries (PowerShell 7)",
            "tests/installer/test_core_settings_seeding.py",
            "tests/installer/test_optional_mcp_setup.py",
            "tests/installer/test_strict_permissions.py",
            "tests/installer/test_native_hook_json.py",
            "tests/installer/test_native_json_reader.py",
            "tests/installer/test_native_cli_launcher.py",
            "tests/installer/test_windows_cursor_hook_wiring.py",
            platforms=("windows",),
            timeout=1200,
            env={"NEXUS_TEST_POWERSHELL": "pwsh"},
        ),
    ),
)

GUIDE_BROWSER = Group(
    name="guide-browser",
    explicit_only=True,
    commands=(
        _pytest(
            "guide and visual detector browser contracts",
            "tests/guides/",
            "tests/verification/test_visual_defect_detector.py",
            "--junitxml=reports/junit/guide-render.xml",
            env={"NEXUS_REQUIRE_RENDER": "1"},
            timeout=3600,
        ),
    ),
)

# v4.13.10: the serial suite grew past an hour on a CI runner, and parallel workers on one runner
# starve each other (Chromium renders WebGL in software there). CI runs these three serial shards
# on separate runners instead. Every guide test file lands in exactly one shard; the rest shard
# ignores the game files rather than listing the others, so a new file can never fall through.
GUIDE_ENGINE_FILE = "tests/guides/test_training_game_engine.py"
GUIDE_GAME_FILES = tuple(
    p.relative_to(REPO_ROOT).as_posix()
    for p in sorted((REPO_ROOT / "tests" / "guides").glob("test_training_game_revision*.py"))
)


def _guide_shard(name: str, label: str, target: str, *extra: str) -> Group:
    return Group(
        name=name,
        explicit_only=True,
        commands=(
            _pytest(
                f"guide browser contracts: {label}",
                target,
                *extra,
                f"--junitxml=reports/junit/{name.replace('guide-browser', 'guide-render')}.xml",
                env={"NEXUS_REQUIRE_RENDER": "1"},
                timeout=2700,
            ),
        ),
    )


GUIDE_BROWSER_ENGINE = _guide_shard("guide-browser-engine", "game engine", GUIDE_ENGINE_FILE)
GUIDE_BROWSER_GAME = _guide_shard("guide-browser-game", "game revisions", *GUIDE_GAME_FILES)
GUIDE_BROWSER_REST = _guide_shard(
    "guide-browser-rest",
    "guide pages and visual detector",
    "tests/guides/",
    "tests/verification/test_visual_defect_detector.py",
    f"--ignore={GUIDE_ENGINE_FILE}",
    "--ignore-glob=tests/guides/test_training_game_revision*.py",
)

# v4.15.21 (WN-36): the two guide game tests that once timed out on a hosted
# runner, on their own, for guide-stability.yml to run ten times in a row. The
# ten results are the gap's acceptance evidence; the tests also stay in their
# normal guide-browser-game shard.
GUIDE_STABILITY = Group(
    name="guide-stability",
    explicit_only=True,
    commands=(
        _pytest(
            "guide game stability: revisions 10 and 13",
            "tests/guides/test_training_game_revision10.py",
            "tests/guides/test_training_game_revision13.py",
            env={"NEXUS_REQUIRE_RENDER": "1"},
            timeout=1800,
        ),
    ),
)

PRE_COMMIT = Group(
    name="pre-commit",
    explicit_only=True,
    commands=(
        Command(
            name="pre-commit standard hooks",
            argv=[
                PY,
                "-c",
                "import runpy,sys;"
                f"policy=runpy.run_path({str(REPO_ROOT / 'scripts/nexus_process.py')!r});"
                "policy['install_no_window_default']();"
                "sys.argv=['pre-commit', *sys.argv[1:]];"
                "runpy.run_module('pre_commit', run_name='__main__', alter_sys=True)",
                "run",
                "--all-files",
            ],
            env={"SKIP": "lint-templates,build-catalogs"},
            timeout=1800,
        ),
    ),
)

# Existing workflow checks, available without a CI provider. Tool-dependent
# scenarios are explicit so a normal full run does not install Node or Docker.
# Network/provisioned audits are selected explicitly, never added to an ordinary full run.
AUDIT_NPM_PACKAGES = ("claude-usage-monitor", "codex-usage-monitor", "cursor-usage-monitor", "gemini-usage-monitor")
AUDIT_CODEQL_LANGUAGES = ("python", "javascript-typescript")
AUDIT_SCOPES = {**{f"npm-audit-{name}": {"tool": "npm", "package": name, "kind": "npm"} for name in AUDIT_NPM_PACKAGES},
                **{f"npm-signatures-{name}": {"tool": "npm", "package": name, "kind": "signatures"} for name in AUDIT_NPM_PACKAGES},
                "pip-audit": {"tool": "pip-audit", "kind": "pip"},
                **{f"codeql-{name}": {"tool": "CodeQL", "language": name, "kind": "sarif"} for name in AUDIT_CODEQL_LANGUAGES}}


def _audit_command(scope: str, *, advisory: bool = False) -> Command:
    timeout = {"npm": 600, "signatures": 180, "pip": 1080, "sarif": 3000}[AUDIT_SCOPES[scope]["kind"]]
    return Command(name=scope, argv=[PY, "-B", "scripts/ci/verify_scenarios.py", scope], timeout=timeout, advisory=advisory)


AUDIT_GROUPS = (*[Group(name=f"npm-audit-{name}", explicit_only=True,
                       commands=(_audit_command(f"npm-audit-{name}"), _audit_command(f"npm-signatures-{name}", advisory=True)))
                 for name in AUDIT_NPM_PACKAGES],
                Group(name="pip-audit", explicit_only=True, commands=(_audit_command("pip-audit"),)),
                *[Group(name=f"codeql-{name}", explicit_only=True, commands=(_audit_command(f"codeql-{name}"),))
                  for name in AUDIT_CODEQL_LANGUAGES])


DOC_COLOCATION = Group(
    name="doc-colocation",
    explicit_only=True,
    commands=(_py("check_doc_colocation", "--verbose"),),
)


def _monitor_group(name: str) -> Group:
    package = f"extensions/{name}-usage-monitor"
    npm = "npm.cmd" if os.name == "nt" else "npm"
    return Group(
        name=f"{name}-usage-monitor",
        explicit_only=True,
        commands=(
            Command(name=f"{name} compile", argv=[npm, "run", "compile"], cwd=package),
            Command(name=f"{name} coverage", argv=[npm, "run", "test:coverage", "--", "--coverage.reportsDirectory", f"../../reports/coverage/{name}"], cwd=package),
            *((Command(name=f"{name} package", argv=[npm, "run", "package"], cwd=package), Command(name=f"{name} packaged contents", argv=[npm, "run", "verify:package"], cwd=package)) if name in ("copilot", "cursor") else ()),
        ),
    )


MONITOR_CHECKS = tuple(_monitor_group(name) for name in ("claude", "codex", "copilot", "cursor", "gemini"))

# The Nexus-Hub Settings panel (v4.14.6). Same four gates as the packaged monitors. Its
# agreement test also drives the real Python CLI, so the coverage command is handed this
# run's interpreter (the one the workflow provisions with tomlkit) instead of letting the
# test pick a system Python that may lack it.
_NPM = "npm.cmd" if os.name == "nt" else "npm"
SETTINGS_EXTENSION = Group(
    name="nexus-hub-settings",
    explicit_only=True,
    commands=(
        Command(name="settings extension compile", argv=[_NPM, "run", "compile"], cwd="extensions/nexus-hub-settings"),
        Command(
            name="settings extension coverage",
            argv=[_NPM, "run", "test:coverage", "--", "--coverage.reportsDirectory", "../../reports/coverage/nexus-hub-settings"],
            cwd="extensions/nexus-hub-settings",
            env={"NEXUS_HUB_TEST_PYTHON": PY},
        ),
        Command(name="settings extension package", argv=[_NPM, "run", "package"], cwd="extensions/nexus-hub-settings"),
        Command(name="settings extension packaged contents", argv=[_NPM, "run", "verify:package"], cwd="extensions/nexus-hub-settings"),
    ),
)

MEMORY_TESTS = Group(
    name="memory-tests",
    explicit_only=True,
    commands=(_pytest("memory native locking", "tests", cwd="extensions/nexus-memory", env=_local_src_env("src")),),
)


def _offline_group(name: str, package: str, benchmark: bool = False) -> Group:
    image = f"nexus-{name}-offline"
    check = "set -euo pipefail; test -d /sys/class/net/lo; if find /sys/class/net -mindepth 1 -maxdepth 1 ! -name lo -print -quit | grep -q .; then exit 1; fi; "
    check += f"python -m pytest extensions/{package}/tests/ -q -p no:cacheprovider"
    if benchmark:
        check += f"; cd extensions/{package}; python benchmarks/harness.py --check --work /tmp/nexus-code-search-benchmark --json-out /tmp/nexus-code-search-benchmark.json --markdown-out /tmp/nexus-code-search-benchmark.md"
    return Group(
        name=f"{name}-offline",
        explicit_only=True,
        commands=(
            Command(name=f"{name} offline image", argv=["docker", "build", "--tag", image, "--build-context", "ci=scripts/ci", "--file", f"scripts/ci/{name}-offline.Dockerfile", f"extensions/{package}"], platforms=("linux",), timeout=1200),
            Command(name=f"{name} egress-denied checks", argv=["docker", "run", "--rm", "--network", "none", "--env", "NEXUS_CODE_SEARCH_BLOCK_NETWORK=1", "--volume", f"{REPO_ROOT}:/workspace:ro", image, "bash", "-c", check], platforms=("linux",), timeout=1200),
        ),
    )


CODE_SEARCH_OFFLINE = _offline_group("code-search", "nexus-code-search", benchmark=True)
MEMORY_OFFLINE = _offline_group("memory", "nexus-memory")

PRESENTIFY_VERIFY = Group(
    name="presentify-verify",
    explicit_only=True,
    commands=(
        Command(name="Presentify bundled lint", argv=["ruff", "check", "--ignore", "RUF100", "catalog/skills/specialized-domains/document-to-interactive-html/scripts/"]),
        _pytest("Presentify skills", "tests/skills/", timeout=1200),
        Command(name="Presentify offline fixture checks", argv=[PY, "scripts/ci/verify_scenarios.py", "presentify-fixtures"], timeout=1200),
    ),
)

PRESENTIFY_RENDER = Group(
    name="presentify-render",
    explicit_only=True,
    commands=(
        Command(name="Presentify render readiness", argv=[PY, "catalog/skills/specialized-domains/document-to-interactive-html/scripts/ensure_render_env.py", "--json"]),
        _pytest("Presentify rendered skills", "tests/skills/", env={"NEXUS_REQUIRE_RENDER": "1"}, timeout=1200),
        Command(name="Presentify calibration scoring", argv=[PY, "catalog/skills/specialized-domains/document-to-interactive-html/scripts/visual_qa_score.py", "tests/fixtures/presentify/nexus-hub-unit-test-workflow.html"]),
    ),
)


def _scenario_group(name: str, scenario: str, platforms: tuple[str, ...] = ()) -> Group:
    return Group(name=name, explicit_only=True, commands=(Command(name=name, argv=[PY, "scripts/ci/verify_scenarios.py", scenario], platforms=platforms, timeout=1800),))


BOOTSTRAP_SMOKE = _scenario_group("bootstrap-smoke", "bootstrap")
REGISTRY_SMOKE = _scenario_group("registry-smoke", "registry")
WORKSPACE_SMOKE = _scenario_group("workspace-smoke", "workspace")
HOST_PLUGIN_LOAD = _scenario_group("host-plugin-load", "plugin", ("linux",))
CURSOR_PROFILE = Group(
    name="cursor-profile",
    explicit_only=True,
    commands=(
        Command(name="optional Cursor CLI", argv=["cursor", "--version"], platforms=("linux",), skip_if_missing=True),
        Command(name="private Cursor profile", argv=[PY, "scripts/ci/verify_scenarios.py", "cursor-profile"], platforms=("linux",), timeout=1200),
    ),
)

# v4.15.21: real upgrades from published releases to this checkout, in a
# sandboxed home (scripts/ci/upgrade_paths.py). Each pull request runs the
# previous release on each OS with its native installer (ci.yml `upgrade-path`);
# the nightly and release-preparation workflow (upgrade-paths.yml) runs the full
# set, one starting release per job through NEXUS_UPGRADE_SLOT, so a Windows job
# carries two installer runs and stays inside the 60-minute job cap.
UPGRADE_PATH_PR = Group(
    name="upgrade-path-pr",
    explicit_only=True,
    commands=(
        Command(
            name="upgrade path from the previous release",
            argv=[PY, "scripts/ci/upgrade_paths.py", "--run", "--set", "pr", "--report", "reports/upgrade-paths-pr.json"],
            timeout=3300,
        ),
    ),
)
UPGRADE_PATHS_FULL = Group(
    name="upgrade-paths-full",
    explicit_only=True,
    commands=(
        Command(
            name="upgrade path from one starting release of the full set",
            argv=[PY, "scripts/ci/upgrade_paths.py", "--run", "--set", "full", "--report", "reports/upgrade-paths.json"],
            timeout=3300,
        ),
    ),
)

MACOS_ATTRIBUTION = Group(
    name="macos-attribution",
    explicit_only=True,
    commands=(_pytest("native macOS attribution", "tests/test_git_attribution.py", "-k", "not powershell", platforms=("macos",)),),
)

RELEASE_CHECKS = Group(
    name="release-checks",
    commands=(
        _py("check_version_sync", timeout=120),
        _py("check_platform_contract_freshness", timeout=120),
        _py("check_release_preconditions", "--branches", "--repo-settings", advisory=True, timeout=300),
    ),
)


# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------

INTERPRETERS = Group(
    name="interpreters",
    commands=(
        _py("check_python_floor", timeout=120),
        # Probe the shell selected by host-specific hook registrations. Python
        # tests alone cannot prove the host can execute that shell's scripts.
        _py("check_interpreter_resolution", "--gate", timeout=300),
    ),
)


PROFILES: dict[str, tuple[Group, ...]] = {
    # Cheapest useful signal. No test suite, no install, no network.
    # CATALOG adds the complete skill and security scans, so keep it in full.
    # The one cheap registry census command closes the fast-profile drift gap
    # without turning this profile into a pytest suite.
    "fast": (
        CATALOG_PARSE,
        HYGIENE,
        INTERPRETERS,
        Group(
            name="registry-consistency",
            scope_key="catalog",
            commands=(_py("check_registry_entries", "--check", "--strict", timeout=300),),
        ),
        WORKFLOWS,
        PROMISES,
        VERSION,
    ),
    # Everything provable on this host.
    "full": (
        *AUDIT_GROUPS,
        CATALOG_PARSE,
        PRE_COMMIT,
        HYGIENE,
        LEGACY_FINGERPRINTS,
        INTERPRETERS,
        CATALOG,
        SECURITY,
        WORKFLOWS,
        PROMISES,
        CLAUDE_PLUGIN,
        PLATFORM_CONTRACTS,
        DOCS,
        VERSION,
        *HOOK_TESTS_SHARDS,
        TESTS_CORE,
        TESTS_VALIDATORS,
        TESTS_GOVERNANCE,
        EXTENSION_TESTS,
        DOC_COLOCATION,
        *MONITOR_CHECKS,
        SETTINGS_EXTENSION,
        MEMORY_TESTS,
        CODE_SEARCH_OFFLINE,
        MEMORY_OFFLINE,
        PRESENTIFY_VERIFY,
        PRESENTIFY_RENDER,
        GUIDE_BROWSER,
        GUIDE_BROWSER_ENGINE,
        GUIDE_BROWSER_GAME,
        GUIDE_BROWSER_REST,
        GUIDE_STABILITY,
        PROMISE_RESULTS,
    ),
    # Only what differs by host. Deliberately small: a leg that runs everywhere
    # belongs in `full`, where it is paid for once.
    "platform": (SHELL_LINT, POWERSHELL_PARSE, INTERPRETERS, WINDOWS_HOOKS, WINDOWS_HOOKS_REST, WINDOWS_INSTALLER, WINDOWS_VALIDATORS, WINDOWS_VALIDATORS_2, WINDOWS_VALIDATORS_3, WINDOWS_VALIDATORS_4, WINDOWS_VALIDATORS_5, WINDOWS_INSTALLER_CORE, BOOTSTRAP_SMOKE, REGISTRY_SMOKE, WORKSPACE_SMOKE, HOST_PLUGIN_LOAD, CURSOR_PROFILE, MACOS_ATTRIBUTION, UPGRADE_PATH_PR, UPGRADE_PATHS_FULL),
    # Aggregation only. Reads what the other profiles wrote; never re-runs a
    # check, which is what makes it safe to call after a failure.
    "report": (),
    # Packaging and publication readiness. Never a validation re-run.
    "release": (RELEASE_CHECKS,),
}


def groups_for(profile: str) -> tuple[Group, ...]:
    if profile not in PROFILES:
        raise KeyError(f"unknown profile {profile!r}; expected one of {sorted(PROFILES)}")
    return PROFILES[profile]


def detect_platform() -> str:
    """Map `sys.platform` onto the host classes commands are scoped to."""
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"
