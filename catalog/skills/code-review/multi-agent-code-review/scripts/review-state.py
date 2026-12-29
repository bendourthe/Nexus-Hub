#!/usr/bin/env python3
"""Persist a review run record and decide whether a later run may reuse it.

`multi-agent-code-review` is prose an agent executes, so the reuse decision lives
here where it can be tested. Two subcommands:

    review-state.py write --repo . --base <ref> [--head HEAD] --record run.json
    review-state.py check --repo . --base <ref> [--head HEAD] --config gate.json

`check` prints a JSON verdict, `reuse` or `full-review`, with every triggered
condition named. It is fail-closed: a missing, unreadable, or foreign record, an
unrelated history, an unresolvable dependency, or any internal error gives
`full-review`. The verdict is authoritative; the agent does not override it.

The record lives outside the reviewed work tree
(`~/.nexus-hub/cache/review-state/` by default), is redacted before it is
written, and is bounded: one file per (repository, worktree, branch, base), at
most 20 per repository, none older than 30 days.

Judgment primitives (vocabulary owned by the `tool-design` skill): `mode`,
`gate_severity`, a finding's `severity` and `validation` are choices; a
derivation link's `verified` is a boolean defaulting to false.

No `.ps1` sibling: this is a bundled skill script an agent runs explicitly, not a
hook, so the hook sibling-parity rule does not apply.

Standard library only; no network access.
"""

from __future__ import annotations

import argparse
import ast
import datetime
import hashlib
import json
import os
import posixpath
import re
import subprocess
import sys
import time
import tomllib
from pathlib import Path

SCHEMA = "nexus-review-state/1"
MODES = ("interactive", "autofix", "report-only", "headless")
SEVERITIES = ("P0", "P1", "P2", "P3")
VALIDATIONS = ("confirmed", "unrefuted", "refuted")
CHECK_STATES = ("not-run", "cut")
CONFIG_KEYS = ("persona_roster", "gate_severity", "mode", "deterministic_tools")
# A record missing one of these would read as "nothing to report", so it is refused.
REQUIRED_RECORD_KEYS = ("findings", "not_run_checks")
MAX_RECORDS_PER_REPO = 20
MAX_AGE_DAYS = 30
MAX_STRING = 500
SKILL_FILES = (
    "SKILL.md",
    "references/findings-schema.md",
    "references/persona-selection.md",
    "references/validator-template.md",
    "scripts/review-state.py",
)
PY_SUFFIXES = (".py",)
JS_SUFFIXES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
# Changes to these carry no call edges of their own; only a mention counts.
# `.txt` is not here: dependency and build files use it.
INERT_SUFFIXES = (".md", ".markdown", ".rst", ".png", ".jpg", ".jpeg", ".gif", ".webp")
NODE_BUILTINS = frozenset(
    "assert async_hooks buffer child_process cluster console constants crypto dgram dns domain events fs "
    "http http2 https inspector module net os path perf_hooks process punycode querystring readline repl "
    "stream string_decoder sys timers tls trace_events tty url util v8 vm wasi worker_threads zlib".split()
)
DYNAMIC_PY_CALLS = ("spec_from_file_location", "run_path", "run_module", "SourceFileLoader")
# File access whose target is built at run time; a changed text file may be that target.
PY_PATH_CALLS = ("open", "Path", "listdir", "scandir", "walk")
PY_LISTING_CALLS = ("glob", "rglob", "iterdir")
TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)/|\.(test|spec)\.[cm]?[jt]sx?$")
RUNNER_CONFIG = re.compile(r"(^|/)((vite|vitest|jest|playwright|karma|cypress)\.config\.[cm]?[jt]s(on)?|\.mocharc[^/]*|package\.json)$")

_SECRET_PATTERNS = (
    re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY[A-Z ]*-----.*?(-----END [A-Z ]*PRIVATE KEY[A-Z ]*-----|\Z)",
        re.S,
    ),
    re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(
        r"\b(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|glpat-[A-Za-z0-9_-]{10,})"
    ),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"https://hooks\.slack\.com/services/\S+"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\b(sk|rk)_(live|test)_[A-Za-z0-9]{8,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}"),
    re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"),
)
# `name: value` or `name = value` where the name says it is a secret. The value is
# taken to its closing quote; a "value" followed by `:` or `=` is itself a name.
_NAMED_SECRET = re.compile(
    r"(?i)(?P<name>[A-Za-z0-9_.-]*(password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|account[_-]?key"
    r"|private[_-]?key|credential)[A-Za-z0-9_.-]*)(?P<sep>[\"']?\s*[:=]\s*)"
    r"(?P<value>\"[^\"\n]*\"|'[^'\n]*'|[^\s\"',;]{4,})(?!\s*[:=])"
)


class StateError(Exception):
    """A request the script refuses (bad input or an unsafe state location)."""


def _git(repo: Path, *args: str, stdin: bytes | None = None) -> bytes:
    done = subprocess.run(
        ["git", "-C", str(repo), "-c", "core.quotepath=off", *args],
        input=stdin,
        capture_output=True,
        check=False,
        timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if done.returncode != 0:
        raise StateError(
            f"git {args[0]} failed: {done.stderr.decode('utf-8', 'replace').strip()}"
        )
    return done.stdout


def _line(repo: Path, *args: str) -> str:
    return _git(repo, *args).decode("utf-8").strip()


def _commit(repo: Path, ref: str) -> str:
    return _line(repo, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")


def _nul_list(data: bytes) -> list[str]:
    return [item for item in data.decode("utf-8", "replace").split("\0") if item]


def _hash(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()


def skill_version() -> str:
    """Hash of the skill files a verdict depends on, independent of line endings."""
    root = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    for name in SKILL_FILES:
        path = root / name
        data = path.read_bytes().replace(b"\r\n", b"\n") if path.is_file() else b""
        digest.update(name.encode("utf-8") + b"\0" + data + b"\0")
    return digest.hexdigest()


class Repository:
    def __init__(self, path: Path) -> None:
        self.root = Path(_line(path, "rev-parse", "--show-toplevel")).resolve()
        common = Path(_line(self.root, "rev-parse", "--git-common-dir"))
        self.common = (common if common.is_absolute() else self.root / common).resolve()
        self.branch = _line(self.root, "rev-parse", "--abbrev-ref", "HEAD")

    def record_path(self, state_dir: Path, base: str) -> Path:
        repo_key = _hash(os.path.normcase(str(self.common)))[:16]
        record_key = _hash(os.path.normcase(str(self.root)), self.branch, base)[:24]
        return state_dir / repo_key / f"{record_key}.json"

    def dirty(self) -> bool:
        return bool(
            _git(
                self.root,
                "status",
                "--porcelain",
                "--untracked-files=all",
                "--ignore-submodules=none",
            )
        )

    def tree(self, commit: str) -> list[str]:
        return _nul_list(_git(self.root, "ls-tree", "-r", "--name-only", "-z", commit))


def _state_dir(value: str | None) -> Path:
    return (
        Path(value) if value else Path.home() / ".nexus-hub" / "cache" / "review-state"
    ).resolve()


def _refuse_tracked_location(repo: Repository, target: Path) -> None:
    """A record inside the work tree must be git-ignored, or it could be committed."""
    if not target.is_relative_to(repo.root):
        return
    try:
        _git(repo.root, "check-ignore", "-q", "--", str(target))
    except StateError as exc:
        raise StateError(
            f"state directory is inside the work tree and not ignored: {target}"
        ) from exc


def redact(value: str) -> str:
    for pattern in _SECRET_PATTERNS:
        value = pattern.sub("[REDACTED]", value)
    value = _NAMED_SECRET.sub(
        lambda m: f"{m.group('name')}{m.group('sep')}[REDACTED]", value
    )
    return value if len(value) <= MAX_STRING else value[:MAX_STRING] + " [truncated]"


def sanitize(value: object) -> object:
    """Redact every string; a located link keeps its reference, not its quoted text."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    if isinstance(value, dict):
        located = bool(value.get("file")) and value.get("line") is not None
        return {
            redact(str(key)): sanitize(item)
            for key, item in value.items()
            if not (located and key in ("quote", "excerpt", "snippet", "evidence"))
        }
    return value


def _repo_path(repo: Repository, value: object, known: set[str]) -> str:
    """Repository-relative form of a recorded path; anything else is refused.

    A path that silently fails to match a later diff would switch off every
    path-keyed condition, so an unrecognized one must stop the write.
    """
    if not isinstance(value, str):
        raise StateError(f"a recorded path must be a string: {value!r}")
    text = re.sub(r"(:\d+){1,2}$", "", value.replace("\\", "/"))
    if text.startswith("/") or re.match(r"[A-Za-z]:/", text):
        try:
            text = Path(text).resolve().relative_to(repo.root).as_posix()
        except ValueError as exc:
            raise StateError(f"path is outside the repository: {value}") from exc
    text = posixpath.normpath(text)
    if text not in known:
        raise StateError(f"path is not a file in the reviewed tree: {value}")
    return text


def _string_list(data: dict, key: str) -> list[str]:
    items = data.get(key, [])
    if not isinstance(items, list) or any(not isinstance(item, str) for item in items):
        raise StateError(f"{key} must be a list of strings")
    return items


def gate_config(data: dict) -> dict:
    """The gate settings a PASS depends on, validated as closed choices."""
    missing = [key for key in CONFIG_KEYS if key not in data]
    if missing:
        raise StateError(f"gate configuration is missing: {', '.join(missing)}")
    if data["mode"] not in MODES:
        raise StateError(f"mode must be one of {MODES}")
    if data["gate_severity"] not in SEVERITIES:
        raise StateError(f"gate_severity must be one of {SEVERITIES}")
    tools = data["deterministic_tools"]
    if not isinstance(tools, dict) or any(
        not isinstance(v, str) for v in tools.values()
    ):
        raise StateError("deterministic_tools must map a tool name to a version string")
    return {
        "mode": data["mode"],
        "gate_severity": data["gate_severity"],
        "persona_roster": sorted(set(_string_list(data, "persona_roster"))),
        "deterministic_tools": dict(sorted(tools.items())),
    }


def _findings(repo: Repository, data: dict, known: set[str]) -> list[dict]:
    findings = data["findings"]
    if not isinstance(findings, list) or any(not isinstance(f, dict) for f in findings):
        raise StateError("findings must be a list of objects")

    def located(item: dict) -> dict:
        return (
            {**item, "file": _repo_path(repo, item["file"], known)}
            if item.get("file")
            else dict(item)
        )

    result = []
    for finding in findings:
        if finding.get("severity") not in SEVERITIES:
            raise StateError(f"finding severity must be one of {SEVERITIES}")
        if finding.get("validation") not in (None, *VALIDATIONS):
            raise StateError(f"finding validation must be one of {VALIDATIONS}")
        entry = located(finding)
        links = entry.get("derivation")
        if links is not None:
            if not isinstance(links, list) or any(
                not isinstance(link, dict) for link in links
            ):
                raise StateError("derivation must be a list of objects")
            entry["derivation"] = [located(link) for link in links]
        result.append(entry)
    return result


def _changed(repo: Repository, old: str, new: str) -> list[str]:
    return _nul_list(
        _git(
            repo.root,
            "diff",
            "--name-only",
            "--no-renames",
            "--ignore-submodules=none",
            "-z",
            old,
            new,
            "--",
        )
    )


def _prune(folder: Path, keep: Path) -> None:
    cutoff = time.time() - MAX_AGE_DAYS * 86400
    records = sorted(
        folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True
    )
    for index, path in enumerate(records):
        if path != keep and (
            index >= MAX_RECORDS_PER_REPO or path.stat().st_mtime < cutoff
        ):
            path.unlink(missing_ok=True)


def write_record(
    repo: Repository, state_dir: Path, base: str, head: str, data: dict
) -> Path:
    base_sha, head_sha = _commit(repo.root, base), _commit(repo.root, head)
    target = repo.record_path(state_dir, base_sha)
    _refuse_tracked_location(repo, target)
    missing = [key for key in REQUIRED_RECORD_KEYS if key not in data]
    if missing:
        raise StateError(f"run record is missing: {', '.join(missing)}")
    if repo.dirty():
        raise StateError(
            "the work tree has uncommitted changes, so the reviewed content is not the head commit"
        )
    checks = data["not_run_checks"]
    if not isinstance(checks, list) or any(
        not isinstance(c, dict) or c.get("state") not in CHECK_STATES for c in checks
    ):
        raise StateError(f"each not_run_checks entry needs a state in {CHECK_STATES}")
    known = set(repo.tree(base_sha)) | set(repo.tree(head_sha))
    prepass = [_repo_path(repo, p, known) for p in _string_list(data, "prepass_files")]
    assessed = {
        _repo_path(repo, p, known) for p in _string_list(data, "assessed_files")
    } | set(prepass)
    assessed.update(_changed(repo, base_sha, head_sha))
    record = {
        "schema": SCHEMA,
        "written_at": datetime.datetime.now(datetime.timezone.utc).isoformat(
            timespec="seconds"
        ),
        "skill_version": skill_version(),
        "repository": str(repo.common),
        "worktree": str(repo.root),
        "branch": repo.branch,
        "base_commit": base_sha,
        "reviewed_commit": head_sha,
        "gate": gate_config(data),
        "assessed_files": sorted(assessed),
        "prepass_files": sorted(set(prepass)),
        "not_run_checks": sanitize(checks),
        "findings": sanitize(_findings(repo, data, known)),
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    os.chmod(temporary, 0o600)
    os.replace(temporary, target)
    _prune(target.parent, target)
    return target


# --- Static dependency graph -------------------------------------------------


def _python_index(files: list[str]) -> dict[str, set[str]]:
    """Every dotted suffix of every module path, so any import root resolves."""
    index: dict[str, set[str]] = {}
    for path in files:
        if not path.endswith(PY_SUFFIXES):
            continue
        parts = path[: -len(".py")].split("/")
        if parts[-1] == "__init__":
            parts = parts[:-1]
        for start in range(len(parts)):
            index.setdefault(".".join(parts[start:]), set()).add(path)
    return index


def _implicit_edges(path: str, files: set[str]) -> set[str]:
    """Package initializers and pytest fixture files run without being imported."""
    edges: set[str] = set()
    parts = path.split("/")[:-1]
    for depth in range(len(parts) + 1):
        for name in ("__init__.py", "conftest.py"):
            candidate = "/".join([*parts[:depth], name])
            if candidate in files:
                edges.add(candidate)
    return edges


def _is_constant_text(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _reads_at_run_time(node: ast.Call, name: str) -> bool:
    """True when the call opens or lists a path this analysis cannot read off."""
    if name in PY_LISTING_CALLS:
        return True
    func = node.func
    joined = name == "join" and isinstance(func, ast.Attribute) and ast.unparse(func.value).endswith("path")
    if name not in PY_PATH_CALLS and name != "joinpath" and not joined:
        return False
    return any(not isinstance(arg, ast.Constant) for arg in node.args)


def _python_edges(
    path: str, source: str, files: set[str], index: dict[str, set[str]], declared: set[str]
) -> tuple[set[str], bool, bool]:
    """(linked files, True when a dependency is unresolved, True when it reads built paths)."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return set(), True, True
    edges: set[str] = _implicit_edges(path, files)
    opaque = False
    reads = False
    importers = {"__import__", "import_module"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "importlib":
            importers.update(a.asname or a.name for a in node.names if a.name == "import_module")

    def absolute(name: str, *, required: bool = False) -> None:
        """Link a dotted name; an import that is neither local nor known is unresolved."""
        nonlocal opaque
        parts = name.split(".")
        found: set[str] = set()
        for end in range(1, len(parts) + 1):
            found.update(index.get(".".join(parts[:end]), ()))
        edges.update(found)
        top = parts[0]
        outside = top in sys.stdlib_module_names or top.lower() in declared
        if required and not outside and not index.get(top) and not index.get(name):
            opaque = True

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                absolute(alias.name, required=True)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                package = path.split("/")[:-1]
                if node.level - 1 > len(package):
                    opaque = True
                    continue
                package = package[: len(package) - (node.level - 1)]
                prefix = "/".join(package + (node.module.split(".") if node.module else []))
                found = {c for c in (f"{prefix}.py", posixpath.join(prefix, "__init__.py")) if c in files}
                for alias in node.names:
                    sub = posixpath.join(prefix, alias.name)
                    found.update(c for c in (f"{sub}.py", f"{sub}/__init__.py") if c in files)
                edges.update(found)
                opaque = opaque or not found
            elif node.module:
                absolute(node.module, required=True)
                for alias in node.names:
                    absolute(f"{node.module}.{alias.name}")
        elif isinstance(node, (ast.List, ast.Tuple)):
            # `[python, "-m", "worker"]` runs a module no import statement names.
            for flag, target in zip(node.elts, node.elts[1:]):
                if _is_constant_text(flag) and flag.value == "-m":
                    if _is_constant_text(target):
                        absolute(target.value, required=True)
                    else:
                        opaque = True
        elif _is_constant_text(node):
            # A dotted name in a string is how settings lists and plugin tables link modules.
            if re.fullmatch(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)+", node.value):
                absolute(node.value)
            for module in re.findall(r"(?:^|\s)-m\s+([A-Za-z_][\w.]*)", node.value):
                absolute(module)
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            literal = node.args[0] if node.args else None
            if name in importers:
                if literal is not None and _is_constant_text(literal) and not literal.value.startswith("."):
                    absolute(literal.value, required=True)
                else:
                    opaque = True
            elif name in DYNAMIC_PY_CALLS or (isinstance(func, ast.Name) and name in ("exec", "eval")):
                opaque = True
            reads = reads or _reads_at_run_time(node, name)
    return edges, opaque, reads


def _declared_python(manifests: dict[str, str]) -> set[str]:
    """Import names of the declared Python dependencies, as far as names tell."""
    names: list[str] = []
    for path, text in manifests.items():
        base = posixpath.basename(path)
        if base == "pyproject.toml":
            try:
                data = tomllib.loads(text)
                project = data.get("project", {})
                names += project.get("dependencies", [])
                for group in [*project.get("optional-dependencies", {}).values(), *data.get("dependency-groups", {}).values()]:
                    names += [item for item in group if isinstance(item, str)]
            except (ValueError, AttributeError, TypeError):
                continue
        elif base.endswith((".txt", ".in", ".cfg")):
            names += [line.strip() for line in text.splitlines()]
    found = set()
    for spec in names:
        match = re.match(r"[A-Za-z][A-Za-z0-9_.-]*", str(spec))
        if match:
            found.add(match.group(0).lower().replace("-", "_").split(".")[0])
    return found


_JS_IMPORT = re.compile(
    r"""(?:\bfrom\s*|\bimport\s*\(\s*|\brequire(?:\.resolve)?\s*\(\s*|\bimport\s*)(["'])([^"'\n]+)\1"""
)
# A relative path in any string: `new Worker('./w')`, `fork('./w')`, `new URL('./x', ...)`.
_JS_PATH = re.compile(r"""(["'`])(\.\.?/[^"'`\n$]+)\1""")
_JS_DYNAMIC = re.compile(
    r"""\b(?:require|require\.resolve|import)\s*\(\s*(?![\s"'])|\bimport\.meta\.glob|\brequire\.context"""
    r"""|\b(?:fork|new\s+Worker)\s*\(\s*(?![\s"']|require|new\s+URL)"""
)
_JS_READS = re.compile(
    r"""\b(?:readFile|readFileSync|readdir|readdirSync|createReadStream|glob|globSync)\s*\(\s*(?![\s"'])|`[^`\n]*\$\{[^`\n]*\.[A-Za-z0-9]+`"""
)


def _external_packages(manifests: dict[str, str]) -> set[str]:
    """Declared dependencies that are not packages living in this repository."""
    declared: set[str] = set()
    local: set[str] = set()
    for text in manifests.values():
        try:
            manifest = json.loads(text)
            local.add(str(manifest.get("name", "")))
            for key in (
                "dependencies",
                "devDependencies",
                "peerDependencies",
                "optionalDependencies",
            ):
                declared.update(manifest.get(key, {}))
        except (ValueError, AttributeError, TypeError):
            continue
    return declared - local


def _resolve_js(path: str, spec: str, files: set[str]) -> list[str]:
    target = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
    stem = re.sub(r"\.[cm]?js$", "", target)
    candidates = [target, *(stem + s for s in (*JS_SUFFIXES, ".json"))]
    candidates += [posixpath.join(target, "index" + s) for s in JS_SUFFIXES]
    return [c for c in candidates if c in files][:1]


def _js_edges(path: str, source: str, files: set[str], external: set[str]) -> tuple[set[str], bool, bool]:
    edges: set[str] = set()
    opaque = bool(_JS_DYNAMIC.search(source))
    for match in _JS_IMPORT.finditer(source):
        spec = match.group(2)
        if not spec.startswith("."):
            # Only a Node builtin or a declared dependency is known to be outside the
            # repository; anything else may be a path alias or a workspace package.
            package = "/".join(spec.split("/")[: 2 if spec.startswith("@") else 1])
            known = spec.startswith("node:") or package in NODE_BUILTINS or package in external
            opaque = opaque or not known
            continue
        found = _resolve_js(path, spec, files)
        edges.update(found)
        opaque = opaque or not found
    for match in _JS_PATH.finditer(source):
        edges.update(_resolve_js(path, match.group(2), files))
    return edges, opaque, bool(_JS_READS.search(source))


def _runner_edges(files: set[str], configs: dict[str, str]) -> tuple[dict[str, set[str]], set[str]]:
    """Setup files a test runner loads before every test below its configuration."""
    edges: dict[str, set[str]] = {}
    unresolved: set[str] = set()
    for config, text in configs.items():
        folder = posixpath.dirname(config)
        loaded: set[str] = set()
        for value in re.findall(r"""["']((?:<rootDir>/|\.{1,2}/)?[\w@.-]+(?:/[\w@.-]+)+)["']""", text):
            spec = value.replace("<rootDir>/", "")
            loaded.update(_resolve_js(config, spec if spec.startswith(".") else "./" + spec, files))
        if not config.endswith("package.json"):
            loaded.add(config)
        tests = {p for p in files if TEST_FILE.search(p) and (not folder or p.startswith(folder + "/"))} - loaded
        for test in tests:
            edges.setdefault(test, set()).update(loaded)
        if re.search(r"setupFiles|setupFilesAfterEach|globalSetup", text) and not loaded - {config}:
            unresolved |= tests
    return edges, unresolved


def _blobs(repo: Repository, commit: str, paths: list[str]) -> dict[str, str]:
    """Contents of `paths` at `commit` in one git process; missing paths are absent."""
    wanted = [p for p in paths if "\n" not in p]
    if not wanted:
        return {}
    request = "".join(f"{commit}:{p}\n" for p in wanted).encode("utf-8")
    data = _git(repo.root, "cat-file", "--batch", stdin=request)
    contents: dict[str, str] = {}
    offset = 0
    for path in wanted:
        end = data.index(b"\n", offset)
        header = data[offset:end].split(b" ")
        offset = end + 1
        if header[-1] == b"missing" or len(header) < 3:
            continue
        size = int(header[-1])
        contents[path] = data[offset : offset + size].decode("utf-8", "replace")
        offset += size + 1
    return contents


class Graph:
    """Static links over the tree at the head commit plus changed files' old text."""

    def __init__(
        self, repo: Repository, reviewed: str, head: str, changed: list[str]
    ) -> None:
        self.files = set(repo.tree(head)) | set(changed)
        code = sorted(p for p in self.files if p.endswith(PY_SUFFIXES + JS_SUFFIXES))
        sources = _blobs(repo, head, code)
        old = _blobs(
            repo,
            reviewed,
            [p for p in changed if p.endswith(PY_SUFFIXES + JS_SUFFIXES)],
        )
        manifest_paths = sorted(
            p
            for p in self.files
            if posixpath.basename(p) in ("package.json", "pyproject.toml", "setup.cfg")
            or re.fullmatch(r"requirements[^/]*\.(txt|in)", posixpath.basename(p))
        )
        manifests = _blobs(repo, head, manifest_paths)
        external = _external_packages({p: t for p, t in manifests.items() if p.endswith("package.json")})
        declared = _declared_python({p: t for p, t in manifests.items() if not p.endswith("package.json")})
        index = _python_index(sorted(self.files))
        by_name: dict[str, set[str]] = {}
        for path in self.files:
            by_name.setdefault(posixpath.basename(path), set()).add(path)
        self.callees: dict[str, set[str]] = {}
        self.callers: dict[str, set[str]] = {}
        self.opaque: set[str] = set()
        self.reads: set[str] = set()
        self.sources = sources

        def link(source_path: str, targets: set[str]) -> None:
            for edge in targets - {source_path}:
                self.callees.setdefault(source_path, set()).add(edge)
                self.callers.setdefault(edge, set()).add(source_path)

        for path in code:
            versions = [v for v in (sources.get(path), old.get(path)) if v is not None]
            if not versions:
                self.opaque.add(path)
            for source in versions:
                if path.endswith(PY_SUFFIXES):
                    edges, unresolved, reads = _python_edges(path, source, self.files, index, declared)
                else:
                    edges, unresolved, reads = _js_edges(path, source, self.files, external)
                # A file named in a string or comment is a link the imports do not show.
                for name in re.findall(r"[\w.-]+\.(?:py|jsx|js|mjs|tsx|ts|sh|ps1|vue|svelte)\b", source):
                    edges.update(by_name.get(name, ()))
                if unresolved:
                    self.opaque.add(path)
                if reads:
                    self.reads.add(path)
                link(path, edges)
        config_paths = sorted(p for p in self.files if RUNNER_CONFIG.search(p))
        runner, unresolved_tests = _runner_edges(self.files, _blobs(repo, head, config_paths))
        for test, targets in runner.items():
            link(test, targets)
        self.opaque |= unresolved_tests

    @staticmethod
    def _walk(start: set[str], edges: dict[str, set[str]]) -> set[str]:
        seen = set(start)
        queue = list(start)
        while queue:
            for nxt in edges.get(queue.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        return seen

    def reach(self, start: set[str]) -> set[str]:
        """Everything that calls `start`, and everything those files and `start` call."""
        callers = self._walk(start, self.callers)
        return self._walk(callers, self.callees)


def _unparsed(path: str) -> bool:
    return not path.endswith(PY_SUFFIXES + JS_SUFFIXES + INERT_SUFFIXES)


def _mentions(text: str, path: str) -> bool:
    stem = posixpath.basename(path).split(".")[0]
    return (
        bool(stem)
        and re.search(rf"(?<![A-Za-z0-9_]){re.escape(stem)}(?![A-Za-z0-9_])", text)
        is not None
    )


def reachability(
    repo: Repository, reviewed: str, head: str, changed: list[str], assessed: list[str]
) -> list[dict]:
    """Conditions (f) and (g): can the later change affect something already assessed?"""
    triggered: list[dict] = []
    touched, seen = set(changed), set(assessed)
    graph = Graph(repo, reviewed, head, changed)
    again = sorted(touched & seen)
    reached = sorted((graph.reach(touched) & seen) - touched)
    if again:
        triggered.append(
            {
                "condition": "reachable",
                "detail": f"assessed file changed again: {again[0]}",
            }
        )
    elif reached:
        triggered.append(
            {
                "condition": "reachable",
                "detail": f"caller or callee of a changed file was assessed: {reached[0]}",
            }
        )

    seen_region = graph.reach(seen)
    region = graph.reach(touched) | seen_region
    readers = _blobs(repo, head, sorted(p for p in seen_region - touched if not p.endswith(INERT_SUFFIXES)))
    built: list[str] = []
    for path in sorted(p for p in touched if p.endswith(INERT_SUFFIXES)):
        name, folder = posixpath.basename(path), posixpath.basename(posixpath.dirname(path))
        # The folder forms catch a path assembled at run time, such as join("prompts", name).
        needles = [name, f"{folder}/", f"'{folder}'", f'"{folder}"'] if folder else [name]
        user = next((p for p, text in readers.items() if any(n in text for n in needles)), None)
        if user:
            triggered.append({"condition": "reachable", "detail": f"{user} names the changed file {path}"})
            break
        # A reader of built paths may open the changed file; that cannot be ruled out.
        built = sorted(graph.reads & (seen_region - touched))
        if built:
            break

    unresolved = sorted({p for p in touched | seen | region if _unparsed(p)} | (region & graph.opaque) | set(built))
    if not unresolved:
        # Any file this script cannot parse may still import or run both sides.
        linkers = _blobs(repo, head, sorted(p for p in graph.files if _unparsed(p)))
        unresolved = sorted(
            path
            for path, text in linkers.items()
            if any(_mentions(text, t) for t in touched) and any(_mentions(text, s) for s in seen)
        )
    if unresolved:
        triggered.append({"condition": "unresolved-dependency", "detail": f"dependencies cannot be resolved for {unresolved[0]}"})
    return triggered


def evaluate(
    repo: Repository, state_dir: Path, base: str, head: str, data: dict
) -> dict:
    verdict: dict = {"verdict": "full-review", "triggered": [], "carried_findings": []}
    triggered: list[dict] = verdict["triggered"]

    def trigger(condition: str, detail: str) -> None:
        triggered.append({"condition": condition, "detail": detail})

    base_sha, head_sha = _commit(repo.root, base), _commit(repo.root, head)
    verdict.update(base_commit=base_sha, head=head_sha)
    path = repo.record_path(state_dir, base_sha)
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        if record.get("schema") != SCHEMA:
            raise ValueError("unknown schema")
        reviewed = record["reviewed_commit"]
        stored_gate, findings = record["gate"], record["findings"]
        assessed, prepass = record["assessed_files"], record["prepass_files"]
        not_run, version = record["not_run_checks"], record["skill_version"]
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        trigger(
            "no-record",
            "no readable record for this repository, worktree, branch, and base",
        )
        return verdict
    verdict["reviewed_commit"] = reviewed

    if version != skill_version():
        trigger("config-changed", "the review skill or its schema changed")
    current = gate_config(data)
    for key in CONFIG_KEYS:
        if current[key] != stored_gate.get(key):
            trigger("config-changed", f"{key} differs from the record")
    if not_run:
        trigger(
            "check-not-run",
            f"{len(not_run)} check(s) were not run or cut in the prior run",
        )
    if repo.dirty():
        trigger("uncommitted-changes", "the work tree has uncommitted changes")
    try:
        _commit(repo.root, reviewed)
        _git(repo.root, "merge-base", "--is-ancestor", reviewed, head_sha)
    except StateError:
        trigger(
            "history-changed", "the reviewed commit is not an ancestor of the new head"
        )
        return verdict

    changed = _changed(repo, reviewed, head_sha)
    verdict["changed_files"] = changed
    cited = set()
    for finding in findings:
        links = finding.get("derivation") or []
        cited.update(item["file"] for item in [finding, *links] if item.get("file"))
    for condition, paths in (("cited-file", cited), ("prepass-file", set(prepass))):
        hit = sorted(paths & set(changed))
        if hit:
            trigger(condition, f"a later commit touches {hit[0]}")
    if changed:
        triggered.extend(reachability(repo, reviewed, head_sha, changed, assessed))

    if not triggered:
        verdict["verdict"] = "reuse"
        verdict["carried_findings"] = [
            {**finding, "carried_from": reviewed} for finding in findings
        ]
    return verdict


def _load(path: str) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise StateError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise StateError(f"{path} must hold one JSON object")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, option in (("write", "--record"), ("check", "--config")):
        sub = commands.add_parser(name)
        sub.add_argument("--repo", default=".")
        sub.add_argument("--base", required=True)
        sub.add_argument("--head", default="HEAD")
        sub.add_argument("--state-dir")
        sub.add_argument(option, dest="input", required=True)
    args = parser.parse_args(argv)
    state_dir = _state_dir(args.state_dir)
    try:
        repo = Repository(Path(args.repo).resolve())
        if args.command == "write":
            path = write_record(
                repo, state_dir, args.base, args.head, _load(args.input)
            )
            print(json.dumps({"written": str(path)}))
            return 0
        result = evaluate(repo, state_dir, args.base, args.head, _load(args.input))
    except (
        Exception
    ) as exc:  # A check must answer "full-review", never crash into reuse.
        if args.command == "write":
            print(f"review-state: {exc}", file=sys.stderr)
            return 2
        result = {
            "verdict": "full-review",
            "carried_findings": [],
            "triggered": [{"condition": "error", "detail": redact(str(exc))}],
        }
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
