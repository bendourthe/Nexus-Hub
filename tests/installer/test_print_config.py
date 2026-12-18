"""Tests for the `print-config` runner subcommand and `print_config` hook.

Each registered integration must produce a Markdown readout that:

* names the integration's display_name and key in a top-level H1;
* lists the destination scope and target root;
* contains a File actions section;
* never touches disk during the call.
"""

from __future__ import annotations

import io
import sys
from contextlib import redirect_stdout
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.lib.integrations import INTEGRATION_REGISTRY, list_keys  # noqa: E402
from scripts.lib.integrations.base import InstallContext  # noqa: E402
from scripts.lib.integrations.manifest import InstallManifest  # noqa: E402
from scripts.lib.integrations.runner import main as runner_main  # noqa: E402


@pytest.fixture
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    return home


@pytest.mark.parametrize("key", sorted(INTEGRATION_REGISTRY.keys()))
def test_print_config_runs_without_touching_disk(
    key: str, fake_home: Path, tmp_path: Path
) -> None:
    project = tmp_path / "p"
    project.mkdir()
    snapshot_before = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    buf = io.StringIO()
    with redirect_stdout(buf):
        exit_code = runner_main([
            "print-config",
            key,
            "--scope",
            "workspace",
            "--target",
            str(project),
        ])
    output = buf.getvalue()
    assert exit_code == 0
    snapshot_after = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    assert snapshot_before == snapshot_after, (
        f"print-config for {key!r} mutated disk; "
        f"new entries: {set(snapshot_after) - set(snapshot_before)}"
    )
    assert output, f"print-config for {key!r} produced no output"
    assert "# " in output  # Has at least one H1.
    assert "File actions" in output
    assert key in output


def test_print_config_unknown_key_exits_non_zero(tmp_path: Path) -> None:
    project = tmp_path / "p"
    project.mkdir()
    exit_code = runner_main(["print-config", "not-a-real-key", "--target", str(project)])
    assert exit_code == 1


def test_print_config_includes_rendered_instruction_body(
    fake_home: Path, tmp_path: Path
) -> None:
    """For MarkdownIntegration subclasses the output must include a rendered
    instruction body block so the user can paste it manually.
    """
    project = tmp_path / "p"
    project.mkdir()
    buf = io.StringIO()
    with redirect_stdout(buf):
        runner_main([
            "print-config",
            "claude",
            "--scope",
            "workspace",
            "--target",
            str(project),
        ])
    output = buf.getvalue()
    assert "Rendered instruction body" in output
    assert "```markdown" in output


def test_print_config_direct_hook_returns_string(fake_home: Path, tmp_path: Path) -> None:
    """The Python-side hook returns the readout string directly (no stdout)."""
    from scripts.lib.integrations import get

    integ = get("claude")
    project = tmp_path / "p"
    project.mkdir()
    ctx = InstallContext(
        repo_root=REPO_ROOT,
        target_root=project,
        scope="workspace",
        overwrite=False,
        dry_run=True,
        manifest=InstallManifest(),
        template_vars={"PROJECT_NAME": "test"},
    )
    body = integ.print_config(ctx)
    assert isinstance(body, str)
    assert body.startswith("# ")
    assert "claude" in body
    assert "File actions" in body


# ---------------------------------------------------------------------------
# v4.16.5 lean global render: global scope on a native-listing platform drops
# default-only sections, the template heading, and the index category/path columns.
# ---------------------------------------------------------------------------

DEFAULT_ONLY_HEADINGS = (
    "## Tech Stack",
    "## Project Layout",
    "## Key Commands",
    "## Non-Obvious Tooling",
    "## Agent Registry",
    "## Spending Controls",
    "## Environment Variables",
    "## MCP Integration",
)


def _seed_catalog_skill(directory: Path) -> None:
    from scripts.lib.integrations.skill_read_paths import catalog_skill_names

    name = sorted(catalog_skill_names(REPO_ROOT))[0]
    (directory / name).mkdir(parents=True, exist_ok=True)
    (directory / name / "SKILL.md").write_text("---\nname: x\ndescription: d\n---\n", encoding="utf-8")


def _claude_body(home: Path, scope: str, vars_map: dict[str, str], *, seeded: bool = True) -> str:
    from scripts.lib.integrations import get

    target = home if scope == "global" else home / "project"
    target.mkdir(exist_ok=True)
    if seeded:
        _seed_catalog_skill(target / ".claude" / "skills")
    ctx = InstallContext(
        repo_root=REPO_ROOT,
        target_root=target,
        scope=scope,
        explicit_target=True,
        overwrite=False,
        dry_run=True,
        manifest=InstallManifest(),
        template_vars=vars_map,
    )
    return get("claude").print_config(ctx)


def test_global_native_render_is_lean(fake_home: Path) -> None:
    body = _claude_body(fake_home, "global", {"PROJECT_NAME": "Global"})
    assert "{{" not in body
    for heading in DEFAULT_ONLY_HEADINGS:
        assert heading not in body
    assert "# Global\n" not in body
    assert "(Add a 2-3 sentence project description here" not in body
    assert "# Nexus-Hub Skill Index" in body
    assert "| Skill | Summary |" in body
    assert "| Skill | Category | Summary | File |" not in body
    assert "## Communication Contract" in body


def test_supplied_real_value_is_kept(fake_home: Path) -> None:
    body = _claude_body(fake_home, "global", {"PROJECT_NAME": "Global", "BUILD_CMD": "make build"})
    assert "## Key Commands" in body
    assert "## Tech Stack" not in body


def test_default_equal_value_for_a_key_the_installers_do_not_set_is_kept(fake_home: Path) -> None:
    body = _claude_body(
        fake_home,
        "global",
        {"PROJECT_NAME": "Global", "PROJECT_STRUCTURE_BRIEF": "(Run /setup project to generate project layout)"},
    )
    assert "## Project Layout" in body


def test_project_scope_render_is_unchanged(fake_home: Path) -> None:
    body = _claude_body(fake_home, "workspace", {"PROJECT_NAME": "Demo"})
    assert "{{AGENT_REGISTRY}}" in body
    for heading in DEFAULT_ONLY_HEADINGS:
        assert heading in body
    assert "# Demo\n" in body
    assert "| Skill | Category | Summary | File |" in body


def test_global_render_without_an_installed_tree_is_unchanged(fake_home: Path) -> None:
    body = _claude_body(fake_home, "global", {"PROJECT_NAME": "Global"}, seeded=False)
    assert "{{AGENT_REGISTRY}}" in body
    assert "## Tech Stack" in body
    assert "| Skill | Category | Summary | File |" in body


def test_elision_keeps_a_template_with_no_sections_unchanged() -> None:
    from scripts.lib.integrations.base import elide_default_sections

    text = "plain text with {{BUILD_CMD}} and no section\n"
    assert elide_default_sections(text, frozenset()) == text


def test_elision_ignores_headings_inside_fences_and_stops_at_h1() -> None:
    from scripts.lib.integrations.base import elide_default_sections

    text = (
        "## Keep\n```\n## {{BUILD_CMD}}\n```\n\n"
        "## Agent Registry\n{{AGENT_REGISTRY}}\n\n"
        "# Top\nnot folded into Agent Registry {{AGENT_REGISTRY}}\n"
    )
    out = elide_default_sections(text, frozenset({"BUILD_CMD"}))
    assert "## Keep" in out
    assert "## Agent Registry" not in out
    assert "# Top\nnot folded into Agent Registry" in out


def test_elision_keeps_a_section_outside_the_allowlist_even_when_its_tokens_are_unfilled() -> None:
    from scripts.lib.integrations.base import elide_default_sections

    text = "## Rules\nSome prose that mentions {{AGENT_REGISTRY}} once.\n"
    assert elide_default_sections(text, frozenset()) == text


def test_elision_never_drops_the_skill_index_section() -> None:
    from scripts.lib.integrations.base import elide_default_sections

    text = "## Skill Discovery\n{{SKILL_INDEX}}\n"
    assert elide_default_sections(text, frozenset()) == text


# --- review fixes: real-install variables, project heading, elision allowlist ---

INSTALLER_GLOBAL_VARS = {
    "PROJECT_NAME": "Global",
    "PRIMARY_LANGUAGE": "",
    "PACKAGE_MANAGER": "",
    "BUILD_TOOL": "",
    "TEST_FRAMEWORK": "",
    "LINT_TOOL": "",
    "BUILD_CMD": "# specify build command",
    "TEST_CMD": "# specify test command",
    "LINT_CMD": "# specify lint command",
    "NON_OBVIOUS_TOOLING": "- (configure per project with /setup project)",
    "OS_CONTEXT": "I am a Windows user. Ensure shell commands are PowerShell-compatible.",
}


def test_global_render_with_the_installers_exact_vars_is_lean(fake_home: Path) -> None:
    body = _claude_body(fake_home, "global", dict(INSTALLER_GLOBAL_VARS))
    for heading in DEFAULT_ONLY_HEADINGS + ("##  Conventions", "## Conventions"):
        assert heading not in body
    assert "{{" not in body
    assert "# Global\n" not in body
    assert "| Skill | Summary |" in body


def test_a_real_value_for_an_installer_default_key_is_kept(fake_home: Path) -> None:
    body = _claude_body(
        fake_home, "global", {**INSTALLER_GLOBAL_VARS, "BUILD_CMD": "make build"}
    )
    assert "## Key Commands" in body
    assert "make build" in body
    assert "## Tech Stack" not in body


def test_global_render_keeps_a_real_project_heading(fake_home: Path) -> None:
    body = _claude_body(fake_home, "global", {**INSTALLER_GLOBAL_VARS, "PROJECT_NAME": "Demo"})
    assert body.count("# Demo\n") == 1


def _installer_values(text: str, pattern: str, key: str) -> list[str]:
    import re

    return re.findall(pattern.format(key=re.escape(key)), text, flags=re.MULTILINE)


def test_both_installers_pass_exactly_the_global_defaults() -> None:
    from scripts.lib.integrations.base import GLOBAL_INSTALLER_DEFAULTS

    sh = (REPO_ROOT / "scripts" / "installer.sh").read_text(encoding="utf-8")
    ps1 = (REPO_ROOT / "scripts" / "installer.ps1").read_text(encoding="utf-8-sig")
    ps1_names = {
        "PROJECT_NAME": "ProjectName", "PRIMARY_LANGUAGE": "PrimaryLanguage",
        "PACKAGE_MANAGER": "PackageManager", "BUILD_TOOL": "BuildTool",
        "TEST_FRAMEWORK": "TestFramework", "LINT_TOOL": "LintTool", "BUILD_CMD": "BuildCmd",
        "TEST_CMD": "TestCmd", "LINT_CMD": "LintCmd", "NON_OBVIOUS_TOOLING": "NonObviousTooling",
    }
    assert set(ps1_names) == set(GLOBAL_INSTALLER_DEFAULTS)
    for key, value in GLOBAL_INSTALLER_DEFAULTS.items():
        assert value in _installer_values(sh, r'^\s*{key}="(.*)"\s*$', key), key
        assert value in _installer_values(
            ps1, r'^\s*\$script:{key}\s*=\s*"(.*)"\s*$', ps1_names[key]
        ), key


def _template_files() -> list[Path]:
    return sorted((REPO_ROOT / "templates" / "ai-instructions").glob("*.md"))


def _removed_lines(text: str, supplied: frozenset) -> list[str]:
    from scripts.lib.integrations.base import elide_default_sections

    kept = elide_default_sections(text, supplied).splitlines()
    removed: list[str] = []
    pool = list(kept)
    for line in text.splitlines():
        if line in pool:
            pool.remove(line)
        else:
            removed.append(line)
    return removed


@pytest.mark.parametrize("template", _template_files(), ids=lambda p: p.name)
@pytest.mark.parametrize("variables", [{}, INSTALLER_GLOBAL_VARS], ids=["nothing", "installer"])
def test_elision_removes_only_tokens_labels_headings_fences_and_comments(
    template: Path, variables: dict[str, str]
) -> None:
    import re

    from scripts.lib.integrations.base import filled_template_keys

    text = template.read_text(encoding="utf-8")
    in_comment = False
    for line in _removed_lines(text, filled_template_keys(variables)):
        starts, ends = "<!--" in line, "-->" in line
        was_in = in_comment
        if starts and not ends:
            in_comment = True
        elif ends:
            in_comment = False
        if was_in or starts or not line.strip():
            continue
        assert re.search(r"\{\{[A-Z0-9_]+\}\}", line) or re.match(r"^(##? |\s*(```|~~~))", line), (
            f"{template.name}: elision removed prose: {line!r}"
        )
