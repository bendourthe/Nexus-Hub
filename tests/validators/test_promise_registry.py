"""The promise registry and its documents cannot drift (v4.15.21).

The guard is two-way: a marker with no entry fails, an entry with no marker
fails, and an entry whose check CI does not collect on a named operating system
fails. Each failure mode below is shown to be SEEN, because a guard that cannot
see a defect passes for the wrong reason.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (str(REPO_ROOT), str(REPO_ROOT / "scripts")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import check_promise_registry as guard  # noqa: E402
from tests.validators._ci_reachability import assert_wired_into_ci  # noqa: E402

yaml = pytest.importorskip("yaml")


@pytest.fixture(scope="module")
def real_collection() -> guard.Collection:
    return guard.collect_ci(REPO_ROOT)


@pytest.fixture
def copy_root(tmp_path: Path) -> Path:
    """The registry and its documents, copied so a test can break one."""
    data = guard.load_registry(REPO_ROOT)
    files = {guard.REGISTRY.as_posix(), *data["documents"]}
    for check in data["checks"].values():
        if check["kind"] == "pytest":
            files.add(check["target"].split("::", 1)[0])
    for rel in files:
        destination = tmp_path / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / rel, destination)
    return tmp_path


def _registry(root: Path) -> dict:
    return json.loads((root / guard.REGISTRY).read_text(encoding="utf-8"))


def _save(root: Path, data: dict) -> None:
    (root / guard.REGISTRY).write_text(json.dumps(data), encoding="utf-8")


def test_the_live_registry_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert guard.main(["--root", str(REPO_ROOT)]) == 0
    assert "PASS:" in capsys.readouterr().out


def test_the_guard_runs_in_ci() -> None:
    assert_wired_into_ci("check_promise_registry.py")


def test_the_copy_is_clean_before_any_break(copy_root: Path, real_collection: guard.Collection) -> None:
    assert guard.validate(guard.load_registry(copy_root), copy_root, real_collection) == []


def test_a_deleted_readme_marker_is_named(copy_root: Path, real_collection: guard.Collection) -> None:
    readme = copy_root / "README.md"
    readme.write_text(readme.read_text(encoding="utf-8").replace("<!-- promise:handoff-in-chat -->", ""), encoding="utf-8")
    failures = guard.validate(guard.load_registry(copy_root), copy_root, real_collection)
    assert failures == ["unmarked promise handoff-in-chat: no promise:handoff-in-chat marker in README.md"]


def test_an_unknown_marker_is_named(copy_root: Path, real_collection: guard.Collection) -> None:
    guide = copy_root / "guides/website/nexus-hub-guide.html"
    guide.write_text(guide.read_text(encoding="utf-8") + "<!-- promise:made-up -->", encoding="utf-8")
    failures = guard.validate(guard.load_registry(copy_root), copy_root, real_collection)
    assert "unknown marker promise:made-up in guides/website/nexus-hub-guide.html (no registry entry)" in failures


def test_a_marker_in_an_unlisted_document_is_named(copy_root: Path, real_collection: guard.Collection) -> None:
    guide = copy_root / "guides/website/nexus-hub-guide.html"
    guide.write_text(guide.read_text(encoding="utf-8") + "<!-- promise:platform-cursor -->", encoding="utf-8")
    failures = guard.validate(guard.load_registry(copy_root), copy_root, real_collection)
    assert any("promise:platform-cursor in guides/website/nexus-hub-guide.html, but the entry does not list" in f for f in failures)


def test_the_chinese_readme_must_mirror_the_english_one(copy_root: Path, real_collection: guard.Collection) -> None:
    data = _registry(copy_root)
    promise = next(p for p in data["promises"] if p["id"] == "catalog-counts")
    promise["documents"].remove("README_zh.md")
    _save(copy_root, data)
    failures = guard.validate(guard.load_registry(copy_root), copy_root, real_collection)
    assert "promise catalog-counts must be marked in both README.md and README_zh.md" in failures


def test_a_duplicate_id_is_named(copy_root: Path, real_collection: guard.Collection) -> None:
    data = _registry(copy_root)
    data["promises"].append(dict(data["promises"][0]))
    _save(copy_root, data)
    failures = guard.validate(guard.load_registry(copy_root), copy_root, real_collection)
    assert f"duplicate promise id: {data['promises'][0]['id']}" in failures


def test_an_uncollected_check_is_named_with_its_os(copy_root: Path, real_collection: guard.Collection) -> None:
    uncollected = copy_root / "tests/uncollected/test_nowhere.py"
    uncollected.parent.mkdir(parents=True)
    uncollected.write_text("def test_nowhere():\n    pass\n", encoding="utf-8")
    data = _registry(copy_root)
    data["checks"]["bootstrap-smoke"] = {"kind": "pytest", "target": "tests/uncollected/test_nowhere.py::test_nowhere"}
    _save(copy_root, data)
    failures = guard.validate(guard.load_registry(copy_root), copy_root, real_collection)
    for os_name in ("linux", "macos", "windows"):
        assert f"promise install-one-line check bootstrap-smoke is not collected by CI on {os_name}" in failures


def test_a_check_collected_on_too_few_systems_names_the_missing_one(copy_root: Path, real_collection: guard.Collection) -> None:
    data = _registry(copy_root)
    promise = next(p for p in data["promises"] if p["id"] == "platform-cursor")
    promise["operating_systems"] = ["linux", "macos"]
    _save(copy_root, data)
    failures = guard.validate(guard.load_registry(copy_root), copy_root, real_collection)
    assert failures == ["promise platform-cursor check cursor-workspace-skills is not collected by CI on macos"]


def test_a_missing_test_function_is_named(copy_root: Path, real_collection: guard.Collection) -> None:
    data = _registry(copy_root)
    data["checks"]["upgrade-cli-dry-run"]["target"] = "tests/installer/test_upgrade_cli.py::test_does_not_exist"
    _save(copy_root, data)
    failures = guard.validate(guard.load_registry(copy_root), copy_root, real_collection)
    assert "promise upgrade-in-place check upgrade-cli-dry-run: tests/installer/test_upgrade_cli.py defines no test named test_does_not_exist" in failures


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d.pop("checks"), "'checks' must be a dict"),
        (lambda d: d["promises"][0].update(id="Not Kebab"), "is not kebab-case"),
        (lambda d: d["promises"][0].update(canary=True, needs_account=True), "exactly one of canary or needs_account"),
        (lambda d: d["promises"][0].update(operating_systems=["solaris"]), "unknown operating systems"),
        (lambda d: d["promises"][0].update(documents=[]), "must name its source"),
        (lambda d: d["checks"]["bootstrap-smoke"].update(kind="shell"), "kind must be one of"),
    ],
)
def test_a_malformed_registry_fails_before_any_other_check(copy_root: Path, capsys: pytest.CaptureFixture[str], mutate, message: str) -> None:
    data = _registry(copy_root)
    mutate(data)
    _save(copy_root, data)
    assert guard.main(["--root", str(copy_root)]) == 1
    out = capsys.readouterr().out
    assert "malformed registry" in out and message in out


def test_unparseable_json_fails_closed(copy_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (copy_root / guard.REGISTRY).write_text("{not json", encoding="utf-8")
    assert guard.main(["--root", str(copy_root)]) == 1
    assert "malformed registry" in capsys.readouterr().out


def _workflow_root(tmp_path: Path, body: str, monkeypatch: pytest.MonkeyPatch) -> Path:
    from scripts.ci.profiles import PROFILES

    (tmp_path / ".github/workflows").mkdir(parents=True)
    (tmp_path / ".github/workflows/ci.yml").write_text(body, encoding="utf-8")
    monkeypatch.setattr(guard, "_load_profiles", lambda root: PROFILES)
    return tmp_path


def test_an_unresolvable_runner_fails_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _workflow_root(tmp_path, "jobs:\n  a:\n    runs-on: self-hosted\n    steps:\n      - run: python scripts/ci/run.py --profile fast\n", monkeypatch)
    with pytest.raises(guard.RegistryError, match="unresolvable runner"):
        guard.collect_ci(root)


def test_an_unknown_group_fails_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _workflow_root(tmp_path, "jobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: python scripts/ci/run.py --profile full --only no-such-group\n", monkeypatch)
    with pytest.raises(guard.RegistryError, match="unknown group"):
        guard.collect_ci(root)


def test_matrix_legs_bind_their_runner_to_their_groups(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    body = (
        "jobs:\n  a:\n    strategy:\n      matrix:\n        include:\n"
        "          - {os: macos-latest, only: registry-smoke}\n"
        "          - {os: windows-latest, only: bootstrap-smoke}\n"
        "    runs-on: ${{ matrix.os }}\n    steps:\n"
        "      - run: python scripts/ci/run.py --profile platform --only ${{ matrix.only }}\n"
    )
    found = guard.collect_ci(_workflow_root(tmp_path, body, monkeypatch))
    assert found.commands["macos"] == {"registry-smoke"}
    assert found.commands["windows"] == {"bootstrap-smoke"}
    assert found.commands["linux"] == set()


def test_an_unreadable_profile_list_fails_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".github/workflows").mkdir(parents=True)

    def broken(root: Path) -> dict:
        raise guard.RegistryError("CI profile list cannot be read: boom")

    monkeypatch.setattr(guard, "_load_profiles", broken)
    with pytest.raises(guard.RegistryError, match="profile list cannot be read"):
        guard.collect_ci(tmp_path)


def test_results_record_each_promise_outcome(tmp_path: Path) -> None:
    reports = tmp_path / "inputs"
    for artifact, status in (("ci-registry-smoke-reports-ubuntu-latest", "pass"), ("ci-bootstrap-windows-reports", "fail")):
        (reports / artifact).mkdir(parents=True)
        name = "registry-smoke" if "registry" in artifact else "bootstrap-smoke"
        summary = {"groups": [{"name": name, "commands": [{"name": name, "status": status}]}]}
        (reports / artifact / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    out = tmp_path / "promise-results.json"
    assert guard.main(["--root", str(REPO_ROOT), "--results", str(reports), "--results-out", str(out)]) == 0
    outcomes = {entry["id"]: entry["outcome"] for entry in json.loads(out.read_text(encoding="utf-8"))["promises"]}
    assert outcomes["install-detects-and-verifies"] == "pass"
    assert outcomes["install-one-line"] == "fail"
    assert outcomes["handoff-in-chat"] == "not-run"


def test_a_pending_group_is_reported_not_silently_dropped(copy_root: Path) -> None:
    data = guard.load_registry(copy_root)
    source = "docs/policy/future-coverage.md"
    data["pending_groups"] = [{"id": "future-coverage", "source": source}]
    assert guard.pending_notes(data, copy_root) == [f"pending group future-coverage: {source} not present yet"]
    (copy_root / source).write_text("# Future coverage\n", encoding="utf-8")
    assert guard.pending_notes(data, copy_root) == [f"pending group future-coverage: {source} now exists; fill this group"]


def test_vendor_matrix_rows_are_bound_to_their_own_operating_system() -> None:
    data = guard.load_registry(REPO_ROOT)
    source = "docs/policy/vendor-capability-matrix.md"
    rows = [row for row in data["promises"] if row.get("source") == source]
    assert len(rows) == 36
    assert all(row["canary"] and row["documents"] == [source] for row in rows)
    assert all(row["check"] == "settings-extension-tests" for row in rows)
    for host in ("linux", "macos", "windows"):
        matching = {row["id"] for row in rows if row["operating_systems"] == [host]}
        assert matching == {f"vendor-{vendor}-{host}-{feature}"
                            for vendor in ("claude", "codex", "cursor")
                            for feature in ("effort", "fast-mode", "refresh", "restart")}
