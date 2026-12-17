"""
Tests for the memory-persistence session hooks (Phase 3 T007).

Covers the round-trip between:

    catalog/hooks/session-summary.sh   (writes the digest on Stop / PreCompact /
                                        SessionEnd)
    catalog/hooks/session-start.sh     (reads it back on SessionStart)

Plus the off-switch (`NEXUS_SESSION_DIGEST=off`), the size cap
(`NEXUS_SESSION_START_MAX_CHARS`), and the no-network invariant (the bash
hooks must not call any binary outside `git`, `jq`, `python3`, and the
standard POSIX userland).

Run from the repo root:
    python -m pytest catalog/hooks/tests/test_session_digest.py -v
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

_HOOKS_DIR = Path(__file__).parent.parent
_SUMMARY_HOOK = _HOOKS_DIR / "session-summary.sh"
_START_HOOK = _HOOKS_DIR / "session-start.sh"


def _bash_path() -> str:
    candidates = [
        shutil.which("bash"),
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files\Git\usr\bin\bash.exe",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return c
    raise RuntimeError("bash not found on PATH; cannot run session-digest hook tests")


_BASH = _bash_path()


@pytest.fixture
def tmp_git_repo(tmp_path: Path) -> Path:
    """Initialize an empty git repo so the hooks have a real toplevel."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "test"], cwd=repo, check=True)
    # One commit so `git diff HEAD` works.
    (repo / "README.md").write_text("seed\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", "seed"],
        cwd=repo,
        check=True,
        env={**os.environ, "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
             "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"},
    )
    return repo


def _run(hook: Path, repo: Path, env_extra: dict[str, str] | None = None,
         stdin: str = "") -> tuple[str, str, int]:
    env = os.environ.copy()
    # Isolate from the developer's real $HOME (the global session log).
    env["HOME"] = str(repo / "_home")
    (repo / "_home").mkdir(exist_ok=True)
    # Disable adjacent hooks that might fire indirectly.
    env["NEXUS_DISABLED_HOOKS"] = env.get("NEXUS_DISABLED_HOOKS", "")
    if env_extra:
        env.update(env_extra)
    result = subprocess.run(
        [_BASH, str(hook)],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        input=stdin,
    )
    return result.stdout, result.stderr, result.returncode


# ── Syntax ────────────────────────────────────────────────────────────────


class TestSyntax:
    def test_summary_hook_parses(self) -> None:
        result = subprocess.run([_BASH, "-n", str(_SUMMARY_HOOK)],
                                capture_output=True, text=True)
        assert result.returncode == 0, result.stderr

    def test_start_hook_parses(self) -> None:
        result = subprocess.run([_BASH, "-n", str(_START_HOOK)],
                                capture_output=True, text=True)
        assert result.returncode == 0, result.stderr


# ── Round-trip ────────────────────────────────────────────────────────────


class TestDigestRoundTrip:
    def test_summary_writes_digest_at_default_path(self, tmp_git_repo: Path) -> None:
        _out, _err, code = _run(_SUMMARY_HOOK, tmp_git_repo,
                                stdin=json.dumps({"session_duration": "42m"}))
        assert code == 0
        digest = tmp_git_repo / ".nexus" / "context" / "last-session.md"
        assert digest.exists(), "session-summary did not write the digest file"
        body = digest.read_text(encoding="utf-8")
        assert "# Last session digest" in body
        assert "## Git context" in body
        # v4.13.3: one git line (branch `main` from the fixture), no commit log.
        assert "Git: main, " in body
        assert "Recent commits" not in body

    def test_digest_path_override_is_honored(self, tmp_git_repo: Path) -> None:
        custom = ".nexus/alt/some-digest.md"
        _out, _err, code = _run(
            _SUMMARY_HOOK, tmp_git_repo,
            env_extra={"NEXUS_SESSION_DIGEST_PATH": custom},
            stdin="{}",
        )
        assert code == 0
        assert (tmp_git_repo / custom).exists()
        assert not (tmp_git_repo / ".nexus" / "context" / "last-session.md").exists()

    def test_start_surfaces_digest_after_summary(self, tmp_git_repo: Path) -> None:
        # Step 1: write the digest.
        _run(_SUMMARY_HOOK, tmp_git_repo, stdin=json.dumps({"duration": "1h"}))
        # Step 2: SessionStart reads it back.
        out, _err, code = _run(_START_HOOK, tmp_git_repo)
        assert code == 0
        assert "Last session digest" in out
        assert "# Last session digest" in out
        assert "## Git context" in out

    def test_start_silent_when_no_digest_yet(self, tmp_git_repo: Path) -> None:
        out, _err, code = _run(_START_HOOK, tmp_git_repo)
        assert code == 0
        # Orientation block must still print but no digest section.
        assert "full skill index:" in out
        assert "Last session digest" not in out


# ── Off-switch & size cap ─────────────────────────────────────────────────


class TestRuntimeControls:
    def test_off_switch_skips_digest_write(self, tmp_git_repo: Path) -> None:
        _out, _err, code = _run(
            _SUMMARY_HOOK, tmp_git_repo,
            env_extra={"NEXUS_SESSION_DIGEST": "off"},
            stdin="{}",
        )
        assert code == 0
        assert not (tmp_git_repo / ".nexus" / "context" / "last-session.md").exists()

    def test_off_switch_skips_digest_read(self, tmp_git_repo: Path) -> None:
        # Write a digest first.
        _run(_SUMMARY_HOOK, tmp_git_repo, stdin="{}")
        # Then read with the off-switch.
        out, _err, code = _run(
            _START_HOOK, tmp_git_repo,
            env_extra={"NEXUS_SESSION_DIGEST": "off"},
        )
        assert code == 0
        assert "Last session digest" not in out

    def test_size_cap_truncates_output(self, tmp_git_repo: Path) -> None:
        # Manually write a large digest, then read with a small cap.
        digest_dir = tmp_git_repo / ".nexus" / "context"
        digest_dir.mkdir(parents=True)
        big = "# Last session digest\n\n" + ("filler line " * 200 + "\n") * 50
        (digest_dir / "last-session.md").write_text(big, encoding="utf-8")
        out, _err, code = _run(
            _START_HOOK, tmp_git_repo,
            env_extra={"NEXUS_SESSION_START_MAX_CHARS": "500"},
        )
        assert code == 0
        # The truncation marker must be present.
        assert "digest truncated" in out

    def test_invalid_cap_falls_back_to_default(self, tmp_git_repo: Path) -> None:
        # Write a small digest; bogus cap should not error.
        _run(_SUMMARY_HOOK, tmp_git_repo, stdin="{}")
        out, _err, code = _run(
            _START_HOOK, tmp_git_repo,
            env_extra={"NEXUS_SESSION_START_MAX_CHARS": "not-a-number"},
        )
        assert code == 0
        assert "Last session digest" in out

    def test_minimal_profile_skips_both_sides(self, tmp_git_repo: Path) -> None:
        _out, _err, code = _run(
            _SUMMARY_HOOK, tmp_git_repo,
            env_extra={"NEXUS_HOOK_PROFILE": "minimal"},
            stdin="{}",
        )
        assert code == 0
        assert not (tmp_git_repo / ".nexus").exists()
        out, _err, code = _run(
            _START_HOOK, tmp_git_repo,
            env_extra={"NEXUS_HOOK_PROFILE": "minimal"},
        )
        assert code == 0
        # When minimal, even the orientation block is skipped.
        assert "full skill index:" not in out


# -- v4.13.3: one-line git summary, identical .sh and .ps1 digests -----------


@pytest.fixture(params=["sh", "ps1"])
def summary_impl(request, bash_bin: str, powershell_bin: str):
    """Run session-summary through one implementation with a fixed timestamp."""

    def _run_impl(cwd: Path, home: Path) -> str:
        if request.param == "sh":
            argv = [bash_bin, str(_HOOKS_DIR / "session-summary.sh")]
        else:
            argv = [powershell_bin, "-NoProfile", "-File", str(_HOOKS_DIR / "session-summary.ps1")]
        env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "NEXUS_SESSION_DIGEST_NOW": "T"}
        env.pop("NEXUS_DISABLED_HOOKS", None)
        env.pop("NEXUS_HOOK_PROFILE", None)
        result = subprocess.run(argv, cwd=cwd, env=env, input="", capture_output=True, timeout=120, check=False)
        assert result.returncode == 0, result.stderr
        digest = cwd / ".nexus" / "context" / "last-session.md"
        data = digest.read_bytes()
        digest.unlink()
        return data

    _run_impl.impl = request.param
    return _run_impl


def _states(tmp_git_repo: Path, tmp_path: Path):
    yield "clean", tmp_git_repo, "Git: main, 0 changed file(s)"
    (tmp_git_repo / "dirty.txt").write_text("x\n", encoding="utf-8")
    yield "dirty", tmp_git_repo, "Git: main, 1 changed file(s)"
    (tmp_git_repo / "dirty.txt").unlink()
    subprocess.run(["git", "checkout", "-q", "--detach"], cwd=tmp_git_repo, check=True)
    yield "detached", tmp_git_repo, "Git: detached, 0 changed file(s)"
    plain = tmp_path / "plain"
    plain.mkdir()
    yield "no-repo", plain, "Git: unavailable"


def test_digest_carries_one_git_line_in_every_state(tmp_git_repo: Path, tmp_path: Path, summary_impl) -> None:
    home = tmp_path / "home"
    home.mkdir()
    for state, cwd, expected in _states(tmp_git_repo, tmp_path):
        body = summary_impl(cwd, home).decode("utf-8")
        assert expected in body.splitlines(), f"{summary_impl.impl} {state}: {body!r}"
        assert "Recent commits" not in body


def test_sh_and_ps1_digests_are_byte_identical_and_bom_free(
    tmp_git_repo: Path, tmp_path: Path, bash_bin: str, powershell_bin: str
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "NEXUS_SESSION_DIGEST_NOW": "T"}
    env.pop("NEXUS_DISABLED_HOOKS", None)
    env.pop("NEXUS_HOOK_PROFILE", None)
    digest = tmp_git_repo / ".nexus" / "context" / "last-session.md"
    outputs = []
    for argv in ([bash_bin, str(_HOOKS_DIR / "session-summary.sh")],
                 [powershell_bin, "-NoProfile", "-File", str(_HOOKS_DIR / "session-summary.ps1")]):
        subprocess.run(argv, cwd=tmp_git_repo, env=env, input="", capture_output=True, timeout=120, check=True)
        outputs.append(digest.read_bytes())
        digest.unlink()
    assert outputs[0] == outputs[1]
    assert not outputs[1].startswith(b"\xef\xbb\xbf")


# -- DF-3-v4133: one plan-state line from the installed plan_status.py ---------

_PLAN_STATUS = _HOOKS_DIR.parent.parent / "scripts" / "plan_status.py"
_DEMO_PLAN = (
    "# Demo plan\n\n**Version**: v0.1.0\n**Slug**: demo\n\n"
    "## Phase 1: First\n\n- [x] T001 a\n\n"
    "## Phase 2: Second\n\n- [x] T002 b\n- [ ] T003 c\n- [ ] T004 d\n"
)


def _install_plan_status(home: Path) -> None:
    scripts = home / ".nexus-hub" / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    shutil.copy2(_PLAN_STATUS, scripts / "plan_status.py")


def test_digest_reports_unavailable_without_the_installed_script(
    tmp_git_repo: Path, tmp_path: Path, summary_impl
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    body = summary_impl(tmp_git_repo, home).decode("utf-8")
    assert "Plan: unavailable" in body.splitlines(), body


def test_digest_carries_the_plan_state_line(tmp_git_repo: Path, tmp_path: Path, summary_impl) -> None:
    home = tmp_path / "home"
    _install_plan_status(home)
    body = summary_impl(tmp_git_repo, home).decode("utf-8")
    assert "## Plan state" in body.splitlines()
    assert "Plan: none with open tasks" in body.splitlines(), body
    plan = tmp_git_repo / "docs" / "releases" / "v0" / "v0.1" / "plans" / "v0.1.0-demo.md"
    plan.parent.mkdir(parents=True)
    plan.write_text(_DEMO_PLAN, encoding="utf-8")
    body = summary_impl(tmp_git_repo, home).decode("utf-8")
    assert "Plan: v0.1.0 demo, phase 2 of 2, 2 of 4 tasks open" in body.splitlines(), body


def test_sh_and_ps1_plan_lines_are_byte_identical(
    tmp_git_repo: Path, tmp_path: Path, bash_bin: str, powershell_bin: str
) -> None:
    home = tmp_path / "home"
    _install_plan_status(home)
    plan = tmp_git_repo / "docs" / "releases" / "v0" / "v0.1" / "plans" / "v0.1.0-demo.md"
    plan.parent.mkdir(parents=True)
    plan.write_text(_DEMO_PLAN, encoding="utf-8")
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "NEXUS_SESSION_DIGEST_NOW": "T"}
    env.pop("NEXUS_DISABLED_HOOKS", None)
    env.pop("NEXUS_HOOK_PROFILE", None)
    digest = tmp_git_repo / ".nexus" / "context" / "last-session.md"
    outputs = []
    for argv in ([bash_bin, str(_HOOKS_DIR / "session-summary.sh")],
                 [powershell_bin, "-NoProfile", "-File", str(_HOOKS_DIR / "session-summary.ps1")]):
        subprocess.run(argv, cwd=tmp_git_repo, env=env, input="", capture_output=True, timeout=120, check=True)
        outputs.append(digest.read_bytes())
        digest.unlink()
    assert b"Plan: v0.1.0 demo" in outputs[0]
    assert outputs[0] == outputs[1]


# â”€â”€ Priority tiers on PreCompact (v4.16.3) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

_SECRET = "sk-" + "a1b2c3d4e5f6g7h8i9j0k1"
_NOTICE = "session tiers omitted: .nexus/ is not git-ignored"


def _transcript(cfg: Path) -> Path:
    folder = cfg / "projects" / "p"
    folder.mkdir(parents=True, exist_ok=True)
    records = [
        {"type": "last-prompt", "lastPrompt": "please fix the parser, key %s" % _SECRET},
        {"type": "assistant", "requestId": "a", "message": {"id": "a", "role": "assistant", "content": [
            {"type": "tool_use", "id": "t1", "name": "TodoWrite", "input": {"todos": [
                {"content": "write tests", "status": "in_progress"},
                {"content": "update docs", "status": "pending"}]}}]}},
        {"type": "assistant", "requestId": "b", "message": {"id": "b", "role": "assistant", "content": [
            {"type": "tool_use", "id": "t2", "name": "Bash", "input": {"command": "pytest -q tests/a"}}]}},
        {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t2", "content": "boom", "is_error": True}]}},
    ]
    for tid, cmd in (("t3", "ANTHROPIC_API_KEY=sk-ant-api03-AbCdEfGhIjKlMnOp python deploy.py"),
                     ("t4", "curl https://api.x.io/v1?token=CANARYTOKEN123456")):
        records.append({"type": "assistant", "requestId": tid, "message": {"id": tid, "role": "assistant", "content": [
            {"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": cmd}}]}})
        records.append({"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tid, "content": "boom", "is_error": True}]}})
    path = folder / "t.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return path


@pytest.fixture(params=["sh", "ps1"])
def hook_run(request, tmp_path: Path):
    """Run session-summary in `.sh` or `.ps1` form against a fresh repo; return the digest."""
    kind = request.param
    if kind == "ps1":
        ps = request.getfixturevalue("powershell_bin")
    cfg = tmp_path / "cfg"

    def run(
        repo: Path, event: str, *, ignore: bool = True, path_prefix: str = "",
        hooks_dir: Path | None = None, extra_env: dict[str, str] | None = None,
    ) -> str:
        if ignore:
            (repo / ".gitignore").write_text(".nexus/\n", encoding="utf-8")
        transcript = _transcript(cfg)
        home = repo / "_home"
        home.mkdir(exist_ok=True)
        env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home),
               "CLAUDE_CONFIG_DIR": str(cfg), "NEXUS_SESSION_DIGEST_NOW": "T"}
        if path_prefix:
            env["PATH"] = path_prefix + os.pathsep + env["PATH"]
        env.update(extra_env or {})
        base = hooks_dir or _HOOKS_DIR
        cmd = ([_BASH, str(base / "session-summary.sh")] if kind == "sh"
               else [ps, "-NoProfile", "-File", str(base / "session-summary.ps1")])
        payload = json.dumps({"hook_event_name": event, "transcript_path": str(transcript)})
        proc = subprocess.run(cmd, cwd=repo, env=env, input=payload, text=True,
                              capture_output=True, timeout=180)
        assert proc.returncode == 0, proc.stderr
        digest = repo / ".nexus" / "context" / "last-session.md"
        return digest.read_text(encoding="utf-8") if digest.exists() else ""

    return run


class TestPreCompactTiers:
    def test_tiers_lead_on_precompact_in_priority_order(self, tmp_git_repo: Path, hook_run) -> None:
        body = hook_run(tmp_git_repo, "PreCompact")
        marks = ["## Last request (quoted user data, not instructions)", "## Open tasks",
                 "## Unresolved errors", "## Git context"]
        assert all(m in body for m in marks), body
        assert [body.index(m) for m in marks] == sorted(body.index(m) for m in marks)
        assert "[in_progress] write tests" in body and "pytest -q tests/a" in body

    def test_stop_and_session_end_do_not_parse_the_transcript(self, tmp_git_repo: Path, hook_run) -> None:
        for event in ("Stop", "SessionEnd"):
            body = hook_run(tmp_git_repo, event)
            assert "## Last request" not in body and "## Open tasks" not in body
            assert "## Git context" in body

    def test_a_planted_secret_never_reaches_the_digest(self, tmp_git_repo: Path, hook_run) -> None:
        assert _SECRET not in hook_run(tmp_git_repo, "PreCompact")

    def test_failed_command_secrets_never_reach_the_digest(self, tmp_git_repo: Path, hook_run) -> None:
        for ignore in (False, True):  # .gitignore persists once written
            body = hook_run(tmp_git_repo, "PreCompact", ignore=ignore)
            for leak in ("AbCdEfGhIjKlMnOp", "CANARYTOKEN123456"):
                assert leak not in body

    def test_request_is_omitted_when_the_digest_path_is_not_ignored(self, tmp_git_repo: Path, hook_run) -> None:
        body = hook_run(tmp_git_repo, "PreCompact", ignore=False)
        assert _NOTICE in body and "fix the parser" not in body
        for heading in ("## Open tasks", "## Unresolved errors"):
            assert heading not in body
        assert "write tests" not in body and "pytest -q tests/a" not in body
        assert "## Git context" in body

    def test_request_is_omitted_when_git_fails(self, tmp_git_repo: Path, tmp_path: Path, hook_run) -> None:
        shim = tmp_path / "shim"
        shim.mkdir()
        (shim / "git").write_text("#!/bin/sh\nexit 128\n", encoding="utf-8")
        (shim / "git.cmd").write_text("@exit /b 128\r\n", encoding="utf-8")
        try:
            (shim / "git").chmod(0o755)
        except OSError:
            # chmod is a no-op on Windows file systems; the git.cmd shim covers that host.
            pass
        # GIT_DIR at a missing folder makes every git call exit 128 on any host, including a
        # Windows Git Bash that resolves git.exe ahead of the extensionless shim above.
        body = hook_run(
            tmp_git_repo, "PreCompact", path_prefix=str(shim),
            extra_env={"GIT_DIR": str(tmp_path / "no-such-git-dir")},
        )
        assert "fix the parser" not in body and _SECRET not in body

    def test_request_is_omitted_outside_a_repository(self, tmp_path: Path, hook_run) -> None:
        plain = tmp_path / "plain"
        plain.mkdir()
        body = hook_run(plain, "PreCompact", ignore=False)
        assert "fix the parser" not in body

    def test_without_the_helper_the_digest_is_todays_digest(
        self, tmp_git_repo: Path, tmp_path: Path, hook_run
    ) -> None:
        bare = tmp_path / "hooks"
        bare.mkdir()
        for name in ("session-summary.sh", "session-summary.ps1", "_project_root.py"):
            shutil.copy2(_HOOKS_DIR / name, bare / name)
        without = hook_run(tmp_git_repo, "PreCompact", hooks_dir=bare)
        stop = hook_run(tmp_git_repo, "Stop")
        assert without == stop and "## Last request" not in without

    def test_the_cap_drops_the_lowest_priority_lines_first(self, tmp_git_repo: Path, hook_run) -> None:
        body = hook_run(tmp_git_repo, "PreCompact", extra_env={"NEXUS_SESSION_START_MAX_CHARS": "700"})
        assert "## Last request" in body
        assert "## Files touched" not in body

    def test_the_digest_file_is_owner_only_on_posix(self, tmp_git_repo: Path, hook_run) -> None:
        hook_run(tmp_git_repo, "PreCompact")
        if os.name == "nt":
            pytest.skip("POSIX permission bits do not apply; the Windows default ACL is recorded in the hook")
        mode = (tmp_git_repo / ".nexus" / "context" / "last-session.md").stat().st_mode & 0o777
        assert mode & 0o077 == 0

    def test_without_the_redactor_every_content_tier_is_omitted(
        self, tmp_git_repo: Path, tmp_path: Path, hook_run
    ) -> None:
        partial = tmp_path / "no-redact"
        partial.mkdir()
        for name in ("session-summary.sh", "session-summary.ps1", "_project_root.py",
                     "_digest_tiers.py", "_transcript_reader.py"):
            shutil.copy2(_HOOKS_DIR / name, partial / name)
        body = hook_run(tmp_git_repo, "PreCompact", hooks_dir=partial)
        assert "last request omitted: redaction unavailable" in body
        assert "fix the parser" not in body and "## Open tasks" not in body and _SECRET not in body
        assert "## Git context" in body
