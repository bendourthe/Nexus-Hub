"""The pre-push size guard, driven by real pushes to a local bare remote.

Every behavioral test runs against both implementations: catalog/hooks/pre-push
(bash, run by git through its own sh) and catalog/hooks/pre-push.ps1 (run by a
two-line sh hook that calls PowerShell). The contract they are held to is
docs/releases/v4/v4.17/development/v4.17.0-phase-1-baseline.md.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASH_HOOK = ROOT / "catalog" / "hooks" / "pre-push"
PS1_HOOK = ROOT / "catalog" / "hooks" / "pre-push.ps1"
TAG = "[Nexus-Hub: pre-push]"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ZERO = "0" * 40
IMPLEMENTATIONS = ("bash", "powershell")


def _powershell() -> str | None:
    if os.name == "nt":
        return shutil.which("powershell") or shutil.which("pwsh")
    return shutil.which("pwsh")


class Repo:
    """A work tree with a bare 'origin', isolated from the developer's git config."""

    def __init__(self, base: Path) -> None:
        home = base / "home"
        config = home / "gitconfig"
        self.env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("GIT_", "NEXUS_PUSH_"))
        }
        self.env.update(
            HOME=str(home),
            USERPROFILE=str(home),
            GIT_CONFIG_GLOBAL=str(config),
            GIT_CONFIG_NOSYSTEM="1",
            # Small limit so ordinary tests stay fast; the default has its own test.
            NEXUS_PUSH_MAX_BLOB_BYTES="1000",
        )
        self.remote = base / "origin.git"
        self.work = base / "work"

    @classmethod
    def create(cls, base: Path) -> Repo:
        repo = cls(base)
        (base / "home").mkdir()
        (base / "home" / "gitconfig").write_text(
            "[user]\n\tname = Test User\n\temail = test@example.invalid\n"
            "[init]\n\tdefaultBranch = main\n[core]\n\tautocrlf = false\n",
            encoding="utf-8",
        )
        repo.git("init", "-q", "--bare", str(repo.remote), cwd=base)
        repo.git("init", "-q", str(repo.work), cwd=base)
        # Relative, so a copied template still points at its own remote.
        repo.git("remote", "add", "origin", "../origin.git")
        repo.commit("seed.txt", b"seed\n")
        repo.git("push", "-q", "-u", "origin", "main")
        return repo

    def run(
        self, *argv: str, cwd: Path | None = None, **env: str
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *argv],
            cwd=str(cwd or self.work),
            env={**self.env, **env},
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            creationflags=NO_WINDOW,
            check=False,
        )

    def git(self, *argv: str, cwd: Path | None = None) -> str:
        proc = self.run(*argv, cwd=cwd)
        assert proc.returncode == 0, f"git {' '.join(argv)} failed:\n{proc.stderr}"
        return proc.stdout.strip()

    def commit(self, name: str, content: bytes) -> str:
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        self.git("add", "--", name)
        self.git("commit", "-q", "-m", f"add {name}")
        return self.git("rev-parse", "HEAD")

    def install(self, impl: str) -> None:
        hook = self.work / ".git" / "hooks" / "pre-push"
        hook.parent.mkdir(exist_ok=True)
        if impl == "bash":
            hook.write_bytes(BASH_HOOK.read_bytes())
        else:
            shell = _powershell()
            if shell is None:
                pytest.skip(
                    "PowerShell (pwsh or powershell) is unavailable on this host"
                )
            hook.write_bytes(
                (
                    "#!/bin/sh\n"
                    f'exec "{Path(shell).as_posix()}" -NoProfile -ExecutionPolicy Bypass '
                    f'-File "{PS1_HOOK.as_posix()}" "$@"\n'
                ).encode("utf-8")
            )
        hook.chmod(0o755)

    def hook(self, payload: str, **env: str) -> subprocess.CompletedProcess[str]:
        """Run the installed hook on a chosen stdin payload, through git."""
        stdin = self.work.parent / "payload.txt"
        stdin.write_bytes(payload.encode("utf-8"))
        return self.run(
            "hook",
            "run",
            f"--to-stdin={stdin}",
            "pre-push",
            "--",
            "origin",
            str(self.remote),
            **env,
        )

    def remote_head(self, branch: str = "main") -> str:
        return self.git("--git-dir", str(self.remote), "rev-parse", branch)


def said(proc: subprocess.CompletedProcess[str]) -> list[str]:
    return [line.strip() for line in proc.stderr.splitlines() if TAG in line]


@pytest.fixture(scope="module")
def template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One seeded work tree and remote, copied per test to save process launches."""
    base = tmp_path_factory.mktemp("push-template")
    Repo.create(base)
    return base


def _copy(template: Path, tmp_path: Path) -> Repo:
    base = tmp_path / "repo"
    shutil.copytree(template, base)
    return Repo(base)


@pytest.fixture(params=IMPLEMENTATIONS)
def repo(request: pytest.FixtureRequest, template: Path, tmp_path: Path) -> Repo:
    made = _copy(template, tmp_path)
    made.install(request.param)
    return made


def test_oversized_file_is_refused_and_named(repo: Repo) -> None:
    before = repo.remote_head()
    repo.commit("data/big.bin", os.urandom(2000))

    proc = repo.run("push", "origin", "main")

    assert proc.returncode != 0, proc.stderr
    output = "\n".join(said(proc))
    assert "Push refused" in output
    assert "data/big.bin  1.9 KiB (2000 bytes)" in output
    assert "(1000 bytes)" in output
    assert "NEXUS_PUSH_ALLOW_LARGE=1" in output
    assert repo.remote_head() == before


def test_clean_push_is_silent(repo: Repo) -> None:
    head = repo.commit("small.txt", b"small\n")

    proc = repo.run("push", "origin", "main")

    assert proc.returncode == 0, proc.stderr
    assert said(proc) == []
    assert repo.remote_head() == head


def test_a_file_at_the_limit_passes_and_one_byte_more_is_refused(repo: Repo) -> None:
    repo.commit("at-limit.bin", os.urandom(1000))
    assert said(repo.run("push", "origin", "main")) == []

    repo.commit("over-limit.bin", os.urandom(1001))
    proc = repo.run("push", "origin", "main")

    assert proc.returncode != 0
    assert "over-limit.bin" in proc.stderr
    assert "at-limit.bin" not in "\n".join(said(proc))


def test_default_limit_is_ten_mebibytes(repo: Repo) -> None:
    del repo.env["NEXUS_PUSH_MAX_BLOB_BYTES"]
    repo.commit("ten.bin", os.urandom(10 * 1024 * 1024))
    at_limit = repo.run("push", "origin", "main")
    assert at_limit.returncode == 0, at_limit.stderr
    assert said(at_limit) == []

    repo.commit("over.bin", os.urandom(10 * 1024 * 1024 + 1))
    proc = repo.run("push", "origin", "main")

    assert proc.returncode != 0
    output = "\n".join(said(proc))
    assert "10.0 MiB (10485760 bytes) per-file limit" in output
    assert "over.bin  10.0 MiB (10485761 bytes)" in output


def test_history_the_remote_already_has_is_not_rechecked(repo: Repo) -> None:
    repo.commit("old-big.bin", os.urandom(2000))
    assert (
        repo.run("push", "origin", "main", NEXUS_PUSH_ALLOW_LARGE="1").returncode == 0
    )

    repo.commit("later.txt", b"later\n")
    again = repo.run("push", "origin", "main")
    assert again.returncode == 0, again.stderr
    assert said(again) == []

    repo.git("checkout", "-q", "-b", "topic")
    repo.commit("topic.txt", b"topic\n")
    first_push = repo.run("push", "origin", "topic")
    assert first_push.returncode == 0, first_push.stderr
    assert said(first_push) == []


def test_first_push_of_a_new_branch_is_checked(repo: Repo) -> None:
    repo.git("checkout", "-q", "-b", "feature")
    repo.commit("feature-big.bin", os.urandom(2000))

    proc = repo.run("push", "origin", "feature")

    assert proc.returncode != 0
    assert "feature-big.bin" in "\n".join(said(proc))


def test_branch_deletion_is_a_no_op(repo: Repo) -> None:
    repo.git("checkout", "-q", "-b", "gone")
    repo.commit("gone-big.bin", os.urandom(2000))
    assert (
        repo.run("push", "origin", "gone", NEXUS_PUSH_ALLOW_LARGE="1").returncode == 0
    )

    proc = repo.run("push", "origin", ":gone")

    assert proc.returncode == 0, proc.stderr
    assert said(proc) == []


def test_file_removed_later_in_the_same_push_is_still_refused(repo: Repo) -> None:
    repo.commit("oops.bin", os.urandom(2000))
    repo.git("rm", "-q", "oops.bin")
    repo.git("commit", "-q", "-m", "remove oops.bin")

    proc = repo.run("push", "origin", "main")

    assert proc.returncode != 0
    assert "oops.bin  1.9 KiB (2000 bytes)" in "\n".join(said(proc))


def test_git_lfs_pointer_passes(repo: Repo) -> None:
    # What git-lfs commits, and therefore what a push carries, is this pointer. No
    # .gitattributes here, so this needs no git-lfs; the real round trip is below.
    pointer = (
        b"version https://git-lfs.github.com/spec/v1\n"
        b"oid sha256:4d7a214614ab2935c943f9e0ff69d22eadbb8f32b1258daaa5e2ca24d17e2393\n"
        b"size 2147483648\n"
    )
    head = repo.commit("capture.bin", pointer)

    proc = repo.run("push", "origin", "main")

    assert proc.returncode == 0, proc.stderr
    assert said(proc) == []
    assert repo.remote_head() == head


def test_bypass_variable_allows_the_push_and_lists_the_file(repo: Repo) -> None:
    head = repo.commit("asset.bin", os.urandom(2000))

    proc = repo.run("push", "origin", "main", NEXUS_PUSH_ALLOW_LARGE="1")

    assert proc.returncode == 0, proc.stderr
    output = "\n".join(said(proc))
    assert "allowing files larger than" in output and "asset.bin" in output
    assert "refused" not in output
    assert repo.remote_head() == head


def test_invalid_limit_warns_and_uses_the_default(repo: Repo) -> None:
    repo.commit("medium.bin", os.urandom(2000))

    proc = repo.run("push", "origin", "main", NEXUS_PUSH_MAX_BLOB_BYTES="10MB")

    assert proc.returncode == 0, proc.stderr
    assert said(proc) == [
        f"{TAG} WARNING: NEXUS_PUSH_MAX_BLOB_BYTES is not a positive whole number of bytes; using 10485760."
    ]


@pytest.mark.parametrize(
    "payload",
    [
        "not a ref update\n",
        f"refs/heads/main {'f' * 40} refs/heads/main {ZERO}\n",
    ],
    ids=["malformed-line", "unknown-object"],
)
def test_internal_errors_fail_open_with_a_warning(repo: Repo, payload: str) -> None:
    proc = repo.hook(payload)

    assert proc.returncode == 0, proc.stderr
    assert any(
        "WARNING: size check skipped" in line for line in said(proc)
    ), proc.stderr


def test_one_bad_line_does_not_hide_an_oversized_ref(repo: Repo) -> None:
    head = repo.commit("big.bin", os.urandom(2000))

    proc = repo.hook(f"garbage\nrefs/heads/main {head} refs/heads/main {ZERO}\n")

    assert proc.returncode == 1
    assert "big.bin" in "\n".join(said(proc))


def test_empty_input_is_silent(repo: Repo) -> None:
    proc = repo.hook("")

    assert proc.returncode == 0, proc.stderr
    assert said(proc) == [] and proc.stdout == ""


def test_unknown_remote_commit_is_still_checked(repo: Repo) -> None:
    head = repo.commit("big.bin", os.urandom(2000))

    proc = repo.hook(f"refs/heads/main {head} refs/heads/main {'a' * 40}\n")

    assert proc.returncode == 1, proc.stderr
    assert "big.bin" in "\n".join(said(proc))


def test_merging_pushed_history_into_a_pushed_branch_is_not_refused(repo: Repo) -> None:
    repo.git("checkout", "-q", "-b", "side")
    repo.commit("side.txt", b"side\n")
    repo.git("push", "-q", "origin", "side")
    repo.git("checkout", "-q", "main")
    repo.commit("main-big.bin", os.urandom(2000))
    assert (
        repo.run("push", "origin", "main", NEXUS_PUSH_ALLOW_LARGE="1").returncode == 0
    )
    repo.git("checkout", "-q", "side")
    repo.git("merge", "-q", "--no-ff", "-m", "merge main", "main")

    proc = repo.run("push", "origin", "side")

    assert proc.returncode == 0, proc.stderr
    assert said(proc) == []


def test_every_path_of_an_oversized_object_is_named(repo: Repo) -> None:
    content = os.urandom(2000)
    repo.commit("a dir/first copy.bin", content)
    repo.commit("donn\u00e9es.bin", content)

    proc = repo.run("push", "origin", "main")

    assert proc.returncode != 0
    output = "\n".join(said(proc))
    assert "a dir/first copy.bin  1.9 KiB" in output
    assert "donn\u00e9es.bin  1.9 KiB" in output


def test_both_implementations_give_the_same_verdict_and_message(
    template: Path, tmp_path: Path
) -> None:
    made = _copy(template, tmp_path)
    made.commit("data/one.bin", os.urandom(2000))
    made.commit("two words.bin", os.urandom(3 * 1024 * 1024))
    head = made.commit("small.txt", b"small\n")
    payload = f"refs/heads/main {head} refs/heads/main {made.remote_head()}\n"
    results = {}
    for impl in IMPLEMENTATIONS:
        made.install(impl)
        proc = made.hook(payload)
        results[impl] = (proc.returncode, said(proc))

    assert results["bash"] == results["powershell"]
    assert results["bash"][0] == 1
    assert any(
        "two words.bin  3.0 MiB (3145728 bytes)" in line for line in results["bash"][1]
    )


def _push_big(repo: Repo, *refspec: str) -> None:
    proc = repo.run("push", "origin", *refspec, NEXUS_PUSH_ALLOW_LARGE="1")
    assert proc.returncode == 0, proc.stderr


def _assert_passes_silently(repo: Repo, *refspec: str) -> None:
    proc = repo.run("push", "origin", *refspec)
    assert proc.returncode == 0, proc.stderr
    assert said(proc) == []


def test_restoring_a_file_the_remote_already_has_passes(repo: Repo) -> None:
    repo.commit("old.bin", os.urandom(2000))
    _push_big(repo, "main")
    repo.git("rm", "-q", "old.bin")
    repo.git("commit", "-q", "-m", "remove old.bin")
    repo.git("push", "-q", "origin", "main")
    repo.git("revert", "--no-edit", "HEAD")

    _assert_passes_silently(repo, "main")


def test_cherry_pick_and_copy_from_a_pushed_branch_pass(repo: Repo) -> None:
    repo.git("checkout", "-q", "-b", "rel")
    picked = repo.commit("asset.bin", os.urandom(2000))
    repo.commit("rel.txt", b"rel\n")
    _push_big(repo, "rel")
    repo.git("checkout", "-q", "main")
    repo.commit("main.txt", b"main\n")
    repo.git("push", "-q", "origin", "main")

    repo.git("cherry-pick", picked)
    _assert_passes_silently(repo, "main")

    repo.git("checkout", "-q", "-b", "take", "HEAD~1")
    repo.git("checkout", "rel", "--", "asset.bin")
    repo.git("commit", "-q", "-m", "copy asset.bin")
    _assert_passes_silently(repo, "take")


def test_history_the_remote_holds_only_through_a_tag_passes(repo: Repo) -> None:
    repo.git("checkout", "-q", "--detach")
    repo.commit("release.bin", os.urandom(2000))
    repo.git("tag", "v1.0")
    _push_big(repo, "v1.0")

    _assert_passes_silently(repo, "v1.0^{commit}:refs/heads/from-tag")
    repo.git("tag", "-a", "-m", "again", "v1.0.1")
    _assert_passes_silently(repo, "v1.0.1")
    repo.git("checkout", "-q", "-b", "hotfix", "v1.0")
    repo.commit("fix.txt", b"fix\n")
    _assert_passes_silently(repo, "hotfix")


def test_content_only_another_remote_has_is_refused(repo: Repo) -> None:
    repo.commit("big.bin", os.urandom(2000))
    _push_big(repo, "main")
    fork = repo.work.parent / "fork.git"
    repo.git("init", "-q", "--bare", str(fork))
    repo.git("remote", "add", "fork", "../fork.git")

    proc = repo.run("push", "fork", "main")

    assert proc.returncode != 0, proc.stderr
    assert "big.bin" in "\n".join(said(proc))


def test_a_source_ref_containing_spaces_is_still_checked(repo: Repo) -> None:
    repo.commit("big.bin", os.urandom(2000))

    proc = repo.run("push", "origin", ":/add big.bin:refs/heads/sneak")

    assert proc.returncode != 0, proc.stderr
    assert "big.bin" in "\n".join(said(proc))


def test_an_unanswered_destination_keeps_the_refusal(repo: Repo) -> None:
    repo.commit("old.bin", os.urandom(2000))
    _push_big(repo, "main")
    repo.git("rm", "-q", "old.bin")
    repo.git("commit", "-q", "-m", "remove old.bin")
    repo.git("push", "-q", "origin", "main")
    repo.git("revert", "--no-edit", "HEAD")
    head = repo.git("rev-parse", "HEAD")
    payload = f"refs/heads/main {head} refs/heads/main {repo.remote_head()}\n"
    # Tracking refs would clear the file, but nothing says they are still true.
    repo.remote.rename(repo.work.parent / "moved.git")

    proc = repo.hook(payload)

    assert proc.returncode == 1, proc.stderr
    output = "\n".join(said(proc))
    assert "could not confirm" in output and "old.bin" in output


def test_a_different_push_url_is_not_covered_by_tracking_refs(repo: Repo) -> None:
    repo.commit("big.bin", os.urandom(2000))
    _push_big(repo, "main")
    fork = repo.work.parent / "fork.git"
    repo.git("init", "-q", "--bare", str(fork))
    repo.git("remote", "set-url", "--push", "origin", "../fork.git")

    proc = repo.run("push", "origin", "main")

    assert proc.returncode != 0, proc.stderr
    assert "big.bin" in "\n".join(said(proc))


def test_a_remote_repointed_to_an_empty_repository_is_checked(repo: Repo) -> None:
    repo.commit("big.bin", os.urandom(2000))
    _push_big(repo, "main")
    repo.git("init", "-q", "--bare", str(repo.work.parent / "newhome.git"))
    # The tracking refs still describe the old home.
    repo.git("remote", "set-url", "origin", "../newhome.git")

    proc = repo.run("push", "origin", "main")

    assert proc.returncode != 0, proc.stderr
    assert "big.bin" in "\n".join(said(proc))


def test_a_branch_deleted_on_the_server_does_not_cover_its_content(repo: Repo) -> None:
    repo.git("checkout", "-q", "-b", "gone")
    repo.commit("big.bin", os.urandom(2000))
    _push_big(repo, "gone")
    # Deleted by someone else: refs/remotes/origin/gone stays behind locally.
    repo.git("--git-dir", str(repo.remote), "branch", "-q", "-D", "gone")
    repo.git("checkout", "-q", "-b", "again")
    repo.commit("more.txt", b"more\n")

    proc = repo.run("push", "origin", "again")

    assert proc.returncode != 0, proc.stderr
    assert "big.bin" in "\n".join(said(proc))


@pytest.mark.parametrize("impl", IMPLEMENTATIONS)
def test_a_partial_clone_is_checked_without_downloading_history(
    impl: str, template: Path, tmp_path: Path
) -> None:
    repo = _copy(template, tmp_path)
    for number in range(4):
        repo.commit("f.txt", f"{number}\n".encode())
    repo.git("push", "-q", "origin", "main")
    server = str(repo.remote)
    repo.git("--git-dir", server, "config", "uploadpack.allowFilter", "true")
    base = repo.work.parent
    repo.git("clone", "-q", "--bare", server, str(base / "fork.git"), cwd=base)
    url = repo.remote.as_uri()
    repo.git("clone", "-q", "--filter=blob:none", url, str(base / "partial"), cwd=base)
    repo.work = base / "partial"
    repo.install(impl)
    repo.commit("big.bin", os.urandom(2000))
    packs = repo.work / ".git" / "objects" / "pack"
    before = sorted(packs.glob("*.pack"))

    refused = repo.run("push", "origin", "main")

    assert refused.returncode != 0, refused.stderr
    assert "big.bin" in "\n".join(said(refused))
    assert sorted(packs.glob("*.pack")) == before

    # The history's source is now unreachable; the candidates must still be refused.
    repo.git("remote", "set-url", "origin", "file:///nonexistent/gone.git")
    repo.git("remote", "add", "fork", "../fork.git")
    proc = repo.run("push", "fork", "main")

    assert proc.returncode != 0, proc.stderr
    assert "big.bin" in "\n".join(said(proc))


@pytest.mark.skipif(
    os.name == "nt", reason="Linux caps one argument at 128 KiB; slow on Windows"
)
def test_thousands_of_oversized_files_are_all_refused(repo: Repo) -> None:
    for number in range(4000):
        (repo.work / f"f{number}.bin").write_bytes(os.urandom(64))
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "many")

    proc = repo.run("push", "origin", "main", NEXUS_PUSH_MAX_BLOB_BYTES="10")

    assert proc.returncode != 0, proc.stderr[-2000:]
    assert sum(".bin  64 bytes" in line for line in said(proc)) == 4000


def _commit_lfs_file(repo: Repo) -> str:
    if (
        shutil.which("git-lfs") is None
        and "git-lfs/" not in repo.run("lfs", "version").stdout
    ):
        pytest.skip("git-lfs is unavailable on this host")
    repo.git("lfs", "install", "--skip-repo")
    repo.commit(".gitattributes", b"*.bin filter=lfs diff=lfs merge=lfs -text\n")
    return repo.commit("asset.bin", os.urandom(2000))


def _lfs_objects(git_dir: Path) -> list[Path]:
    return [path for path in (git_dir / "lfs" / "objects").rglob("*") if path.is_file()]


def test_git_lfs_content_is_still_uploaded(repo: Repo) -> None:
    # git-lfs cannot install its own pre-push hook over ours, so ours must run it.
    head = _commit_lfs_file(repo)

    proc = repo.run("push", "origin", "main")

    assert proc.returncode == 0, proc.stderr
    assert said(proc) == []
    assert repo.remote_head() == head
    assert len(_lfs_objects(repo.remote)) == 1


def test_failed_git_lfs_upload_stops_the_push(repo: Repo) -> None:
    _commit_lfs_file(repo)
    before = repo.remote_head()
    for path in _lfs_objects(repo.work / ".git"):
        path.unlink()

    proc = repo.run("push", "origin", "main")

    assert proc.returncode != 0, proc.stderr
    assert repo.remote_head() == before


def test_hook_is_committed_with_unix_line_endings() -> None:
    # git runs the file through sh; a CRLF shebang would fail every push.
    assert b"\r" not in BASH_HOOK.read_bytes()
    proc = subprocess.run(
        ["git", "check-attr", "eol", "--", "catalog/hooks/pre-push"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=60,
        creationflags=NO_WINDOW,
        check=True,
    )
    assert proc.stdout.strip().endswith("eol: lf"), proc.stdout
