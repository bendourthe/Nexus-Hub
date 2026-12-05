#!/usr/bin/env python3
"""Two-way guard between user-facing promises and the CI checks that back them.

`docs/policy/promise-registry.json` lists every promise Nexus-Hub makes to its
users: a statement, the operating systems it names, and the id of the check
that proves it. The README, the Chinese README and the HTML guide mark each
claim with an invisible `<!-- promise:<id> -->` comment. This guard fails when:

- the registry is malformed (checked first, before anything else);
- a document carries a marker no registry entry defines, or a marker for an
  entry that does not list that document;
- an entry lists a document that carries no marker for it;
- two entries share an id;
- an entry's check id is undefined, its pytest target does not exist, or no CI
  job collects the check on an operating system the promise names (a promise
  that names no system must be collected on at least one).

Per-OS collection is resolved through the real indirection: every workflow in
`.github/workflows/` is parsed, each job's runners are expanded across its
matrix, each `scripts/ci/run.py --profile P --only G` call is resolved to the
groups in `scripts/ci/profiles.py`, and each command is kept only when it runs
on that runner's host class. A workflow or profile that cannot be read fails
closed: a guard that passes because it read nothing proves nothing.

`--results DIR --results-out FILE` is the second mode, used by CI's `report`
job. It reads the `summary.json` files the profiles wrote, records each
promise's last outcome, and writes a JSON artifact. Nothing is committed.
"""

from __future__ import annotations

import argparse
import fnmatch
import itertools
import json
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import runpy as _process_runpy
from pathlib import Path as _ProcessPath

_PROCESS_POLICY = _process_runpy.run_path(str(_ProcessPath(__file__).resolve().parents[0] / "nexus_process.py"))
_PROCESS_POLICY["install_no_window_default"]()

REPO_ROOT = Path(__file__).resolve().parents[1]
REGISTRY = Path("docs/policy/promise-registry.json")
OPERATING_SYSTEMS = ("linux", "macos", "windows")
PROMISE_KINDS = ("placement", "behavior")
CHECK_KINDS = ("pytest", "command")
MARKER_RE = re.compile(r"<!--\s*promise:([A-Za-z0-9_.-]+)\s*-->")
ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
RUN_PY_RE = re.compile(r"scripts/ci/run\.py\b(?P<args>[^\n]*)")
MATRIX_REF_RE = re.compile(r"\$\{\{\s*matrix\.([A-Za-z0-9_-]+)\s*\}\}")
#: pytest options whose VALUE is the next token, so the value is not a target.
PYTEST_VALUE_OPTIONS = ("-o", "-k", "-p", "-m", "-c", "--rootdir")

Selection = tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]


class RegistryError(Exception):
    """The registry or the CI definition could not be read: fail closed."""


@dataclass
class Collection:
    """What CI runs, per host class: command names and pytest selections."""

    commands: dict[str, set[str]] = field(default_factory=lambda: {os_: set() for os_ in OPERATING_SYSTEMS})
    pytest: dict[str, list[Selection]] = field(default_factory=lambda: {os_: [] for os_ in OPERATING_SYSTEMS})


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RegistryError(message)


def _check_promise_shape(index: int, promise: Any) -> None:
    where = f"promise #{index + 1}"
    _require(isinstance(promise, dict), f"malformed registry: {where} is not an object")
    pid = promise.get("id")
    _require(isinstance(pid, str) and bool(ID_RE.match(pid)), f"malformed registry: {where} id {pid!r} is not kebab-case")
    where = f"promise {pid}"
    _require(isinstance(promise.get("statement"), str) and promise["statement"].strip(), f"malformed registry: {where} has no statement")
    _require(promise.get("kind") in PROMISE_KINDS, f"malformed registry: {where} kind must be one of {PROMISE_KINDS}")
    _require(isinstance(promise.get("check"), str), f"malformed registry: {where} has no check id")
    for key in ("platforms", "operating_systems", "documents"):
        _require(isinstance(promise.get(key), list) and all(isinstance(v, str) for v in promise[key]),
                 f"malformed registry: {where} {key} must be a list of strings")
    unknown_os = sorted(set(promise["operating_systems"]) - set(OPERATING_SYSTEMS))
    _require(not unknown_os, f"malformed registry: {where} names unknown operating systems {unknown_os}")
    for flag in ("canary", "needs_account"):
        _require(isinstance(promise.get(flag), bool), f"malformed registry: {where} {flag} must be true or false")
    _require(promise["canary"] != promise["needs_account"],
             f"malformed registry: {where} must be exactly one of canary or needs_account")
    if promise["needs_account"]:
        _require(isinstance(promise.get("known_gap"), str) and promise["known_gap"].strip(),
                 f"malformed registry: {where} needs an account, so it must name its known_gap")
    if not promise["documents"]:
        _require(isinstance(promise.get("source"), str) and promise["source"].strip(),
                 f"malformed registry: {where} is marked in no document, so it must name its source")


def load_registry(root: Path) -> dict[str, Any]:
    """Parse and shape-check the registry; any defect is a RegistryError."""
    path = root / REGISTRY
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RegistryError(f"malformed registry {REGISTRY.as_posix()}: {exc}") from exc
    _require(isinstance(data, dict), "malformed registry: top level is not an object")
    for key, kind in (("documents", list), ("checks", dict), ("promises", list)):
        _require(isinstance(data.get(key), kind), f"malformed registry: '{key}' must be a {kind.__name__}")
    _require(all(isinstance(d, str) for d in data["documents"]), "malformed registry: documents must be strings")
    for check_id, check in data["checks"].items():
        _require(isinstance(check, dict), f"malformed registry: check {check_id} is not an object")
        _require(check.get("kind") in CHECK_KINDS, f"malformed registry: check {check_id} kind must be one of {CHECK_KINDS}")
        _require(isinstance(check.get("target"), str) and bool(check["target"]), f"malformed registry: check {check_id} needs a target")
    for index, promise in enumerate(data["promises"]):
        _check_promise_shape(index, promise)
    pending = data.get("pending_groups", [])
    _require(isinstance(pending, list), "malformed registry: pending_groups must be a list")
    for group in pending:
        _require(isinstance(group, dict) and isinstance(group.get("id"), str) and isinstance(group.get("source"), str),
                 "malformed registry: each pending group needs an id and a source")
    return data


# ---------------------------------------------------------------------------
# CI collection
# ---------------------------------------------------------------------------


def _host_class(label: str) -> str | None:
    value = label.strip().lower()
    for prefix, host in (("ubuntu", "linux"), ("macos", "macos"), ("windows", "windows")):
        if value.startswith(prefix):
            return host
    return None


def _matrix_legs(job: dict[str, Any]) -> list[dict[str, Any]]:
    matrix = (job.get("strategy") or {}).get("matrix")
    if not isinstance(matrix, dict):
        return [{}]
    axes = {k: v for k, v in matrix.items() if k not in ("include", "exclude") and isinstance(v, list)}
    legs = [dict(zip(axes, combo)) for combo in itertools.product(*axes.values())] if axes else []
    include = matrix.get("include")
    if isinstance(include, list):
        legs.extend(dict(entry) for entry in include if isinstance(entry, dict))
    return legs or [{}]


def _substitute(text: str, leg: dict[str, Any]) -> str:
    return MATRIX_REF_RE.sub(lambda m: str(leg[m.group(1)]) if m.group(1) in leg else m.group(0), text)


def _run_py_calls(step_text: str) -> list[tuple[str, list[str] | None]]:
    """(profile, groups or None for the whole profile) for each run.py call."""
    joined = re.sub(r"\\\s*\n\s*", " ", step_text)
    calls = []
    for match in RUN_PY_RE.finditer(joined):
        args = match.group("args")
        profile = re.search(r"--profile[ =](\S+)", args)
        if profile is None:
            raise RegistryError(f"run.py call without --profile cannot be resolved: {match.group(0).strip()}")
        only = re.search(r"--only[ =](\S+)", args)
        calls.append((profile.group(1), only.group(1).split(",") if only else None))
    return calls


def _pytest_selection(argv: list[str], cwd: str) -> Selection:
    targets: list[str] = []
    ignores: list[str] = []
    globs: list[str] = []
    base = "" if cwd in ("", ".") else cwd.strip("./") + "/"
    tokens = iter(argv[argv.index("pytest") + 1:])
    for token in tokens:
        if token in PYTEST_VALUE_OPTIONS:
            next(tokens, None)
        elif token.startswith("--ignore-glob="):
            globs.append(token.split("=", 1)[1])
        elif token.startswith("--ignore="):
            ignores.append(base + token.split("=", 1)[1].rstrip("/"))
        elif not token.startswith("-"):
            targets.append(base + token.split("::", 1)[0].rstrip("/"))
    return tuple(targets), tuple(ignores), tuple(globs)


def _load_profiles(root: Path) -> dict[str, Any]:
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    try:
        from scripts.ci.profiles import PROFILES  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001 - any import failure means the profile list is unreadable
        raise RegistryError(f"CI profile list cannot be read: {exc}") from exc
    return PROFILES


def collect_ci(root: Path) -> Collection:
    """Resolve every workflow's run.py calls to per-host commands. Fails closed."""
    try:
        import yaml  # noqa: PLC0415 - not needed by --results mode
    except ImportError as exc:
        raise RegistryError("PyYAML is required to read the workflows; refusing to pass without them (pip install PyYAML)") from exc
    profiles = _load_profiles(root)
    workflows = sorted((root / ".github" / "workflows").glob("*.yml"))
    _require(bool(workflows), "no workflows found under .github/workflows; refusing to pass")
    found = Collection()
    for path in workflows:
        try:
            workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, yaml.YAMLError) as exc:
            raise RegistryError(f"workflow {path.name} cannot be parsed: {exc}") from exc
        for job_id, job in ((workflow or {}).get("jobs") or {}).items():
            if not isinstance(job, dict):
                continue
            for leg in _matrix_legs(job):
                steps = [s for s in job.get("steps") or [] if isinstance(s, dict)]
                calls = _run_py_calls("\n".join(_substitute(str(s.get("run", "")), leg) for s in steps))
                if not calls:
                    continue
                host = _host_class(_substitute(str(job.get("runs-on", "")), leg))
                if host is None:
                    raise RegistryError(f"{path.name} job {job_id} runs run.py on an unresolvable runner {job.get('runs-on')!r}")
                for profile, names in calls:
                    _add_calls(found, profiles, profile, names, host, f"{path.name}:{job_id}")
    return found


def _add_calls(found: Collection, profiles: dict[str, Any], profile: str, names: list[str] | None, host: str, where: str) -> None:
    _require(profile in profiles, f"{where} names unknown profile {profile!r}")
    groups = profiles[profile]
    if names is None:
        selected = [g for g in groups if not g.explicit_only]
    else:
        for name in names:
            _require("${{" not in name, f"{where} selects groups through an unresolved expression {name!r}")
            _require(any(g.name == name or g.family == name for g in groups), f"{where} selects unknown group {name!r} from profile {profile}")
        selected = [g for g in groups if g.name in names or g.family in names]
    for group in selected:
        for command in group.commands:
            if not command.runs_on(host):
                continue
            found.commands[host].add(command.name)
            argv = [str(token) for token in command.argv]
            if "pytest" in argv:
                found.pytest[host].append(_pytest_selection(argv, command.cwd))


def _covered(rel: str, absolute: str, selection: Selection) -> bool:
    targets, ignores, globs = selection
    if not any(rel == t or rel.startswith(t + "/") for t in targets):
        return False
    if any(rel == i or rel.startswith(i + "/") for i in ignores):
        return False
    return not any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(absolute, g) for g in globs)


def hosts_collecting(check: dict[str, str], found: Collection, root: Path) -> set[str]:
    """Host classes on which CI runs this check."""
    if check["kind"] == "command":
        return {host for host in OPERATING_SYSTEMS if check["target"] in found.commands[host]}
    rel = check["target"].split("::", 1)[0]
    absolute = (root / rel).as_posix()
    return {host for host in OPERATING_SYSTEMS if any(_covered(rel, absolute, s) for s in found.pytest[host])}


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _pytest_target_problem(target: str, root: Path) -> str | None:
    rel, _, node = target.partition("::")
    path = root / rel
    if not path.is_file():
        return f"pytest file {rel} does not exist"
    if node:
        name = node.split("::")[-1].split("[", 1)[0]
        if not re.search(rf"^\s*(async\s+)?def {re.escape(name)}\s*\(", path.read_text(encoding="utf-8"), re.MULTILINE):
            return f"{rel} defines no test named {name}"
    return None


def markers_in(text: str) -> list[str]:
    return MARKER_RE.findall(text)


def _document_findings(data: dict[str, Any], root: Path, by_id: dict[str, dict[str, Any]]) -> list[str]:
    failures: list[str] = []
    promises = data["promises"]
    for document in data["documents"]:
        path = root / document
        if not path.is_file():
            failures.append(f"registry document {document} does not exist")
            continue
        marked = set(markers_in(path.read_text(encoding="utf-8")))
        for pid in sorted(marked - set(by_id)):
            failures.append(f"unknown marker promise:{pid} in {document} (no registry entry)")
        for pid in sorted(marked & set(by_id)):
            if document not in by_id[pid]["documents"]:
                failures.append(f"marker promise:{pid} in {document}, but the entry does not list {document}")
        for promise in promises:
            if document in promise["documents"] and promise["id"] not in marked:
                failures.append(f"unmarked promise {promise['id']}: no promise:{promise['id']} marker in {document}")
    for promise in promises:
        for document in promise["documents"]:
            if document not in data["documents"]:
                failures.append(f"promise {promise['id']} lists {document}, which is not a registry document")
    for mirror, original in (data.get("mirrored_documents") or {}).items():
        for promise in promises:
            if (original in promise["documents"]) != (mirror in promise["documents"]):
                failures.append(f"promise {promise['id']} must be marked in both {original} and {mirror}")
    return failures


def _check_findings(data: dict[str, Any], root: Path, found: Collection | None) -> list[str]:
    failures: list[str] = []
    for promise in data["promises"]:
        check = data["checks"].get(promise["check"])
        if check is None:
            failures.append(f"promise {promise['id']} names undefined check {promise['check']}")
            continue
        if check["kind"] == "pytest":
            problem = _pytest_target_problem(check["target"], root)
            if problem:
                failures.append(f"promise {promise['id']} check {promise['check']}: {problem}")
                continue
        if found is None:
            continue
        hosts = hosts_collecting(check, found, root)
        for os_name in promise["operating_systems"]:
            if os_name not in hosts:
                failures.append(f"promise {promise['id']} check {promise['check']} is not collected by CI on {os_name}")
        if not promise["operating_systems"] and not hosts:
            failures.append(f"promise {promise['id']} check {promise['check']} is not collected by CI on any operating system")
    return failures


def validate(data: dict[str, Any], root: Path, found: Collection | None) -> list[str]:
    """Every finding, each naming the item (and the OS where relevant)."""
    failures: list[str] = []
    seen: set[str] = set()
    for promise in data["promises"]:
        if promise["id"] in seen:
            failures.append(f"duplicate promise id: {promise['id']}")
        seen.add(promise["id"])
    by_id = {p["id"]: p for p in data["promises"]}
    return failures + _document_findings(data, root, by_id) + _check_findings(data, root, found)


def pending_notes(data: dict[str, Any], root: Path) -> list[str]:
    notes = []
    for group in data.get("pending_groups", []):
        state = "now exists; fill this group" if (root / group["source"]).exists() else "not present yet"
        notes.append(f"pending group {group['id']}: {group['source']} {state}")
    return notes


# ---------------------------------------------------------------------------
# Results artifact
# ---------------------------------------------------------------------------


def _summaries(results_dir: Path) -> Iterable[tuple[str, dict[str, Any]]]:
    for path in sorted(results_dir.rglob("summary.json")):
        try:
            yield path.relative_to(results_dir).parent.as_posix(), json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue


def _commands_running(check: dict[str, str], root: Path, profiles: dict[str, Any]) -> set[str]:
    """Profile command names that execute a check, on any host (no YAML needed)."""
    if check["kind"] == "command":
        return {check["target"]}
    rel = check["target"].split("::", 1)[0]
    absolute = (root / rel).as_posix()
    names = set()
    for groups in profiles.values():
        for group in groups:
            for command in group.commands:
                argv = [str(token) for token in command.argv]
                if "pytest" in argv and _covered(rel, absolute, _pytest_selection(argv, command.cwd)):
                    names.add(command.name)
    return names


def _outcome(statuses: set[str]) -> str:
    if not statuses:
        return "not-run"
    if statuses & {"fail", "timeout", "missing"}:
        return "fail"
    if "pass" in statuses and statuses <= {"pass", "advisory-fail"}:
        return "pass"
    return "inconclusive"


def build_results(data: dict[str, Any], root: Path, results_dir: Path) -> dict[str, Any]:
    profiles = _load_profiles(root)
    observed: dict[str, list[dict[str, str]]] = {}
    for artifact, summary in _summaries(results_dir):
        for group in summary.get("groups", []):
            for command in group.get("commands", []):
                observed.setdefault(str(command.get("name", "")), []).append(
                    {"artifact": artifact, "status": str(command.get("status", "unknown"))}
                )
    entries = []
    for promise in data["promises"]:
        check = data["checks"].get(promise["check"], {"kind": "command", "target": promise["check"]})
        runs = [run for name in sorted(_commands_running(check, root, profiles)) for run in observed.get(name, [])]
        entries.append({"id": promise["id"], "check": promise["check"],
                        "outcome": _outcome({run["status"] for run in runs}), "runs": runs})
    return {"schema_version": 1, "promises": entries}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _write_results(data: dict[str, Any], root: Path, results_dir: Path, out: Path) -> int:
    try:
        result = build_results(data, root, results_dir)
    except RegistryError as exc:
        print(f"FAIL: {exc}")
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    counts: dict[str, int] = {}
    for entry in result["promises"]:
        counts[entry["outcome"]] = counts.get(entry["outcome"], 0) + 1
    print(f"promise results written to {out}: {dict(sorted(counts.items()))}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="repository root (default: this checkout)")
    parser.add_argument("--results", type=Path, help="directory of downloaded profile reports (summary.json files)")
    parser.add_argument("--results-out", type=Path, help="where to write the per-promise outcome JSON")
    args = parser.parse_args(argv)
    if args.results is not None and args.results_out is None:
        parser.error("--results needs --results-out")
    root = args.root.resolve()
    try:
        data = load_registry(root)
    except RegistryError as exc:
        print(f"FAIL: {exc}")
        return 1
    if args.results is not None:
        return _write_results(data, root, args.results, args.results_out)
    try:
        found = collect_ci(root)
    except RegistryError as exc:
        print(f"FAIL: {exc}")
        return 1
    failures = validate(data, root, found)
    for note in pending_notes(data, root):
        print(f"NOTE: {note}")
    if failures:
        print(f"FAIL: {len(failures)} promise registry finding(s):")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print(f"PASS: {len(data['promises'])} promises; every marker is registered and every check is collected by CI on its named systems")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
