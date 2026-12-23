#!/usr/bin/env python3
"""Migrate an approved unfixable gap to the next minor, and archive a closed minor.

Installed at ~/.nexus-hub/scripts/minor_close.py beside check_plan_completion.py
and completion_minor.py, which hold the read-only rules; this module performs the
two writes a minor close makes:

    minor_close.py migrate --minor vX.Y --id vA.B#WN-3 --reason R --evidence TEXT
                           [--date YYYY-MM-DD] [--session ID] [--dry-run] [--repo PATH]
    minor_close.py archive --minor vX.Y [--dry-run | --apply] [--confirmed]
                           [--closing-branch chore/close-vX.Y] [--integration-branch develop]
                           [--session ID] [--link-checker PATH] [--repo PATH]
    minor_close.py status --minor vX.Y [--repo PATH]   the gaps.minor and archive.minor lines
    minor_close.py carry --plan PLAN [--id ID]... [--date YYYY-MM-DD] [--session ID] [--dry-run]
    minor_close.py archive --minor vX.Y --plan PLAN --apply [...]   archive on a one-plan run's approval
    minor_close.py archive-member --minor vX.Y --member vX.Y.Z --session ID [--dry-run | --apply]
                                  [--link-checker PATH] [--repo PATH]   archive one released member early

`migrate` copies one open item whose id is in the minor record's frozen
`gap-migration` list into the next minor's known-gaps.md with a
`**Migrated from**: <minor>#<id> on <date> (reason: <reason>)` line, and suffixes the
source heading with ` - MIGRATED to vX.Y.0`. `archive` verifies the closure
conditions, moves the minor's active tree to docs/archives/vM/vM.m/, repairs every
reference to it, proves zero newly broken links with the docs-layout-refactor link
checker, and commits once. Verified failures restore the tree; uncertain writer
or file ownership retains the current state without recovery writes. The rules are
owned by the completion contract ("Minor gaps and archive") and the procedures by
the known-gaps-tracker (Migrate mode) and docs-layout-refactor ("Archive a closed
minor") skills; read those before changing this file.

Exit codes: 0 done, 2 usage, 3 refused (the first line is `REFUSED: <reason> (<detail>)`
or the record's forced verdict). Output carries only fixed reason ids, gap ids,
version tokens, and repository-relative paths, never text read from a ledger.
"""

from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import errno
import json
import os
import posixpath
import re
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
import check_plan_completion as ck
import completion_minor as cm

EXIT_OK, EXIT_USAGE, EXIT_REFUSED = 0, 2, 3
BUDGET_SECONDS = 180.0
ROLLBACK_SECONDS = 120.0  # a rollback gets its own budget, never the spent one of the move
LINK_CHECK_TIMEOUT = 600.0
MAX_TEXT_BYTES = 5_000_000
REFERENCE_MAX_BYTES = 2 * 1024 * 1024
RELEASE_HISTORY_JSON_MAX_BYTES = 4 * 1024 * 1024
REFERENCE_DISPLAY_LIMIT = 100
MOVE_BATCH_FILES = 32
MOVE_ARG_UNITS = 30_000  # UTF-16 units, below CreateProcessW's complete command-line limit.

CATEGORY_NAMES = {
    "NI": "Not Implemented",
    "DF": "Deferred",
    "BG": "Bugs / Regressions",
    "WN": "Warnings",
    "MT": "Missing Tests / Coverage Gaps",
    "QG": "Quality-Gate Gaps",
}
SUMMARY_ROWS = (
    ("Not implemented", "NI"),
    ("Deferred", "DF"),
    ("Bugs / regressions", "BG"),
    ("Warnings", "WN"),
    ("Missing tests / coverage gaps", "MT"),
    ("Quality-gate gaps", "QG"),
)
MARKDOWN_SUFFIXES = {".md", ".markdown", ".mdc"}
# Scripts and tests whose path strings are data the move must follow (see mention_eligible).
CODE_SUFFIXES = {".py", ".sh", ".ps1", ".psm1", ".js", ".mjs", ".cjs", ".ts", ".json", ".yml", ".yaml",
                 ".toml", ".csv", ".txt"}
PROGRAM_SUFFIXES = CODE_SUFFIXES - {".json", ".yml", ".yaml", ".toml", ".csv", ".txt"}
INDEX_NAMES = {"README.md", "INDEX.md", "index.md"}


import runpy as _process_runpy
from pathlib import Path as _ProcessPath

_PROCESS_POLICY = _process_runpy.run_path(str(_ProcessPath(__file__).resolve().parents[0] / "nexus_process.py"))
_PROCESS_POLICY["install_no_window_default"]()


class Refused(Exception):
    """A refusal the caller reports as `REFUSED: <reason> (<detail>)` with exit 3."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail

    def line(self) -> str:
        return f"REFUSED: {self.reason}" + (f" ({self.detail})" if self.detail else "")


class KeepCommit(Refused):
    """A refusal after a commit that may be correct: the commit and the record are kept as they are."""


class RetainState(Refused):
    """Writer or file ownership is uncertain: no rollback mutation is safe."""


class Forced(Exception):
    """The minor record forces a verdict (tampered, paused, blocked)."""


# --------------------------------------------------------------------------- shared


def _context(args: argparse.Namespace) -> ck.RepoContext:
    return ck.RepoContext(Path(args.repo).resolve(), ck.Budget(BUDGET_SECONDS))


def _git(rctx: ck.RepoContext, *args: str) -> tuple[int, str]:
    command = [rctx.git, "-C", str(rctx.root), *args]
    if args[0] not in {"mv", "add", "commit", "reset", "checkout", "rm"}:
        return rctx.run(command)
    if rctx.budget.remaining() <= 0:
        return -1, ""
    with tempfile.TemporaryFile() as output:
        timed_out = False
        try:
            with ck._v415_gate_process(command, rctx.root, ck._env(), output) as poll:
                code = poll()
                while code is None and rctx.budget.remaining() > 0:
                    time.sleep(min(0.025, rctx.budget.remaining()))
                    code = poll()
                if code is None:
                    timed_out = True
        except BaseException as exc:
            raise RetainState("rollback-failed", "archive writer termination is unverified; retain state") from exc
        # Windows activation brokers can launch a hook outside the owned job. A forced
        # timeout cannot certify quiescence, even after the direct process tree drains.
        if timed_out:
            raise RetainState("rollback-failed", "archive writer timed out; retain state without recovery")
        output.seek(0)
        return code, output.read().decode("utf-8", errors="replace")


def _record(rctx: ck.RepoContext, token: str, session: str | None) -> tuple[dict | None, Path]:
    """The verified minor record (or None) and its path; a forced verdict raises Forced."""
    state = cm.load_minor(ck, rctx, token, session, minor_protocol=1, execution_protocol=1)
    if state.forced is not None:
        raise Forced(state.forced[0])
    return state.record, cm.record_file(ck, rctx, token)


def _today() -> str:
    return dt.datetime.now(dt.timezone.utc).date().isoformat()


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".minor-close.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    os.replace(tmp, path)


def _newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


# --------------------------------------------------------------------------- link repair


_INLINE_LINK_RE = re.compile(
    r"(?P<pre>!?\[[^\]\n]*\]\()(?P<dest><[^>\n]*>|[^)\s]+)(?P<post>(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?\s*\))"
)
_REF_DEF_RE = re.compile(r"^(?P<pre>[ ]{0,3}\[[^\]\n]+\]:[ \t]*)(?P<dest><[^>\n]*>|\S+)")
_CODE_SPAN_RE = re.compile(r"(`+).*?\1")


def repoint(dest: str, old_dir: str, new_dir: str, mapper: Callable[[str], str]) -> str | None:
    """The destination re-expressed from `new_dir` after `mapper`, or None when unchanged.

    Resolves against the referring file's OLD directory (never by counting `../`),
    maps the target through the move, and re-expresses it from the NEW directory.
    External, anchor-only, and out-of-repository destinations are left alone.
    """
    angle = dest.startswith("<") and dest.endswith(">")
    value = dest[1:-1] if angle else dest
    parsed = urlsplit(value)
    if parsed.scheme or parsed.netloc or not parsed.path or value.startswith(("#", "//", "\\\\")):
        return None
    path = unquote(parsed.path)
    suffix = value[len(parsed.path):]
    rooted = path.startswith("/")
    resolved = posixpath.normpath(posixpath.join("" if rooted else old_dir, path.lstrip("/")))
    if resolved == ".." or resolved.startswith("../"):
        return None
    mapped = mapper(resolved)
    if mapped == resolved and old_dir == new_dir:
        return None
    if rooted:
        new_path = "/" + mapped
    else:
        new_path = posixpath.relpath(mapped, new_dir or ".")
    if path.endswith("/") and not new_path.endswith("/"):
        new_path += "/"
    if new_path == path:
        return None
    if "%" in parsed.path or (" " in new_path and not angle):
        new_path = quote(new_path, safe="/-._~")
    rebuilt = new_path + suffix
    return f"<{rebuilt}>" if angle else rebuilt


def _outside_code(
    text: str, fix: Callable[[str], str], markdown: bool, *, link_labels: bool = False,
) -> str:
    """Apply `fix` to every stretch of `text` outside fenced code and inline code spans.

    Fences follow the one CommonMark implementation in `completion_minor.fence_mask`;
    a fence left open at the end keeps the rest of the file as code, so nothing past
    it is rewritten. Non-Markdown text has no code syntax and is fixed whole.
    Link repair keeps code-formatted labels with their destination; mention repair
    still protects those labels as literal code.
    """
    if not markdown:
        return fix(text)
    lines = text.splitlines(keepends=True)
    mask, _unclosed = cm.fence_mask(lines)
    out: list[str] = []
    for index, line in enumerate(lines):
        if mask[index]:
            out.append(line)
            continue
        pieces, last = [], 0
        links = list(_INLINE_LINK_RE.finditer(line)) if link_labels else []
        definition = _REF_DEF_RE.match(line) if link_labels else None
        if definition is not None:
            links.append(definition)
        for code in _CODE_SPAN_RE.finditer(line):
            if any(link.start() <= code.start() and code.end() <= link.end("pre") for link in links):
                continue
            pieces.append(fix(line[last:code.start()]))
            pieces.append(code.group(0))
            last = code.end()
        pieces.append(fix(line[last:]))
        out.append("".join(pieces))
    return "".join(out)


def rewrite_links(text: str, old_dir: str, new_dir: str, mapper: Callable[[str], str]) -> tuple[str, int]:
    """Repair inline links and link-reference definitions outside code; (text, count)."""
    count = 0

    def fix(segment: str) -> str:
        nonlocal count

        def inline(match: re.Match[str]) -> str:
            nonlocal count
            new = repoint(match.group("dest"), old_dir, new_dir, mapper)
            if new is None:
                return match.group(0)
            count += 1
            return match.group("pre") + new + match.group("post")

        out: list[str] = []
        for line in segment.splitlines(keepends=True):
            line = _INLINE_LINK_RE.sub(inline, line)
            ref = _REF_DEF_RE.match(line)
            if ref:
                new = repoint(ref.group("dest"), old_dir, new_dir, mapper)
                if new is not None:
                    count += 1
                    line = ref.group("pre") + new + line[ref.end():]
            out.append(line)
        return "".join(out)

    return _outside_code(text, fix, markdown=True, link_labels=True), count


def _mention_patterns(old: str) -> list[re.Pattern[str]]:
    """`old` as a whole path segment run, in forward- and backslash form."""
    tail = r"(?![A-Za-z0-9_-]|\.\d)"
    return [
        re.compile(r"(?<![A-Za-z0-9_.-])" + re.escape(form) + tail)
        for form in (old, old.replace("/", "\\"))
    ]


def _in_url(text: str, start: int) -> bool:
    """True when the match at `start` sits inside a URL token (a scheme or `//` before it)."""
    token_start = max(text.rfind(c, 0, start) for c in " \t\r\n(<[\"'`") + 1
    token = text[token_start:start]
    return "://" in token or token.startswith("//") or "www." in token


def rewrite_mentions(text: str, old: str, new: str, markdown: bool = False) -> tuple[str, int]:
    """Replace plain mentions of the old tree outside URLs and, in Markdown, outside code."""
    if old not in text and old.replace("/", "\\") not in text:
        return text, 0
    count = 0

    def fix(segment: str) -> str:
        nonlocal count
        for pattern, replacement in zip(_mention_patterns(old), (new, new.replace("/", "\\"))):
            source = segment

            def swap(match: re.Match[str], r: str = replacement, within: str = source) -> str:
                nonlocal count
                if _in_url(within, match.start()):
                    return match.group(0)
                count += 1
                return r
            segment = pattern.sub(swap, source)
        return segment

    return _outside_code(text, fix, markdown), count


@dataclass
class Repair:
    new_rel: str
    old_rel: str
    original: str
    repaired: str
    links: int
    mentions: int


def link_eligible(old_rel: str) -> bool:
    """Markdown anywhere gets its links repaired; a link is navigation, not evidence."""
    return posixpath.splitext(old_rel)[1].lower() in MARKDOWN_SUFFIXES


def mention_eligible(old_rel: str, own_archive: str | None = None) -> bool:
    """Plain path mentions are rewritten only where a path is live data, never in evidence.

    The allowlist: known-gaps trackers, plans, `docs/todos.md`, README-style indexes
    under `docs/`, and scripts and tests that read a path. Nothing under
    `docs/archives/` (another archive's evidence records the tree as it was), and no
    HTML, JSON, CSV, or other captured output elsewhere. The one exception is
    `own_archive`: the minor close passes its own archive tree, whose plans a member
    archive moved there early and which still name the tree being archived.
    """
    name = posixpath.basename(old_rel)
    suffix = posixpath.splitext(name)[1].lower()
    if suffix not in MARKDOWN_SUFFIXES and historical_reference(old_rel):
        return False
    if own_archive and old_rel.startswith(own_archive + "/plans/") and suffix == ".md":
        return True
    if old_rel.startswith(("docs/archives/", "docs/archive/")):
        return False
    if name == "known-gaps.md" or old_rel == "docs/todos.md":
        return True
    if suffix == ".md" and "/plans/" in f"/{old_rel}":
        return True
    if old_rel.startswith("docs/") and name in INDEX_NAMES:
        return True
    return old_rel.startswith(("scripts/", "tests/")) and suffix in PROGRAM_SUFFIXES


def safe_reference_path(root: Path, rel: str) -> bool:
    """Reject symbolic/reparse paths before reading content or planning a replacement."""
    path = root / rel
    try:
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
        current = path
        while current != root:
            attributes = getattr(current.lstat(), "st_file_attributes", 0)
            if current.is_symlink() or attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
                return False
            if current.parent == current:
                return False
            current = current.parent
        return path.is_file()
    except (OSError, ValueError):
        return False


def source_mentions(text: str, old: str, new: str, suffix: str) -> tuple[str, int]:
    """Keep the established source-literal repair while preserving comment regions."""
    regions = []
    if suffix == ".py":
        import io
        import tokenize

        offsets, offset = [0], 0
        for line in text.splitlines(keepends=True):
            offset += len(line)
            offsets.append(offset)
        try:
            for token in tokenize.generate_tokens(io.StringIO(text).readline):
                literal = token.string.lstrip("rRuUbBfF")
                if token.type == tokenize.COMMENT or (token.type == tokenize.STRING and literal.startswith(('"""', "'''"))):
                    regions.append((offsets[token.start[0] - 1] + token.start[1], offsets[token.end[0] - 1] + token.end[1]))
        except (tokenize.TokenError, IndentationError, SyntaxError):
            return text, 0
    else:
        # Quoted tokens precede comments, so a quoted # or // is not a comment.
        pattern = re.compile(r'''(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\#[^\r\n]*|//[^\r\n]*|/\*[\s\S]*?(?:\*/|\Z)|<\#[\s\S]*?(?:\#>|\Z))''')
        for match in pattern.finditer(text):
            if match.group().startswith(("#", "//", "/*", "<#", "`")):
                regions.append(match.span())
    pieces, count, last = [], 0, 0
    for start, end in regions:
        repaired, found = rewrite_mentions(text[last:start], old, new)
        pieces.extend((repaired, text[start:end]))
        count += found
        last = end
    repaired, found = rewrite_mentions(text[last:], old, new)
    return "".join([*pieces, repaired]), count + found


def historical_reference(rel: str) -> bool:
    rel = rel.lower()
    parts = rel.split("/")
    return ("evidence" in parts or rel.startswith(("docs/archives/", "docs/archive/"))
            or (rel.startswith("docs/releases/") and any(part in {"development", "analysis", "research", "comparisons"} for part in parts)))


def reference_inventory(root: Path, files: list[str], moves: list[tuple[str, str]]) -> dict:
    """Classify tracked operational references without rewriting any input."""
    import shlex

    root = root.resolve()
    result = {"scanned": 0, "omitted": 0, "incomplete": False, "blocking": 0, "total_findings": 0, "findings": [],
              "classified_historical": 0, "not_read": []}
    patterns = [(source, destination, _mention_patterns(source)) for source, destination in moves]

    def add(rel, line, category, key="", remedy=""):
        result["total_findings"] += 1
        result["blocking"] += category == "operational"
        result["findings"].append({"path": rel, "line": line, "key": key, "category": category, "remedy": remedy})
        result["findings"].sort(key=lambda item: (item["path"], item["line"], item["key"], item["category"]))
        del result["findings"][REFERENCE_DISPLAY_LIMIT:]

    def matches(text):
        return any(pattern.search(text) for _source, _destination, pair in patterns for pattern in pair)

    def inspect_json(value, rel, text, key="$"):
        if isinstance(value, dict):
            for name, item in sorted(value.items()):
                inspect_json(name, rel, text, key + "{key:" + json.dumps(name) + "}")
                inspect_json(item, rel, text, key + "[" + json.dumps(name) + "]")
        elif isinstance(value, list):
            for index, item in enumerate(value):
                inspect_json(item, rel, text, f"{key}[{index}]")
        elif isinstance(value, str) and matches(value):
            at = text.find(json.dumps(value, ensure_ascii=False))
            line = text.count("\n", 0, max(0, at)) + 1
            if historical_reference(rel):
                add(rel, line, "historical", key)
                return
            normalized = posixpath.normpath(value.replace("\\", "/"))
            mapped = map_moves(normalized, moves)
            if mapped != normalized:
                add(rel, line, "operational", key, "Update the live owner input or regenerate its manifest for " + mapped + "; never edit a sealed receipt.")
            else:
                add(rel, line, "unverified", key, "Embedded path mention requires owner review; unsupported shape.")

    for rel in sorted(set(files)):
        path = root / rel
        if path.suffix.lower() not in CODE_SUFFIXES | MARKDOWN_SUFFIXES | {".html", ".log", ".xml"} and path.name != ".gitattributes":
            continue
        try:
            if not safe_reference_path(root, rel):
                raise OSError("unsafe alias")
            initial = path.stat()
            # Use only the archive roots already protected by historical_reference, not active evidence.
            if path.suffix.lower() == ".json" and rel.lower().startswith(("docs/archives/", "docs/archive/")):
                if (not stat.S_ISREG(initial.st_mode) or initial.st_nlink != 1
                        or path.resolve(strict=True).relative_to(root).as_posix() != rel
                        or not safe_reference_path(root, rel)):
                    raise OSError("unsafe protected archive identity")
                verified = path.lstat()
                if ((verified.st_dev, verified.st_ino, verified.st_mode, verified.st_nlink, verified.st_size, verified.st_mtime_ns)
                        != (initial.st_dev, initial.st_ino, initial.st_mode, initial.st_nlink, initial.st_size, initial.st_mtime_ns)):
                    raise OSError("changed protected archive identity")
                result["classified_historical"] += 1
                if len(result["not_read"]) < REFERENCE_DISPLAY_LIMIT:
                    result["not_read"].append({"path": rel, "bytes": initial.st_size,
                        "reason": "protected archive JSON; metadata-only classification; body not read"})
                continue
            result["scanned"] += 1
            limit = REFERENCE_MAX_BYTES
            if (rel.startswith("docs/releases/") and path.suffix.lower() == ".json" and historical_reference(rel)
                    and any(rel.startswith(source + "/") for source, _ in moves)):
                limit = RELEASE_HISTORY_JSON_MAX_BYTES
            with path.open("rb") as handle:
                opened = os.fstat(handle.fileno())
                if not safe_reference_path(root, rel) or (opened.st_dev, opened.st_ino) != (initial.st_dev, initial.st_ino):
                    raise OSError("changed identity")
                raw = handle.read(limit + 1)
                after = os.fstat(handle.fileno())
            if len(raw) > limit or (after.st_size, after.st_mtime_ns) != (initial.st_size, initial.st_mtime_ns):
                raise OSError("size limit or changed input")
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                # Undecodable programs and Unicode BOMs are text inputs, not opaque binary
                # fixtures. Wide encodings separate ASCII path characters with NUL bytes,
                # so a byte-preserving decode cannot rule out a reference in those inputs.
                if (path.suffix.lower() in PROGRAM_SUFFIXES | {".json"} or path.name == ".gitattributes"
                        or raw.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff"))
                        or matches(raw.decode("latin-1").replace("\x00", ""))):
                    raise
                continue
            # NUL removal only checks possible references; it never decodes or rewrites input.
            if "\x00" in text and matches(text.replace("\x00", "")):
                raise ValueError("NUL-separated reference requires owner review")
            if path.suffix.lower() == ".json":
                try:
                    value = json.loads(text)
                except ValueError:
                    # A sealed historical capture is never an operational input, and some
                    # captures prefix a console line before the payload. Scan it as text so
                    # it cannot block an archive; unparseable live JSON still fails closed.
                    if not historical_reference(rel):
                        raise
                    for line, body in enumerate(text.splitlines(), 1):
                        if matches(body):
                            add(rel, line, "historical", remedy="Unparseable historical capture; reviewed as text, never rewritten.")
                else:
                    inspect_json(value, rel, text)
            elif path.name == ".gitattributes":
                for line, body in enumerate(text.splitlines(), 1):
                    if not body.strip() or body.lstrip().startswith("#"):
                        continue
                    fields = shlex.split(body, comments=False)
                    if not fields:
                        continue
                    selector = posixpath.normpath(posixpath.join(posixpath.dirname(rel), fields[0].lstrip("/")))
                    if matches(selector):
                        add(rel, line, "operational", "selector", "Update the live attribute selector explicitly for the archive path.")
            elif matches(text):
                for line, body in enumerate(text.splitlines(), 1):
                    if matches(body):
                        add(rel, line, "historical-or-ambiguous", remedy="Review this mention; comments and captures are not rewritten.")
        except (OSError, ValueError, UnicodeDecodeError, RecursionError):
            result["omitted"] += 1
            result["incomplete"] = True
            add(rel, 1, "unverified", remedy="Input unreadable, aliased, invalid, changed or over its size limit. Archive is unavailable.")
    result["display_omitted"] = max(0, result["total_findings"] - len(result["findings"]))
    del result["not_read"][max(0, REFERENCE_DISPLAY_LIMIT - len(result["findings"])):]
    result["not_read_display_omitted"] = result["classified_historical"] - len(result["not_read"])
    return result


def reference_preflight(rctx: ck.RepoContext, files: list[str], moves: list[tuple[str, str]]) -> list[Refused]:
    """Bound potentially blocking inventory I/O in an isolated child process."""
    worker = ("import json,sys;sys.path.insert(0,sys.argv[1]);import minor_close as mc;"
              "data=json.load(sys.stdin);print(json.dumps(mc.reference_inventory(mc.Path(sys.argv[2]),data['files'],data['moves']),sort_keys=True))")
    try:
        timeout = rctx.budget.remaining()
        if timeout <= 0:
            raise OSError("budget exhausted")
        proc = subprocess.run([sys.executable, "-I", "-c", worker, str(Path(__file__).resolve().parent), str(rctx.root)],
                              input=json.dumps({"files": files, "moves": moves}), capture_output=True, text=True,
                              encoding="utf-8", check=False, timeout=timeout, env=ck._env(), **ck.NO_WINDOW)
        report = json.loads(proc.stdout) if proc.returncode == 0 and len(proc.stdout.encode()) <= REFERENCE_MAX_BYTES else None
        if not isinstance(report, dict):
            raise TypeError("unavailable inventory")
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
        return [Refused("cannot-verify", "archive reference inventory unavailable")]
    print("archive-reference-inventory " + json.dumps(report, sort_keys=True), file=sys.stderr)
    print("notice: newly_broken covers Markdown-link comparison only; reference classification has its own scope.", file=sys.stderr)
    if report["incomplete"]:
        return [Refused("cannot-verify", "archive reference inventory incomplete")]
    if report["blocking"]:
        return [Refused("archive-reference-unresolved", f"{report['blocking']} supported live reference(s); repair through the owning input or generator")]
    return []


def archive_link_mapper(root: Path, src: str, dst: str) -> Callable[[str], str]:
    """The archive target map, shared with immutable-plan reconstruction."""
    shape = re.fullmatch(r"docs/archives/v(0|[1-9]\d*)/v\1\.(0|[1-9]\d*)", dst)
    archive = bool(shape and src in {
        tree.format(M=shape[1], m=shape[2]) for tree in cm.ACTIVE_TREES
    })

    def mapper(path: str) -> str:
        if path != src and not path.startswith(src + "/"):
            return path
        mapped = dst + path[len(src):]
        if not archive or not path.startswith(src + "/archives/"):
            return mapped
        if ("\\" in path or ":" in path
                or any(not part or part in {".", ".."} or part.rstrip(". ") != part
                       for part in path.split("/"))):
            return mapped
        canonical = "docs/" + path[len(src) + 1:]
        candidates = []
        try:
            for rel in (path, mapped, canonical):
                candidate = root
                for part in rel.split("/"):
                    candidate /= part
                    if ck._private_reparse(candidate):
                        return mapped
                candidates.append(candidate)
            if (not candidates[0].exists() and not candidates[1].exists()
                    and candidates[2].is_file()):
                return canonical
        except OSError:
            return mapped
        return mapped

    return mapper


def plan_repairs(
    root: Path, files: list[tuple[str, str, str]], src: str, dst: str, own_archive: str | None = None,
) -> list[Repair]:
    """Every tracked file whose references to the moved tree change (one move, `src` -> `dst`)."""
    return plan_moves_repairs(root, files, [(src, dst)], own_archive)


def map_moves(path: str, moves: list[tuple[str, str]]) -> str:
    """`path` after the first (old prefix, new prefix) move that covers it, else unchanged."""
    for old, new in moves:
        if path == old or path.startswith(old + "/"):
            return new + path[len(old):]
    return path


def plan_moves_repairs(
    root: Path, files: list[tuple[str, str, str]], moves: list[tuple[str, str]], own_archive: str | None = None,
) -> list[Repair]:
    """Every tracked file whose references to the moved prefixes change.

    `files` is (path to read, pre-move path, post-move path). Markdown gets the link
    pass (classes 2, 3, 5, and 7 of the renumber procedure's reference list: links
    from sibling trees, link-reference definitions, tracker rows, and evidence under
    the moved tree), then files on the mention allowlist get the plain-mention pass
    (classes 1, 4, and 6: plan and tracker prose, self-referential task-line paths,
    and tracker headings), once per moved prefix and for exactly that prefix, so a
    mention of a path that does not move (a shared known-gaps file) is left as it is.
    Links inside URLs and code are never touched. A whole-tree archive is the one
    move [(tree, dest)].
    """

    # Each move keeps the archive canonical-link repair of `archive_link_mapper`;
    # the first move covering a path wins, exactly as `map_moves` orders them.
    move_mappers = [(old, archive_link_mapper(root, old, new)) for old, new in moves]

    def mapper(path: str) -> str:
        for old, move_mapper in move_mappers:
            if path == old or path.startswith(old + "/"):
                return move_mapper(path)
        return path

    repairs: list[Repair] = []
    for read_rel, old_rel, new_rel in files:
        links_ok, mentions_ok = link_eligible(old_rel), mention_eligible(old_rel, own_archive)
        if not links_ok and not mentions_ok:
            continue
        path = root / read_rel
        try:
            if not safe_reference_path(root, read_rel):
                continue
            if path.stat().st_size > MAX_TEXT_BYTES:
                continue
            with path.open("r", encoding="utf-8", newline="") as handle:
                original = handle.read()
        except (OSError, UnicodeDecodeError):
            continue
        text, links, mentions = original, 0, 0
        if links_ok:
            text, links = rewrite_links(text, posixpath.dirname(old_rel), posixpath.dirname(new_rel), mapper)
        if mentions_ok:
            for src, dst in moves:
                text, found = rewrite_mentions(text, src, dst, markdown=True) if links_ok else source_mentions(text, src, dst, path.suffix.lower())
                mentions += found
        if text != original:
            repairs.append(Repair(new_rel, old_rel, original, text, links, mentions))
    return repairs


def residual_references(
    root: Path, files: list[tuple[str, str, str]], repairs: list[Repair], src: str,
) -> dict[str, int]:
    """Count old-tree mentions after planned repairs, including code and captured data.

    Reporting never rewrites these bytes: JSON receipts and historical evidence
    can contain hashes and must not be changed by a general path substitution.
    """
    projected = {repair.old_rel: repair.repaired for repair in repairs}
    patterns = _mention_patterns(src)
    residual = {}
    for read_rel, old_rel, new_rel in files:
        try:
            if old_rel in projected:
                text = projected[old_rel]
            else:
                path = root / read_rel
                if path.stat().st_size > MAX_TEXT_BYTES:
                    continue
                text = path.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError):
            continue
        count = sum(len(pattern.findall(text)) for pattern in patterns)
        if count:
            residual[new_rel] = count
    return residual


# --------------------------------------------------------------------------- migrate


def _block_end(text: str, start: int, level: int) -> int:
    """Offset of the first heading at `level` or above after `start`, else len(text)."""
    lines = text[start:].splitlines(keepends=True)
    pos = start
    for index, line in enumerate(lines):
        if index > 0:
            match = re.match(r"^(#{1,6})[ \t]", line)
            if match and len(match.group(1)) <= level:
                return pos
        pos += len(line)
    return len(text)


def _find_heading(text: str, level: int, predicate: Callable[[str], bool], start: int = 0, end: int | None = None) -> int | None:
    end = len(text) if end is None else end
    # `\r` too: a ledger checked out with CRLF endings must still match its headings,
    # or the summary-count check and update would silently be skipped.
    for match in re.finditer(r"^(#{1,6})[ \t]+(.*?)[ \t\r]*$", text[start:end], re.MULTILINE):
        if len(match.group(1)) == level and predicate(match.group(2)):
            return start + match.start()
    return None


def _template(token: str, version: str, project: str, date: str, nl: str) -> str:
    rows = [f"| {label} ({kind}) | 0 | 0 |" for label, kind in SUMMARY_ROWS]
    return nl.join([
        f"# Known Gaps - {token}", "",
        f"**Project**: {project}",
        "**Status**: in-progress",
        f"**Last updated**: {date}",
        "**Open items**: 0", "",
        _section_body(version, rows).replace(chr(10), nl), "",
    ])


def _section_body(version: str, rows: list[str]) -> str:
    return "\n".join([
        f"## {version}", "", "### Summary", "",
        "| Category | Open | Resolved |", "|---|---|---|", *rows, "",
        "### Open Items", "",
        "### Resolved", "",
        "| ID | Title | Resolved in | Notes |", "|---|---|---|---|",
    ])


def _derived_open(text: str, section: str, kind: str) -> int:
    return sum(
        1 for i in cm.parse_ledger(text) if i.section == section and i.kind == kind and i.state == "open"
    )


def _adjust_summary(text: str, section: str, kind: str, before: str) -> str:
    """Set the section's Summary Open cell for `kind` to the derived count.

    The row must equal the count derived from the file before the change (the
    tracker's hard-stop rule); a section without a Summary row is left as it is.
    """
    head = _find_heading(text, 2, lambda h: h == section)
    if head is None:
        return text
    end = _block_end(text, head, 2)
    summary = _find_heading(text, 3, lambda h: h.lower().startswith("summary"), head, end)
    if summary is None:
        return text
    summary_end = _block_end(text, summary, 3)
    row_re = re.compile(r"^(\|[^|\n]*\(" + kind + r"\)[^|\n]*\|\s*)(\d+)(\s*\|)", re.MULTILINE)
    row = row_re.search(text, summary, summary_end)
    if row is None:
        return text
    if int(row.group(2)) != _derived_open(before, section, kind):
        raise Refused("summary-mismatch", f"{section.split()[0]} {kind}")
    new = _derived_open(text, section, kind)
    return text[: row.start(2)] + str(new) + text[row.end(2):]


def _set_header(text: str, date: str) -> str:
    """Set `**Last updated**` and the derived `**Open items**` total in the file header."""
    nl = _newline(text)
    first = re.search(r"^## ", text, re.MULTILINE)
    header_end = first.start() if first else len(text)
    header, rest = text[:header_end], text[header_end:]
    total = sum(1 for i in cm.parse_ledger(text) if i.state == "open")
    header = re.sub(r"^\*\*Last updated\*\*:[^\r\n]*", f"**Last updated**: {date}", header, count=1, flags=re.MULTILINE)
    line = f"**Open items**: {total}"
    if re.search(r"^\*\*Open items\*\*:", header, re.MULTILINE):
        header = re.sub(r"^\*\*Open items\*\*:[^\r\n]*", line, header, count=1, flags=re.MULTILINE)
    else:
        anchor = None
        for key in ("Last updated", "Status", "Project"):
            anchor = re.search(r"^\*\*" + key + r"\*\*:[^\r\n]*", header, re.MULTILINE)
            if anchor:
                break
        if anchor:
            header = header[: anchor.end()] + nl + line + header[anchor.end():]
        else:
            header = header.rstrip() + nl + nl + line + nl + nl
    return header + rest


def _entry(item: cm.GapItem, gid: str, level: int, body: str, lines: list[str], nl: str) -> str:
    title = item.title
    kept = body.strip("\r\n").rstrip()  # one blank line after the heading, never two
    parts = [f"{'#' * level} {gid}{title}", ""]
    if kept:
        parts += [kept, ""]
    parts += lines
    return nl.join(parts) + nl + nl


def _insert_entry(text: str, version: str, item: cm.GapItem, gid: str, body: str, lines: list[str]) -> str:
    """Append the migrated entry under the target's `## <version>` Open Items."""
    nl = _newline(text)
    head = _find_heading(text, 2, lambda h: h.split()[0] == version if h.split() else False)
    if head is None:
        rows = [f"| {label} ({kind}) | 0 | 0 |" for label, kind in SUMMARY_ROWS]
        text = text.rstrip() + nl + nl + _section_body(version, rows).replace("\n", nl) + nl
        head = _find_heading(text, 2, lambda h: h.split()[0] == version if h.split() else False)
        assert head is not None
    section_end = _block_end(text, head, 2)
    open_at = _find_heading(text, 3, lambda h: h.lower().startswith("open items"), head, section_end)
    if open_at is None:
        resolved = _find_heading(text, 3, lambda h: h.lower().startswith("resolved"), head, section_end)
        insert_at = resolved if resolved is not None else section_end
        text = text[:insert_at] + "### Open Items" + nl + nl + text[insert_at:]
        section_end = _block_end(text, head, 2)
        open_at = _find_heading(text, 3, lambda h: h.lower().startswith("open items"), head, section_end)
        assert open_at is not None
    open_end = _block_end(text, open_at, 3)
    level, insert_at = 4, open_end
    category = CATEGORY_NAMES.get(item.kind)
    has_categories = any(
        not cm.LEDGER_ITEM_RE.match(m.group(1))
        for m in re.finditer(r"^#### (.+?)\s*$", text[open_at:open_end], re.MULTILINE)
    )
    if has_categories:
        level = 5
        cat_at = None if category is None else _find_heading(
            text, 4, lambda h: h.strip().lower() == category.lower(), open_at, open_end
        )
        if cat_at is None:
            text = text[:open_end] + f"#### {category or item.kind}" + nl + nl + text[open_end:]
            cat_at = open_end  # the new category ends where Open Items did: at the next `###`
        insert_at = _block_end(text, cat_at, 4)
    if cm.legacy_title(item.title) is not None:
        body_lines = body.splitlines(keepends=True)
        body_mask, unclosed = cm.fence_mask(body_lines)
        if unclosed or any(not body_mask[n] and re.match(r"^ {0,3}#{1," + str(level) + r"}\s", line)
                           for n, line in enumerate(body_lines)):
            raise Refused("legacy-nesting-ambiguous", item.gid)
    else:
        level = min(level, item.level)  # keep nested source headings inside the copied item
    before = text[:insert_at]
    if before and not before.endswith(nl + nl):
        before = before.rstrip("\r\n") + nl + nl
    return before + _entry(item, gid, level, body, lines, nl) + text[insert_at:].lstrip("\r\n")


def _next_gid(text: str, kind: str) -> str:
    numbers = [int(i.gid.split("-")[1]) for i in cm.parse_ledger(text)
               if i.kind == kind and re.fullmatch(re.escape(kind) + r"-([0-9]+)", i.gid)]
    return f"{kind}-{max(numbers, default=0) + 1}"


@dataclass
class MigrationPlan:
    pid: str
    source: cm.Ledger
    item: cm.GapItem
    target_path: Path
    target_rel: str
    target_before: str | None
    target_after: str
    source_after: str
    new_gid: str
    reused: bool


def _project_name(root: Path, text: str) -> str:
    found = re.search(r"^\*\*Project\*\*:\s*([^\r\n]+)", text, re.MULTILINE)
    return found.group(1).strip() if found else root.name


def plan_migration(
    rctx: ck.RepoContext, token: str, record: dict, pid: str, reason: str, evidence: str, date: str,
    *, to: str | None = None,
) -> MigrationPlan:
    """Every check the Migrate mode requires, then the two files' new text, unwritten."""
    source_token, gid = pid.split("#")
    source_minor = cm.minor_of(source_token)
    if source_minor > cm.minor_of(token):
        raise Refused("out-of-scope", pid)
    target_token = cm.next_minor(token)
    if to is not None:
        if not cm.PLAN_TOKEN_RE.fullmatch(to) or not to.endswith('.0'):
            raise ck.Malformed('--to must be a minor-start version such as v2.15.0')
        target_minor = cm.minor_of(to)
        if not source_minor < target_minor <= cm.minor_of(target_token):
            raise Refused('migration-target-out-of-scope', to)
        target_token = 'v{}.{}'.format(*target_minor)
    grant = next((g for g in cm.amendment_gap_grants(record) if g["id"] == pid), None)
    if grant is not None and grant.get("target_version") not in (None, target_token + ".0"):
        raise Refused("migration-destination-not-approved", pid)
    claims = [scope for scope in cm.historical_supplements(record) if pid in scope['request']['ids']]
    if claims and (len(claims) != 1 or target_token + '.0' != claims[0]['request']['destination']):
        raise Refused('supplemental-destination-not-approved', pid)
    ledgers, unreadable = cm.load_ledgers(rctx.root)
    if unreadable:
        raise Refused("ledger-unreadable", unreadable[0])
    sources = [l for l in ledgers if l.minor == source_minor]
    if len(sources) != 1:
        raise Refused("source-ledger-missing" if not sources else "source-ledger-ambiguous", source_token)
    source = sources[0]
    if source.problems:
        raise Refused("ledger-unparsed", f"{source.rel} {source.problems[0]}")
    matches = [i for i in source.items if i.gid == gid]
    open_items = [i for i in matches if i.state == "open"]
    if len(open_items) > 1:
        raise Refused("gap-ambiguous", pid)
    if not open_items:
        raise Refused("already-migrated" if any(i.state == "migrated" for i in matches) else "gap-not-open", pid)
    item = open_items[0]
    # The shared ordinary migration gate or exact frozen recording-task disposition.
    # Neither path changes the frozen inherited ids, sensitivity rule or any budget.
    gate, why = cm.migration_gate(rctx, record, source_minor, gid, item)
    if gate == "cannot-verify":
        raise Refused("cannot-verify", "ledger history at the record start")
    if gate != "met":
        raise Refused(why, pid)
    if why == "t027-unmeasured":
        terms = record[cm.T027_FIELD]["page"]["gap"]
        if reason != terms["migration_reason"]:
            raise Refused("migration-reason-not-approved", pid)
        if target_token + ".0" != terms["target_version"]:
            raise Refused("migration-destination-not-approved", pid)
    if grant is not None and reason != grant["reason"]:
        raise Refused("migration-reason-outside-amendment", pid)
    if why == "planned-follow-on" and reason != "user-deferred":
        raise Refused("planned-followon-reason-invalid", pid)
    tmin = cm.minor_of(target_token)
    target_path, target_rel, target_before = _target_ledger(rctx, ledgers, target_token)
    scoped = [source, cm.Ledger(target_path, target_rel, tmin, "active", target_before or "", [])]
    excluded = cm.excluded_ledgers(ck, rctx, token, record, scoped)
    if excluded is None:
        raise Refused("cannot-verify", "which branches touch the ledgers")
    if source.rel in excluded:
        raise Refused("source-" + excluded[source.rel], source.rel)
    if target_rel in excluded:
        raise Refused("target-" + excluded[target_rel], target_rel)
    plan = _migration_texts(rctx, pid, source, item, target_token, (target_path, target_rel, target_before),
                            reason, evidence, date, ledgers=ledgers)
    if why == "planned-follow-on":
        copies = [i for i in cm.parse_ledger(plan.target_after) if i.gid == plan.new_gid]
        if len(copies) != 1 or not cm.planned_followon_copy(source_token, item, copies[0], source_rel=source.rel, target_rel=target_rel):
            raise Refused("planned-followon-copy-altered", pid)
    return plan


def _target_ledger(rctx: ck.RepoContext, ledgers: list[cm.Ledger], target_token: str) -> tuple[Path, str, str | None]:
    """(path, repository-relative path, current text or None) of the next minor's active ledger."""
    tmin = cm.minor_of(target_token)
    targets = [l for l in ledgers if l.minor == tmin]
    active = [l for l in targets if l.layout == "active"]
    if targets and not active:
        raise Refused("target-archived", target_token)
    if len(targets) > 1:
        raise Refused("target-ledger-ambiguous", target_token)
    if active:
        if active[0].problems:
            raise Refused("ledger-unparsed", f"{active[0].rel} {active[0].problems[0]}")
        return active[0].path, active[0].rel, active[0].text
    target_rel = cm.ledger_rels(*tmin)[0]
    return rctx.root / target_rel, target_rel, None


def _migration_texts(
    rctx: ck.RepoContext, pid: str, source: cm.Ledger, item: cm.GapItem, target_token: str,
    target: tuple[Path, str, str | None], reason: str, evidence: str, date: str,
    label: str | None = None, ledgers: list[cm.Ledger] | None = None,
) -> MigrationPlan:
    """Both files' new text for moving one open item to a later minor's `.0` section.

    `label` names the source as `vX.Y.Z#ID` for a one-plan run, whose ledger repeats
    ids across version sections; a minor close names it `vX.Y#ID`.
    """
    gid = item.gid
    source_label = label or f"{source.token()}#{gid}"
    target_path, target_rel, target_before = target
    target_version = target_token + ".0"
    tmin = cm.minor_of(target_token)
    nl = _newline(source.text)
    target_text = target_before if target_before is not None else _template(
        target_token, target_version, _project_name(rctx.root, source.text), date, nl
    )
    target_items, problems = cm.parse_ledger_full(target_text)
    target_ledger = cm.Ledger(target_path, target_rel, tmin, "active", target_text, target_items, problems)
    context = [ledger for ledger in (ledgers or [source]) if ledger.rel != target_rel] + [target_ledger]
    copy_reason, existing = cm.migration_copy_status(
        context, target_version, source, item, label=label, require_reason=True,
    )
    if copy_reason not in {"migration-copy-complete", "migration-target-missing"}:
        raise Refused(copy_reason, pid)
    if existing is not None:
        # A re-run after a partial write: the copy exists, so never write a duplicate entry.
        target_after, new_gid, reused = target_text, existing[1].gid, True
    else:
        new_gid = _next_gid(target_text, item.kind)
        body, _ = rewrite_links(
            item.body, posixpath.dirname(source.rel), posixpath.dirname(target_rel), lambda p: p
        )
        # A second migration keeps the earlier `**Migrated from**` line in the body
        # and adds this one, so the chain back to the first minor stays readable.
        lines = [
            f"- **Migrated from**: {source_label} on {date} (reason: {reason})",
            f"- **Migration evidence**: {evidence}",
        ]
        target_after = _insert_entry(target_text, target_version, item, new_gid, body, lines)
        target_after = _adjust_summary(target_after, _section_heading(target_after, target_version), item.kind, target_text)
        target_after = _set_header(target_after, date)
        reused = False
    if not reused:
        target_items, problems = cm.parse_ledger_full(target_after)
        target_ledger = cm.Ledger(target_path, target_rel, tmin, "active", target_after, target_items, problems)
        context = [ledger for ledger in context if ledger.rel != target_rel] + [target_ledger]
        copy_reason, _copy = cm.migration_copy_status(
            context, target_version, source, item, label=label, require_reason=True,
        )
        if copy_reason != "migration-copy-complete":
            raise Refused(copy_reason, pid)
    source_after = source.text[: item.heading_end] + f" - MIGRATED to {target_version}" + source.text[item.heading_end:]
    source_after = _adjust_summary(source_after, item.section, item.kind, source.text)
    source_after = _set_header(source_after, date)
    return MigrationPlan(pid, source, item, target_path, target_rel, target_before, target_after,
                         source_after, new_gid, reused)


def _section_heading(text: str, version: str) -> str:
    for match in re.finditer(r"^## (.*?)[ \t\r]*$", text, re.MULTILINE):
        if match.group(1).split() and match.group(1).split()[0] == version:
            return match.group(1)
    return version


def _read_exact(path: Path) -> str | None:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return handle.read()
    except FileNotFoundError:
        return None


def apply_migration(plan: MigrationPlan) -> None:
    """Write the target, then the source; a concurrent edit or a failure writes neither."""
    if _read_exact(plan.source.path) != plan.source.text:
        raise Refused("source-changed", plan.source.rel)
    if _read_exact(plan.target_path) != plan.target_before:
        raise Refused("target-changed", plan.target_rel)
    if not plan.reused:
        _write_atomic(plan.target_path, plan.target_after)
    try:
        if _read_exact(plan.source.path) != plan.source.text:
            raise Refused("source-changed", plan.source.rel)
        _write_atomic(plan.source.path, plan.source_after)
    except (OSError, Refused):
        if not plan.reused and _read_exact(plan.target_path) == plan.target_after:
            if plan.target_before is None:
                plan.target_path.unlink(missing_ok=True)
            else:
                _write_atomic(plan.target_path, plan.target_before)
        raise


def _restore_repair(plan: MigrationPlan) -> None:
    """Rollback only this transaction's exact writes; concurrent edits are never overwritten."""
    for path, before, after in ((plan.source.path, plan.source.text, plan.source_after),
                                (plan.target_path, plan.target_before, plan.target_after)):
        if _read_exact(path) == before:
            continue
        if _read_exact(path) != after:
            raise Refused('repair-rollback-conflict', 'preserved concurrent edit')
        if before is None:
            path.unlink()
        else:
            _write_atomic(path, before)


def _repair_cas(record: dict) -> None:
    import hashlib
    if hashlib.sha256(record.record_path.read_bytes()).hexdigest() != record.loaded_sha256:
        raise ck.MinorConflict('minor-record-changed')


def _corrective_migrate(rctx: ck.RepoContext, args: argparse.Namespace, pid: str,
                        evidence: str, date: str) -> MigrationPlan:
    try:
        record, _scope, _entry = cm.repair_scope_record(ck, rctx, args.minor, args.session, args.repair_scope)
    except ValueError as exc:
        raise Refused('repair-scope-invalid', str(exc)) from exc
    plan = None
    attempted = False
    try:
        with ck.minor_transaction(record):
            record, scope, entry = cm.repair_scope_record(ck, rctx, args.minor, args.session, args.repair_scope)
            if (pid not in scope['request']['repair']['ids']
                    or (getattr(args, 'to', None) or scope['request']['destination']) != scope['request']['destination']
                    or not entry.get('request', {}).get('verification')):
                raise Refused('repair-scope-invalid', 'id, destination or probe binding')
            plan = plan_migration(rctx, args.minor, record, pid, args.reason, evidence, date,
                                  to=scope['request']['destination'])
            _repair_cas(record)
            if not args.dry_run:
                attempted = True
                apply_migration(plan)
                _repair_cas(record)
        return plan
    except BaseException:
        if plan is not None and attempted:
            _restore_repair(plan)
        raise


def cmd_migrate(args: argparse.Namespace) -> int:
    rctx = _context(args)
    token = args.minor
    cm.parse_minor(ck, token)
    pid = cm.normalize_gap_id(args.id)
    if pid is None:
        raise ck.Malformed("--id must name a gap such as v0.5#WN-3")
    if args.reason not in cm.MIGRATION_REASONS:
        raise ck.Malformed("--reason must be one of " + ", ".join(cm.MIGRATION_REASONS))
    evidence = " ".join(str(args.evidence or "").split())
    if not evidence:
        raise ck.Malformed("--evidence must say why the gap cannot be fixed in this minor")
    date = args.date or _today()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        raise ck.Malformed("--date must be YYYY-MM-DD")
    to = getattr(args, 'to', None)
    if getattr(args, 'repair_scope', None):
        plan = _corrective_migrate(rctx, args, pid, evidence, date)
    else:
        record, _path = _record(rctx, token, args.session)
        if record is None:
            raise Refused("approval-not-covered", f"no minor record for {token}")
        plan = plan_migration(rctx, token, record, pid, args.reason, evidence, date, to=to)
    target_token = 'v{}.{}'.format(*cm.minor_of(to)) if to else cm.next_minor(token)
    verb = "WOULD MIGRATE" if args.dry_run else "MIGRATED"
    if not args.dry_run and not getattr(args, 'repair_scope', None):
        apply_migration(plan)
    print(f"{verb} {pid} -> {target_token}#{plan.new_gid} ({target_token}.0) {plan.target_rel}")
    return EXIT_OK


# --------------------------------------------------------------------------- one-plan carry


def _plan_record(plan: str, session: str | None) -> tuple[ck.Context, dict]:
    """The plan's context and its verified schema-1 run record, or a refusal."""
    ctx = ck.Context(plan, ck.Budget(BUDGET_SECONDS))
    state = ck.load_record(ctx, session)
    if state.forced is not None:
        raise Forced(state.forced[0])
    if state.record is None or state.record.get("schema") != ck.SCHEMA:
        raise Refused("approval-not-covered", "no verified run record for this plan")
    return ctx, state.record


def _named(record: dict, name: str) -> set[str]:
    entry = next((c for c in (record.get("approvals") or {}).get("classes") or []
                  if isinstance(c, dict) and c.get("class") == name), {})
    return {pid for pid in (cm.normalize_gap_id(str(i)) for i in entry.get("named") or []) if pid}


def _last_plan(ctx: ck.Context, record: dict) -> bool:
    repo = (record.get("approvals") or {}).get("repo") or ctx.default_repo
    state = cm.last_plan_status(ck, ctx, ctx.version, repo)
    if state == "cannot-verify":
        raise Refused("cannot-verify", "whether this is the last plan of its minor")
    return state == "met"


def _source_ledger(ctx: ck.Context) -> tuple[list[cm.Ledger], cm.Ledger]:
    minor = cm.minor_of(ctx.version)
    ledgers, unreadable = cm.load_ledgers(ctx.root)
    if unreadable:
        raise Refused("ledger-unreadable", unreadable[0])
    own = [l for l in ledgers if l.minor == minor and l.layout == "active"]
    if len(own) != 1:
        raise Refused("source-ledger-missing" if not own else "source-ledger-ambiguous", ctx.version)
    if own[0].problems:
        raise Refused("ledger-unparsed", f"{own[0].rel} {own[0].problems[0]}")
    return ledgers, own[0]


_TITLE_VERSION_RE = re.compile(r"^(\s*)\(v\d+\.\d+\.\d+\)")


def carry_within(text: str, item: cm.GapItem, target: str, version: str, date: str) -> tuple[str, str]:
    """Move one open item into the next patch's section under the next free id.

    Ids repeat across a ledger's version sections, so the item takes the next free id
    of its kind, its title's `(vX.Y.Z)` tag becomes the target's, and a
    `**Carried from**: <version>#<old id>` line keeps its origin exact.
    Returns (new text, new id).
    """
    removed = text[: item.start] + text[item.end:]
    new_gid = _next_gid(text, item.kind)
    title = _TITLE_VERSION_RE.sub(lambda m: f"{m.group(1)}({target})", item.title, count=1)
    lines = [f"- **Carried from**: {version}#{item.gid} on {date}"]
    moved = _insert_entry(removed, target, replace(item, title=title), new_gid, item.body, lines)
    moved = _adjust_summary(moved, item.section, item.kind, text)
    moved = _adjust_summary(moved, _section_heading(moved, target), item.kind, text)
    return _set_header(moved, date), new_gid


def cmd_carry(args: argparse.Namespace) -> int:
    ctx, record = _plan_record(args.plan, args.session)
    if not ck._has_class(record, "carry-gaps"):
        raise Refused("approval-not-covered", "the run record does not carry carry-gaps")
    date = args.date or _today()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        raise ck.Malformed("--date must be YYYY-MM-DD")
    last = _last_plan(ctx, record)
    token = "v{}.{}".format(*cm.minor_of(ctx.version))
    ledgers, source = _source_ledger(ctx)
    chosen = [i for i in source.items if i.state == "open"
              and (last or cm.section_version(i.section) == ctx.version)]
    if args.id:
        # `WN-3`, or `v4.13.7#WN-3` when the same id is open in more than one section.
        wanted = {(raw.split("#", 1)[0] if "#" in raw else None, raw.split("#")[-1]) for raw in args.id}

        def hit(item: cm.GapItem, want: tuple[str | None, str]) -> bool:
            return want[1] == item.gid and want[0] in (None, cm.section_version(item.section))

        missing = sorted(f"{v}#{g}" if v else g for v, g in wanted if not any(hit(i, (v, g)) for i in chosen))
        if missing:
            raise Refused("gap-not-open", ", ".join(missing))
        chosen = [i for i in chosen if any(hit(i, w) for w in wanted)]
    named = _named(record, "carry-gaps")
    unnamed = [f"{token}#{i.gid}" for i in chosen if i.sensitive() and f"{token}#{i.gid}" not in named]
    if unnamed:
        raise Refused("security-not-named", ", ".join(unnamed))
    target = cm.carry_target(ctx.version, last)
    verb = "WOULD " if args.dry_run else ""
    for key in [(cm.section_version(i.section), i.gid) for i in chosen]:
        ledgers, source = _source_ledger(ctx)
        item = next(i for i in source.items if (cm.section_version(i.section), i.gid) == key and i.state == "open")
        label = f"{key[0]}#{key[1]}"
        if last:
            target_token = cm.next_minor(token)
            plan = _migration_texts(
                ctx, f"{token}#{key[1]}", source, item, target_token,
                _target_ledger(ctx, ledgers, target_token), cm.PLAN_CARRY_REASON,
                f"left open by {ctx.version}, the last plan of {token}", date, label=label, ledgers=ledgers,
            )
            if not args.dry_run:
                apply_migration(plan)
            print(f"{verb}MIGRATED {label} -> {target_token}#{plan.new_gid} ({target}) {plan.target_rel}")
            continue
        after, new_gid = carry_within(source.text, item, target, ctx.version, date)
        if not args.dry_run:
            if _read_exact(source.path) != source.text:
                raise Refused("source-changed", source.rel)
            _write_atomic(source.path, after)
        print(f"{verb}CARRIED {label} -> {target}#{new_gid} {source.rel}")
    if not chosen:
        print(f"NOTHING TO CARRY {ctx.version}")
    return EXIT_OK


# --------------------------------------------------------------------------- archive


_UNCHECKED_TASK_RE = re.compile(r"^- \[ \] T\d+\b", re.MULTILINE)


def _has_unaccepted_tasks(rctx: ck.RepoContext, record: dict | None, plan: cm.Plan) -> bool:
    """Require authenticated evidence for every unchecked task."""
    unchecked = [match.group(0).rsplit(" ", 1)[-1] for match in _UNCHECKED_TASK_RE.finditer(plan.text)]
    if not unchecked:
        return False
    if record is None or (len(unchecked) != 1 and plan.version != "v2.17.2"):
        return True
    try:
        projected = ck.project(record, plan.version)
        if projected is None:
            return True
        ctx = ck.Context(str(rctx.root / plan.rel), rctx.budget)
        if ctx.text != plan.text:
            return True
        if plan.version == "v2.17.2":
            return unchecked != sorted(cm.v217_hold_tasks(ck, ctx, projected))
        return not cm.t027_task_deferred(ck, ctx, projected, task_id=unchecked[0])
    except (ck.Malformed, cm.MinorMalformed, OSError, ValueError, AttributeError):
        return True
_UNCHECKED_CHECKLIST_RE = re.compile(r"^[ \t]*[-*+] \[ \](?:[ \t]|$)", re.MULTILINE)
_STATUS_RE = re.compile(r"^\*\*Status\*\*\s*:(.*)$", re.MULTILINE | re.IGNORECASE)
_ZERO_OPEN_RE = re.compile(r"^\*\*Open items\*\*\s*:\s*0\s*$", re.MULTILINE | re.IGNORECASE)
_PLAN_REL_RE = re.compile(r"^docs/(?:[^/]+/)*plans/[^/]+\.md\Z", re.ASCII)


def source_tree(rctx: ck.RepoContext, major: int, minor: int) -> str | None:
    """The one active tree of the minor, None when there is none; two is a refusal."""
    found = [t.format(M=major, m=minor) for t in cm.ACTIVE_TREES if (rctx.root / t.format(M=major, m=minor)).is_dir()]
    if len(found) > 1:
        raise Refused("multiple-active-trees", ", ".join(found))
    return found[0] if found else None


def register_refusals(
    rctx: ck.RepoContext, token: str, record: dict | None, tree: str,
) -> list[Refused]:
    """The known-gaps closure test of `/update release` step 2a2, with verified
    migrations counted as closed. Status and `**Open items**` are read from the file
    header only (before the first `## ` heading), so a line quoted further down never
    closes the register."""
    ledgers, unreadable = cm.load_ledgers(rctx.root)
    rel = f"{tree}/known-gaps.md"
    ledger = next((l for l in ledgers if l.rel == rel), None)
    if rel in unreadable:
        return [Refused("register-unreadable", rel)]
    if ledger is None:
        return [Refused("no-register", rel)]
    out = [Refused("register-unparsed", f"{rel} {problem}") for problem in ledger.problems]
    plan_run = (record or {}).get("schema") == ck.SCHEMA
    carry_pass = {}
    for item in ledger.items:
        if item.state == "open":
            out.append(Refused("open-gap", f"{token}#{item.gid}"))
        elif item.state == "migrated" and plan_run:
            # A one-plan run's migration (completion contract, "Single-plan carry and archive").
            if not cm.plan_migration_met(ledgers, ledger, item, proof_cache=rctx.migration_proof_lines):
                out.append(Refused("unverified-migration", f"{token}#{item.gid} migration-target-missing"))
        elif item.state == "migrated":
            status, reason = cm.verify_migration(rctx, record, token, ledgers, ledger, item, _carry_pass=carry_pass)
            if status != "met":
                out.append(Refused("unverified-migration", f"{token}#{item.gid} {reason}"))
    header = cm.ledger_header(ledger.text)
    if not _ZERO_OPEN_RE.search(header):
        out.append(Refused("open-items-not-zero", rel))
    statuses = [m.group(1).lower() for m in _STATUS_RE.finditer(header)]
    if not any(re.search(r"\b(?:finalized|closed)\b", s) for s in statuses):
        out.append(Refused("register-not-finalized", rel))
    if any("in-progress" in s or "in progress" in s or (re.search(r"\bopen\b", s) and "no open" not in s) for s in statuses):
        out.append(Refused("register-status-open", rel))
    if _UNCHECKED_CHECKLIST_RE.search(ledger.text):
        out.append(Refused("register-unchecked-box", rel))
    return out


def plan_refusals(rctx: ck.RepoContext, token: str, record: dict | None) -> list[Refused]:
    """Every plan of the minor is released (or superseded), has no unchecked task, and
    no queued plan sits outside the frozen members."""
    major, minor = cm.parse_minor(ck, token)
    try:
        plans = cm.scan_plans(rctx.root, major, minor)
    except cm.MinorMalformed as exc:
        return [Refused("plans-malformed", str(exc))]
    member_map = {str(m.get("version")): m for m in (cm.effective_members(ck, record) if record else []) if isinstance(m, dict)}
    members = set(member_map)
    repo = cm.hosting_repo(ck, rctx, (record or {}).get("repo"))
    out: list[Refused] = []
    for plan in plans:
        if _has_unaccepted_tasks(rctx, record, plan):
            out.append(Refused("unchecked-task", plan.version))
        if plan.status == "superseded":
            continue
        member = member_map.get(plan.version)
        if member and (member.get("approvals") or {}).get("conditional_outcome") is not None:
            state, _anchor = cm.completion_anchor(ck, rctx, record, member)
        else:
            state = cm.shipped(ck, rctx, repo, plan.version)
        if plan.status not in cm.DONE_STATUSES and plan.version not in members and state != "met":
            out.append(Refused("queued-plan-outside-members", plan.version))
        if state == "unmet":
            out.append(Refused("unreleased-member", plan.version))
        elif state != "met":
            out.append(Refused("cannot-verify-shipped", plan.version))
    return out


def branch_refusals(
    rctx: ck.RepoContext, token: str, record: dict | None, tree: str, closing: str, integration_branch: str,
    paths: list[str] | None = None,
) -> list[Refused]:
    """No live worktree on the minor's branches, and no unmerged remote branch touching its tree.

    With `paths` (a member archive, whose minor is still being worked on), live
    worktrees are expected, so their branches are checked like remote ones instead, and
    only a change to one of `paths` refuses.
    """
    major, minor = cm.parse_minor(ck, token)
    out: list[Refused] = []
    member_branches = cm.record_branches(record)
    prefix = f"feat/v{major}.{minor}."
    local: list[tuple[str, str]] = []
    rc, listing = _git(rctx, "worktree", "list", "--porcelain")
    if rc != 0:
        return [Refused("cannot-verify", "worktree list")]
    for block in listing.split("\n\n"):
        path = next((l[len("worktree "):] for l in block.splitlines() if l.startswith("worktree ")), None)
        branch = next((l[len("branch refs/heads/"):] for l in block.splitlines() if l.startswith("branch refs/heads/")), None)
        if path is None or branch is None or Path(path).resolve() == rctx.root:
            continue
        if paths is not None:
            local.append((rctx._git_out("rev-parse", f"refs/heads/{branch}"), f"refs/heads/{branch}"))
        elif branch.startswith(prefix) or branch in member_branches:
            out.append(Refused("live-worktree", branch))
    integration = cm._integration_ref(rctx, integration_branch)
    if integration is None:
        return out + [Refused("cannot-verify", f"integration branch {integration_branch}")]
    rc, heads = _git(rctx, "ls-remote", "--heads", "origin")
    if rc != 0:
        return out + [Refused("cannot-verify", "origin heads")]
    skip = {integration_branch, "main", "master", closing}
    for line in [*heads.splitlines(), *(f"{sha}\t{ref}" for sha, ref in local if sha)]:
        sha, _, ref = line.partition("\t")
        name = ref.removeprefix("refs/heads/")
        if not ref.startswith("refs/heads/") or name in skip:
            continue
        skip.add(name)  # a branch both pushed and checked out is judged once
        if _git(rctx, "cat-file", "-e", sha)[0] != 0:
            out.append(Refused("cannot-verify", f"branch {name} is not fetched"))
            continue
        if cm._merged(rctx, sha, integration):
            continue
        rc, changed = _git(rctx, "diff", "--name-only", f"{integration}...{sha}", "--", *(paths or [tree]))
        if rc != 0:
            out.append(Refused("cannot-verify", f"branch {name}"))
        elif changed.strip():
            out.append(Refused("unmerged-branch-touches-tree", name))
    return out


def tracked_under(rctx: ck.RepoContext, tree: str) -> list[str]:
    rc, out = _git(rctx, "ls-files", "-z", "--", tree)
    if rc != 0:
        raise Refused("cannot-verify", "tracked files")
    return [p for p in out.split("\0") if p]


def tree_refusals(rctx: ck.RepoContext, tree: str, dest: str, closing: str) -> list[Refused]:
    out: list[Refused] = []
    rc, status = _git(rctx, "status", "--porcelain")
    if rc != 0 or status.strip():
        out.append(Refused("dirty-worktree", "commit or stash first; rollback needs a clean tree"))
    branch = cm.current_branch(rctx)
    if branch != closing:
        out.append(Refused("not-on-closing-branch", branch or "detached"))
    for rel in tracked_under(rctx, tree):
        moved = dest + rel[len(tree):]
        if (rctx.root / moved).exists():
            out.append(Refused("archive-collision", moved))
            break
    return out


def bound_plan_refusals(rctx: ck.RepoContext, repairs: list[Repair], record: dict | None) -> list[Refused]:
    """A repair that rewrites a plan another live run froze by hash would make that run
    `record-tampered`; name those plans and refuse instead."""
    plans = {r.old_rel for r in repairs if _PLAN_REL_RE.match(r.old_rel)}
    if not plans:
        return []
    own_nonce = (record or {}).get("nonce")
    bound: set[str] = set()
    for path in ck.find_records_by_content(rctx.root, lambda r: True):
        other = ck.read_record(rctx, path)
        if other is None:
            bound.update(plans)  # an unreadable record could bind any of them
            continue
        if own_nonce and other.get("nonce") == own_nonce:
            continue
        if other.get("schema") == ck.SCHEMA:
            if other.get("plan") in plans and ck.record_live(rctx, path)[0]:
                bound.add(str(other.get("plan")))
        elif cm._minor_record_live(ck, other):
            for member in cm.effective_members(ck, other):
                if isinstance(member, dict) and member.get("plan_path") in plans:
                    bound.add(str(member.get("plan_path")))
                archived = member.get("archived") if isinstance(member, dict) else None
                if isinstance(archived, dict) and archived.get("plan_path") in plans:
                    bound.add(str(archived.get("plan_path")))  # a member archived on release
    return [Refused("plan-bound-by-another-run", rel) for rel in sorted(bound)]


def link_checker(root: Path, override: str | None) -> Path | None:
    """The docs-layout-refactor link checker: an installed copy first, then this repository's."""
    home = Path.home()
    candidates = [Path(override)] if override else []
    candidates += [
        home / ".claude" / "skills" / "docs-layout-refactor" / "scripts" / "link-baseline.py",
        home / ".agents" / "skills" / "docs-layout-refactor" / "scripts" / "link-baseline.py",
        home / ".codex" / "skills" / "docs-layout-refactor" / "scripts" / "link-baseline.py",
        Path(_SCRIPT_DIR) / "link-baseline.py",
        root / "catalog" / "skills" / "code-cleanup" / "docs-layout-refactor" / "scripts" / "link-baseline.py",
    ]
    return next((c for c in candidates if c.is_file()), None)


def _link_run(checker: Path, *args: str) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            [sys.executable, str(checker), *args], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=LINK_CHECK_TIMEOUT, env=ck._env(), check=False,
            **ck.NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return -1, ""
    return proc.returncode, proc.stdout


@dataclass
class Moves:
    pairs: list[tuple[str, str]] = field(default_factory=list)  # (from, to) in order
    attempted: list[tuple[str, str]] = field(default_factory=list)
    owned: dict[str, tuple[int, int, int, int, int]] = field(default_factory=dict)
    destinations: set[str] = field(default_factory=set)


def _owned_path(rctx: ck.RepoContext, rel: str) -> Path:
    path = rctx.root / rel
    if not path.resolve().is_relative_to(rctx.root.resolve()):
        raise RetainState("rollback-failed", "archive path ownership is uncertain; retain state")
    return path


def _identity(path: Path) -> tuple[int, int, int, int, int]:
    info = path.lstat()
    return (info.st_dev, info.st_ino, info.st_mode,
            0 if stat.S_ISDIR(info.st_mode) else info.st_size,
            0 if stat.S_ISDIR(info.st_mode) else info.st_mtime_ns)


def _move_snapshot(rctx: ck.RepoContext, rel: str) -> dict[str, tuple[int, int, int, int, int]]:
    path = _owned_path(rctx, rel)
    nodes = [path]
    if path.is_dir() and not path.is_symlink():
        for directory, dirs, files in os.walk(path, followlinks=False):
            nodes.extend(Path(directory) / name for name in [*dirs, *files])
    return {node.relative_to(rctx.root).as_posix(): _identity(_owned_path(rctx, node.relative_to(rctx.root).as_posix()))
            for node in nodes}


def _move_command(rctx: ck.RepoContext, pairs: list[tuple[str, str]]) -> list[str]:
    arguments = [pairs[0][0], pairs[0][1]] if len(pairs) == 1 else [
        *(src for src, _dst in pairs), posixpath.dirname(pairs[0][1]) + "/"]
    return [rctx.git, "-C", str(rctx.root), "mv", "--", *arguments]


def _move_batches(rctx: ck.RepoContext, pairs: list[tuple[str, str]]) -> Iterator[list[tuple[str, str]]]:
    groups: dict[tuple[str, str | None], list[tuple[str, str]]] = {}
    for src, dst in pairs:
        key = (posixpath.dirname(dst), None if posixpath.basename(src) == posixpath.basename(dst) else src)
        groups.setdefault(key, []).append((src, dst))
    for group in groups.values():
        batch: list[tuple[str, str]] = []
        for pair in group:
            candidate = [*batch, pair]
            units = len(subprocess.list2cmdline(_move_command(rctx, candidate)).encode("utf-16-le", errors="surrogatepass")) // 2 + 1
            if batch and (len(candidate) > MOVE_BATCH_FILES or units > MOVE_ARG_UNITS):
                yield batch
                batch = []
                candidate = [pair]
            units = len(subprocess.list2cmdline(_move_command(rctx, candidate)).encode("utf-16-le", errors="surrogatepass")) // 2 + 1
            if units > MOVE_ARG_UNITS:
                raise Refused("cannot-verify", "archive move command length")
            batch = candidate
        if batch:
            yield batch


def _move_batch(rctx: ck.RepoContext, pairs: list[tuple[str, str]], moves: Moves) -> None:
    snapshots = {}
    for src, dst in pairs:
        if os.path.lexists(_owned_path(rctx, dst)):
            raise RetainState("rollback-failed", "archive destination ownership is uncertain; retain state")
        snapshots[src] = _move_snapshot(rctx, src)
        if any(rel in moves.owned and moves.owned[rel] != identity for rel, identity in snapshots[src].items()):
            raise RetainState("rollback-failed", "archive source ownership is uncertain; retain state")
        _owned_path(rctx, dst).parent.mkdir(parents=True, exist_ok=True)
    moves.attempted.extend(pairs)

    def observe() -> list[str]:
        unmoved = []
        for src, dst in pairs:
            before, after = _owned_path(rctx, src), _owned_path(rctx, dst)
            source, destination = os.path.lexists(before), os.path.lexists(after)
            if source and not destination:
                if _move_snapshot(rctx, src) != snapshots[src]:
                    raise RetainState("rollback-failed", "archive source ownership is uncertain; retain state")
                unmoved.append(src)
                continue
            if source or not destination:
                raise RetainState("rollback-failed", "archive move ownership is uncertain; retain state")
            expected = {dst + rel[len(src):]: identity for rel, identity in snapshots[src].items()}
            if any(_identity(_owned_path(rctx, rel)) != identity for rel, identity in expected.items()):
                raise RetainState("rollback-failed", "archive destination ownership is uncertain; retain state")
            moves.pairs.append((src, dst))
            for rel in snapshots[src]:
                moves.owned.pop(rel, None)
            moves.owned.update(expected)
        return unmoved

    try:
        if len(pairs) == 1:
            successful = _git_mv(rctx, *pairs[0])
        else:
            command = _move_command(rctx, pairs)
            successful = _git(rctx, *command[3:])[0] == 0
    except RetainState:
        raise
    except BaseException:
        observe()
        raise
    unmoved = observe()
    if not successful or unmoved:
        raise Refused("locked-directory", unmoved[0] if unmoved else pairs[0][0])


def _git_mv(rctx: ck.RepoContext, src: str, dst: str) -> bool:
    (rctx.root / dst).parent.mkdir(parents=True, exist_ok=True)
    return _git(rctx, "mv", "--", src, dst)[0] == 0


def move_tree(rctx: ck.RepoContext, tree: str, dest: str, moves: Moves) -> None:
    """`git mv` the tree whole, or batch files into an existing archive directory."""
    move_prefixes(rctx, [(tree, dest)], moves)


def move_prefixes(rctx: ck.RepoContext, prefixes: list[tuple[str, str]], moves: Moves) -> None:
    """`git mv` each (old, new) prefix whole, or batch files into an existing destination.

    Every completed move is appended to `moves` as it happens, so a caller's rollback
    sees a partial move too. A failed `git mv` (a locked directory, antivirus,
    OneDrive) refuses with `locked-directory`.
    """
    for old, new in prefixes:
        if not (rctx.root / new).exists():
            pairs = [(old, new)]
        else:
            pairs = [(rel, new + rel[len(old):]) for rel in tracked_under(rctx, old)]
        for batch in _move_batches(rctx, pairs):
            _move_batch(rctx, batch, moves)
        # A file-by-file move leaves the emptied directories behind; drop only empty ones.
        for dirpath, _dirs, _files in sorted(os.walk(rctx.root / old), key=lambda w: -len(w[0])):
            try:
                Path(dirpath).rmdir()
            except OSError:
                pass  # not empty (an ignored file stays where it was)


def _preflight_undo(rctx: ck.RepoContext, moves: Moves, committed: bool) -> None:
    try:
        current_owned = {}
        for src, _dst in moves.pairs:
            if os.path.lexists(_owned_path(rctx, src)):
                raise OSError("occupied original")
        for dst in moves.destinations - moves.owned.keys():
            if os.path.lexists(_owned_path(rctx, dst)):
                raise OSError("occupied unattempted destination")
        for rel, expected in moves.owned.items():
            current = _identity(_owned_path(rctx, rel))
            matches = current[:3] == expected[:3] if committed else current == expected
            if not matches:
                raise OSError("unfamiliar replacement")
            current_owned[rel] = current
        for _src, dst in moves.pairs:
            path = _owned_path(rctx, dst)
            if path.is_dir() and not path.is_symlink():
                actual = _move_snapshot(rctx, dst)
                expected_paths = {p for p in moves.owned if p == dst or p.startswith(dst + "/")}
                if set(actual) != expected_paths:
                    raise OSError("unfamiliar directory content")
        moves.owned.update(current_owned)
    except OSError as exc:
        raise RetainState("rollback-failed", "archive file ownership is uncertain; retain state") from exc


def _rename_no_replace(source: Path, destination: Path) -> None:
    """Atomically refuse an occupied recovery target, including on POSIX hosts."""
    if sys.platform == "win32":
        source.rename(destination)
        return
    native = ctypes.CDLL(None, use_errno=True)
    try:
        if sys.platform.startswith("linux"):
            rename = native.renameat2
            rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
            arguments = (-100, os.fsencode(source), -100, os.fsencode(destination), 1)  # RENAME_NOREPLACE
        elif sys.platform == "darwin":
            rename = native.renamex_np
            rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
            arguments = (os.fsencode(source), os.fsencode(destination), 4)  # RENAME_EXCL
        else:
            raise AttributeError("exclusive rename unavailable")
    except AttributeError as exc:
        raise OSError(errno.ENOSYS, "exclusive recovery rename is unavailable") from exc
    rename.restype = ctypes.c_int
    if rename(*arguments) != 0:
        error = ctypes.get_errno() or errno.EIO
        raise OSError(error, os.strerror(error), str(source), None, str(destination))


def undo_moves(rctx: ck.RepoContext, moves: Moves) -> bool:
    for src, dst in reversed(moves.pairs):
        try:
            source, destination = _owned_path(rctx, src), _owned_path(rctx, dst)
            if os.path.lexists(source):
                return False
            expected = {p: identity for p, identity in moves.owned.items() if p == dst or p.startswith(dst + "/")}
            if _move_snapshot(rctx, dst) != expected:
                return False
            source.parent.mkdir(parents=True, exist_ok=True)
            _rename_no_replace(destination, source)
        except OSError:
            return False
    return True


def _rename_rows(rctx: ck.RepoContext) -> str:
    rc, out = _git(rctx, "diff", "--cached", "--name-status", "-M", "HEAD")
    if rc != 0:
        raise Refused("cannot-verify", "rename map")
    return "\n".join(l for l in out.splitlines() if l.startswith("R")) + "\n"


def _restore_exact(rctx: ck.RepoContext, pre: str, paths: list[str], *, index_only: bool = False) -> bool:
    """Restore the scoped index, with content recovery only after a committed mismatch.

    The paths travel through a NUL-separated pathspec file, so no argv limit applies.
    """
    if index_only:
        with tempfile.TemporaryDirectory(prefix="minor-close-undo-") as scratch:
            spec = Path(scratch) / "index.pathspec"
            spec.write_bytes(b"\0".join((":(literal)" + p).encode("utf-8") for p in paths))
            return _git(rctx, "reset", "-q", pre, f"--pathspec-from-file={spec}", "--pathspec-file-nul")[0] == 0
    rc, listing = _git(rctx, "ls-tree", "-r", "--name-only", "-z", pre)
    if rc != 0:
        return False
    held = {p for p in listing.split("\0") if p}
    ok = True
    with tempfile.TemporaryDirectory(prefix="minor-close-undo-") as scratch:
        for name, group, args in (("checkout", [p for p in paths if p in held], ["checkout", "-q", pre]),
                                  ("rm", [p for p in paths if p not in held], ["rm", "-q", "-f", "--ignore-unmatch"])):
            if not group:
                continue
            spec = Path(scratch) / f"{name}.pathspec"
            spec.write_bytes(b"\0".join((":(literal)" + p).encode("utf-8") for p in group))
            ok = _git(rctx, *args, f"--pathspec-from-file={spec}", "--pathspec-file-nul")[0] == 0 and ok
    return ok


def _restore(rctx: ck.RepoContext, written: list[Repair], moves: Moves, staged: bool) -> bool:
    """Put every written file back and undo the moves; False when anything failed.

    Only files actually written are restored. Stop at the first failed compensation
    so later recovery cannot overwrite a state whose ownership is uncertain.
    """
    for repair in reversed(written):
        try:
            _write_atomic(rctx.root / repair.new_rel, repair.original)
            moves.owned[repair.new_rel] = _identity(rctx.root / repair.new_rel)
        except OSError:
            return False
    return undo_moves(rctx, moves)


def refreeze(rctx: ck.RepoContext, record: dict, record_path: Path, token: str) -> None:
    """Re-freeze each member's `plan_path` and `plan_sha256` at its archived path and re-sign.

    The record was verified before the move, so every member hashed to its frozen
    value then; the new values bind only the link and path repairs of this commit.
    Before they are overwritten, the original path and hash are kept as
    `archived.from` and `archived.original_sha256` (unless a member archive already
    recorded them), so the original plan text stays recoverable from git, and the
    archive commit is kept as `archived.close_commit`, which a task line re-pointed at
    the archive must never count as its own work.
    """
    major, minor = cm.parse_minor(ck, token)
    by_version = {p.version: p for p in cm.scan_plans(rctx.root, major, minor)}
    head = rctx._git_out("rev-parse", "HEAD")
    for member in cm.effective_members(ck, record):
        plan = by_version.get(str(member.get("version")))
        if plan is not None:
            archived = member.get("archived") if isinstance(member.get("archived"), dict) else {}
            archived.setdefault("from", member.get("plan_path"))
            archived.setdefault("original_sha256", member.get("plan_sha256"))
            archived["close_commit"] = head
            member["archived"] = archived
            member["plan_path"] = plan.rel
            member["plan_sha256"] = ck.plan_hash_text(plan.text)
            receipt = (member.get("approvals") or {}).get("conditional_outcome")
            if receipt is not None:
                ck.conditional_rebind(receipt, plan.rel, plan.text)
    record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"", minor_protocol=1, execution_protocol=1)
    ck._write_record(record_path, record)


def refreeze_plan(ctx: ck.Context, record: dict, record_path: Path, tree: str, dest: str) -> str:
    """Re-point a one-plan run record at its archived plan: new path, hash, signature, and key."""
    new_rel = dest + ctx.rel[len(tree):] if ctx.rel.startswith(tree + "/") else ctx.rel
    text = (ctx.root / new_rel).read_text(encoding="utf-8")
    record["plan"] = new_rel
    record["plan_sha256"] = ck.plan_hash_text(text)
    record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
    new_path = ck.plan_record_paths(ctx.root, ctx.key_repo, ctx.remote_url, new_rel)[0]
    ck._write_record(new_path, record)
    if record_path.resolve() != new_path.resolve():
        record_path.unlink(missing_ok=True)
    return new_rel


def remove_empty_dirs(root: Path) -> list[str]:
    """Remove every empty directory under docs/releases/, deepest first; return them."""
    base = root / "docs" / "releases"
    removed: list[str] = []
    if not base.is_dir():
        return removed
    for path in sorted(base.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()
            removed.append(path.relative_to(root).as_posix())
    return removed


def _authority(record: dict | None, confirmed: bool) -> str:
    """`record` under the record's `archive-minor`; `confirmed` only when there is no record.

    A verified record that lacks `archive-minor` is the user's answer for this minor,
    so `--confirmed` cannot override it (and the re-freeze a record needs would
    otherwise be skipped, leaving it tampered).
    """
    classes = ((record or {}).get("approvals") or {}).get("classes") or []
    if any(isinstance(c, dict) and c.get("class") == "archive-minor" for c in classes):
        return "record"
    if record is not None:
        raise Refused("approval-not-covered", "the minor record does not carry archive-minor")
    if confirmed:
        return "confirmed"
    raise Refused("approval-not-covered", "no archive-minor approval; confirm through docs-layout-refactor")


def _apply_archive(
    rctx: ck.RepoContext, token: str, tree: str, dest: str, files: list[str], checker: Path,
    prepared: tuple[str, list[Repair]] | None = None,
) -> list[Repair]:
    """Move, repair, prove, and commit; recover verified failures and retain uncertain state."""
    return _apply_moves(rctx, [(tree, dest)], files, checker,
                        f"docs(archives): archive closed minor {token}", own_archive=dest, prepared=prepared)


def _apply_moves(
    rctx: ck.RepoContext, prefixes: list[tuple[str, str]], files: list[str], checker: Path, message: str,
    own_archive: str | None = None, seal: Callable[[list[Repair]], Callable[[], bool]] | None = None,
    verify: Callable[[str], str] | None = None,
    prepared: tuple[str, list[Repair]] | None = None,
) -> list[Repair]:
    """Move, repair, prove, and commit once; recover only while writer and file ownership are verified.

    `seal`, when given, runs after the link proof and before the commit with the
    written repairs, and returns the undo a rollback calls; a member archive signs the
    record there, so a rollback never leaves the record naming a move that did not land.
    `verify`, when given, judges the new commit right after it is made (a member archive
    checks it carries exactly the signed archive, on the expected parent) and answers
    `verified`, `mismatch`, or `unknown`. A mismatch, such as a commit a hook or another
    process changed, is undone (soft reset, the tree restored byte for byte, the identity
    removed) and refused with `archive-commit-unverified`. When git cannot answer, the
    commit and the identity are kept and the refusal is `cannot-verify`: that is the
    crash-after-commit state the checker already reads correctly, and undoing a commit
    that may be right is worse than reporting it.
    `prepared` reuses the caller's checked preview at its HEAD. Fresh HEAD, status,
    file identities, and raw repair bytes are verified before any archive mutation.
    """

    def moved(rel: str) -> str:
        return map_moves(rel, prefixes)

    moves = Moves()
    written: list[Repair] = []
    staged = committed = False
    unseal: Callable[[], bool] | None = None
    pre = prepared[0] if prepared is not None else rctx._git_out("rev-parse", "HEAD")
    if not pre:
        raise Refused("cannot-verify", "archive preview HEAD")
    exact = sorted({rel for rel in files if moved(rel) != rel})  # every moved file, restored byte for byte
    repairs = prepared[1] if prepared is not None else plan_moves_repairs(
        rctx.root, [(rel, rel, moved(rel)) for rel in files], prefixes, own_archive)
    current_head = rctx._git_out("rev-parse", "HEAD")
    if not current_head:
        raise Refused("cannot-verify", "archive preview HEAD")
    if current_head != pre:
        raise Refused("source-changed", "archive preview HEAD")
    rc, status = _git(rctx, "status", "--porcelain")
    if rc != 0:
        raise Refused("cannot-verify", "clean archive worktree")
    if status.strip():
        raise Refused("dirty-worktree", "commit or stash first; rollback needs a clean tree")
    try:
        moves.owned = {rel: _identity(_owned_path(rctx, rel)) for rel in {*exact, *(r.old_rel for r in repairs)}}
        for repair in repairs:
            path = _owned_path(rctx, repair.old_rel)
            if (path.read_bytes() != repair.original.encode("utf-8")
                    or _identity(path) != moves.owned[repair.old_rel]):
                raise Refused("source-changed", repair.old_rel)
    except OSError as exc:
        raise Refused("cannot-verify", "archive preview files") from exc
    moves.destinations = {moved(rel) for rel in exact}

    def undo() -> bool:
        spent, rctx.budget = rctx.budget, ck.Budget(ROLLBACK_SECONDS)
        try:
            _preflight_undo(rctx, moves, committed)
            ok = True
            bad = rctx._git_out("rev-parse", "HEAD") if committed else ""
            if not _restore(rctx, written, moves, staged):
                return False
            if committed:
                ok = _git(rctx, "reset", "-q", "--soft", pre)[0] == 0
            unsealed = unseal() if unseal is not None else True
            ok = ok and unsealed
            if moves.pairs or committed:
                paths = {*exact, *(moved(rel) for rel in exact),
                         *(r.old_rel for r in written), *(r.new_rel for r in written)}
                if bad and bad != pre:
                    rc, out = _git(rctx, "diff", "--name-only", "-z", pre, bad)
                    ok = rc == 0 and ok
                    paths |= {p for p in out.split("\0") if p}
                ok = _restore_exact(rctx, pre, sorted(paths), index_only=not committed) and ok
            rc, status = _git(rctx, "status", "--porcelain")
            return ok and rc == 0 and not status.strip()
        finally:
            rctx.budget = spent

    with tempfile.TemporaryDirectory(prefix="minor-close-") as scratch:
        before = Path(scratch) / "before.ndjson"
        after = Path(scratch) / "after.ndjson"
        rename_map = Path(scratch) / "rename-map.tsv"
        if _link_run(checker, "baseline", "--root", str(rctx.root), "--out", str(before))[0] != 0:
            raise Refused("link-check-failed", "baseline before the move")
        rc, current = _git(rctx, "ls-files", "-z")
        if rc != 0:
            raise Refused("cannot-verify", "tracked files before the move")
        refusals = reference_preflight(rctx, [rel for rel in current.split("\0") if rel], prefixes)
        if refusals:
            raise refusals[0]
        try:
            move_prefixes(rctx, prefixes, moves)
            rc, listing = _git(rctx, "ls-files", "-z")
            if rc != 0:
                raise Refused("cannot-verify", "tracked files after the move")
            now = [p for p in listing.split("\0") if p]
            if set(now) != {moved(rel) for rel in files}:
                raise RetainState("rollback-failed", "archive index ownership is uncertain; retain state")
            for repair in repairs:
                path = _owned_path(rctx, repair.new_rel)
                identity = _identity(path)
                if ((repair.new_rel in moves.owned and moves.owned[repair.new_rel] != identity)
                        or path.read_bytes() != repair.original.encode("utf-8")):
                    raise RetainState("rollback-failed", "archive repair ownership is uncertain; retain state")
                _write_atomic(rctx.root / repair.new_rel, repair.repaired)
                written.append(repair)
                moves.owned[repair.new_rel] = _identity(path)
            rename_map.write_text(_rename_rows(rctx), encoding="utf-8")
            if _link_run(checker, "baseline", "--root", str(rctx.root), "--out", str(after))[0] != 0:
                raise Refused("link-check-failed", "baseline after the move")
            rc, report = _link_run(checker, "diff", "--before", str(before), "--after", str(after),
                                   "--rename-map", str(rename_map))
            try:
                broken = int(json.loads(report)["totals"]["newly_broken"])
            except (ValueError, KeyError, TypeError):
                raise Refused("link-check-failed", "unreadable report") from None
            if rc != 0 or broken:
                raise Refused("link-check-failed", f"{broken} newly broken")
            if written:
                staged = True
                if _git(rctx, "add", "--", *[":(literal)" + r.new_rel for r in written])[0] != 0:
                    raise Refused("commit-failed", "stage repairs")
            if seal is not None:
                unseal = seal(written)
            if _git(rctx, "commit", "-q", "-m", message)[0] != 0:
                raise Refused("commit-failed", "git commit")
            committed = True
            if verify is not None:
                rc, out = _git(rctx, "rev-parse", "HEAD", "HEAD^")
                heads = out.split() if rc == 0 else []
                verdict = "unknown" if len(heads) != 2 else "mismatch" if heads[1] != pre else verify(heads[0])
                if verdict == "unknown":
                    raise KeepCommit("cannot-verify", "the archive commit was made but could not be read back; re-run")
                if verdict != "verified":
                    raise Refused("archive-commit-unverified", "the commit does not carry exactly the signed archive")
        except (KeepCommit, RetainState):
            raise
        except Refused:
            if not undo():
                raise Refused("rollback-failed", "restore the tree with git mv before anything else") from None
            raise
        except BaseException as exc:
            # Anything else (a PermissionError mid-write, an interrupt) must not leave the
            # tree half moved: restore, then report it as a refusal the caller can act on.
            if not undo():
                raise Refused("rollback-failed", "restore the tree with git mv before anything else") from exc
            raise Refused("rolled-back", type(exc).__name__) from exc
    return written



def _archive_minor_guard(function):
    """Reject stale archive authority before the existing move/commit transaction."""
    from functools import wraps
    @wraps(function)
    def wrapped(args):
        if args.plan or not args.apply:
            return function(args)
        rctx = _context(args)
        record, _path = _record(rctx, args.minor, args.session)
        if record is None:
            return function(args)  # Existing explicit no-record archive semantics remain unchanged.
        with ck.minor_transaction(record):
            return function(args)
    return wrapped


@_archive_minor_guard
def cmd_archive(args: argparse.Namespace) -> int:
    rctx = _context(args)
    token = args.minor
    major, minor = cm.parse_minor(ck, token)
    dest = cm.ARCHIVE_TREE.format(M=major, m=minor)
    closing = args.closing_branch or f"chore/close-{token}"
    plan_ctx: ck.Context | None = None
    if args.plan:
        # A one-plan run archives its minor only as its last plan, on its own record.
        plan_ctx, record = _plan_record(args.plan, args.session)
        record_path = plan_ctx.record_path()
        if "v{}.{}".format(*cm.minor_of(plan_ctx.version)) != token:
            raise Refused("out-of-scope", f"{plan_ctx.version} is not in {token}")
        if not _last_plan(plan_ctx, record):
            raise Refused("not-last-plan", plan_ctx.version)
    else:
        record, record_path = _record(rctx, token, args.session)
    tree = source_tree(rctx, major, minor)
    if tree is None:
        if (rctx.root / dest).is_dir():
            print(f"ALREADY ARCHIVED {token} {dest}")
            return EXIT_OK
        raise Refused("no-tree", token)
    authority = _authority(record, args.confirmed) if args.apply else "dry-run"
    rc, listing = _git(rctx, "ls-files", "-z")
    if rc != 0:
        raise Refused("cannot-verify", "tracked files")
    files = [p for p in listing.split("\0") if p]

    def moved(rel: str) -> str:
        return dest + rel[len(tree):] if rel == tree or rel.startswith(tree + "/") else rel

    references = reference_preflight(rctx, files, [(tree, dest)])
    if references:
        for refusal in references:
            print(refusal.line())
        return EXIT_REFUSED
    preview_head = rctx._git_out("rev-parse", "HEAD")
    mapped_files = [(rel, rel, moved(rel)) for rel in files]
    preview = plan_repairs(rctx.root, mapped_files, tree, dest, own_archive=dest)
    residual = residual_references(rctx.root, mapped_files, preview, tree)
    for rel, count in residual.items():
        print(f"notice: residual-reference {rel} count={count} (preserved)", file=sys.stderr)
    refusals = [
        *register_refusals(rctx, token, record, tree),
        *plan_refusals(rctx, token, record),
        *branch_refusals(rctx, token, record, tree, closing, args.integration_branch),
        *tree_refusals(rctx, tree, dest, closing),
        *bound_plan_refusals(rctx, preview, record),
    ]
    checker = link_checker(rctx.root, args.link_checker)
    if checker is None:
        refusals.append(Refused("link-checker-unavailable", "docs-layout-refactor scripts/link-baseline.py"))
    summary = (f"links={sum(r.links for r in preview)} mentions={sum(r.mentions for r in preview)} "
               f"files={len(preview)} residual_references={sum(residual.values())}")
    if refusals:
        for refusal in refusals:
            print(refusal.line())
        return EXIT_REFUSED
    if not args.apply:
        print(f"WOULD ARCHIVE {token} {tree} -> {dest} {summary}")
        return EXIT_OK
    assert checker is not None
    _apply_archive(rctx, token, tree, dest, files, checker, prepared=(preview_head, preview))
    head = rctx._git_out("rev-parse", "--short", "HEAD")
    emptied = remove_empty_dirs(rctx.root)
    if authority == "record" and record is not None and plan_ctx is not None:
        new_rel = refreeze_plan(plan_ctx, record, record_path, tree, dest)
        print(f"RE-POINTED run record -> {new_rel}")
    elif authority == "record" and record is not None:
        refreeze(rctx, record, record_path, token)
    for rel in emptied:
        print(f"REMOVED empty {rel}")
    print(f"ARCHIVED {token} {tree} -> {dest} commit={head} {summary} newly_broken=0")
    return EXIT_OK


# --------------------------------------------------------------------------- member archive
#
# One released member's own records move to the archive before the minor closes. The
# ownership rule, the refusals, and the signed `archived` identity are owned by the
# completion contract ("Member archive"); the procedure by the implement-phase runbook
# ("Minor driver") and `/update` ("Release scope: member archive").

_ARCHIVE_BRANCH_RE = re.compile(r"^chore/archive-(v\d+\.\d+\.\d+(?:-v\d+\.\d+\.\d+)*)\Z", re.ASCII)
ATTR_BATCH = 100


def _released_refusals(rctx: ck.RepoContext, record: dict, member: dict) -> list[Refused]:
    """The member's release predicates, and its release on the live integration branch."""
    version = str(member["version"])
    repo = str(record.get("repo") or "")
    tag = str(member.get("tag") or version)
    target = cm._target(record)
    checks = (
        ("integration.merged", ck._pr_merged(rctx, repo, str(member.get("source_branch") or ""))),
        ("release.tag", ck._tag_status(rctx, tag)),
        ("release.github", ck._release_status(rctx, repo, tag)),
        ("release.main", ck._main_contains(rctx, tag)),
        ("back-merge", cm.back_merged(rctx, target)),
        ("tag-on-integration", cm._tag_in(rctx, tag, f"refs/remotes/origin/{target}")),
    )
    return [Refused("cannot-verify" if status == "cannot-verify" else "member-not-released", f"{version}:{pid}")
            for pid, status in checks if status != "met"]


def _member_incomplete_refusals(
    rctx: ck.RepoContext, record: dict, member: dict, plan: cm.Plan,
) -> list[Refused]:
    """The member is complete: no unchecked task, and every member line met (the member-start filter).

    Checked before anything moves, because the archive rewrites task-line paths and its
    own commit creates them, which must never stand in for unfinished work.
    """
    version = str(member["version"])
    if _has_unaccepted_tasks(rctx, record, plan):
        return [Refused("member-incomplete", f"{version}:unchecked-task")]
    result = cm.evaluate_member(ck, rctx, record, member, plan, [])
    if result.exhausted or not result.lines:
        return [Refused("cannot-verify", f"{version}:member")]
    return [Refused("cannot-verify" if status == "cannot-verify" else "member-incomplete", f"{version}:{pid}")
            for pid, status in result.lines
            if not pid.startswith(("cleanup.", "archive.")) and status not in cm._MET]


def _archive_branch_refusals(rctx: ck.RepoContext, record: dict, version: str) -> list[Refused]:
    """The checkout must be `chore/archive-<member>[-<member>...]` naming only members, this one
    included, and carry nothing beyond the live integration tip except verified member-archive
    commits, so the push, pull request, and merge this approval covers carry only archive content."""
    branch = cm.current_branch(rctx)
    found = _ARCHIVE_BRANCH_RE.match(branch or "")
    named = found.group(1).split("-") if found else []
    members = {str(m.get("version")) for m in cm.effective_members(ck, record) if isinstance(m, dict)}
    if version not in named or not set(named) <= members:
        return [Refused("not-on-archive-branch", branch or "detached")]
    target = cm._target(record)
    tip = cm._ls_remote_tip(rctx, target)
    local = rctx._git_out("rev-parse", "--verify", "-q", f"refs/remotes/origin/{target}")
    if not tip or local != tip:
        return [Refused("cannot-verify", f"origin/{target} is not fetched")]
    if cm._ancestor(rctx, tip, "HEAD") != "met":
        return [Refused("branch-not-on-integration-tip", branch)]
    commits = cm.commit_changes(rctx, f"{tip}..HEAD")
    if commits is None:
        return [Refused("cannot-verify", "archive branch history")]
    archives = cm.signed_archives(record)
    stray = [sha for sha, parents, _changed in commits if not cm.is_archive_commit(rctx, sha, parents, archives)]
    return [Refused("branch-not-archive-only", stray[0][:12])] if stray else []


def _member_tree_refusals(
    rctx: ck.RepoContext, member: dict, prefixes: list[tuple[str, str]],
) -> list[Refused]:
    """A clean checkout (rollback needs it), no edit under a moved prefix in the member's own worktree, no collision."""
    out: list[Refused] = []
    rc, status = _git(rctx, "status", "--porcelain")
    if rc != 0 or status.strip():
        out.append(Refused("dirty-worktree", "commit or stash first; rollback needs a clean tree"))
    worktrees: set[str] = set()
    implementation = member.get("implementation")
    if isinstance(implementation, dict) and isinstance(implementation.get("worktree"), str):
        worktrees.add(implementation["worktree"])
    rc, listing = _git(rctx, "worktree", "list", "--porcelain")
    if rc != 0:
        return out + [Refused("cannot-verify", "worktree list")]
    for block in listing.split("\n\n"):
        path = next((l[len("worktree "):] for l in block.splitlines() if l.startswith("worktree ")), None)
        branch = next((l[len("branch refs/heads/"):] for l in block.splitlines() if l.startswith("branch refs/heads/")), None)
        if path and branch == member.get("source_branch"):
            worktrees.add(path)
    olds = [old for old, _new in prefixes]
    for path in sorted(worktrees):
        root = Path(path)
        if not root.is_dir() or root.resolve() == rctx.root:
            continue
        rc, changed = rctx.run([rctx.git, "-C", str(root), "status", "--porcelain", "--untracked-files=all", "--", *olds])
        if rc != 0:
            out.append(Refused("cannot-verify", f"worktree of {member['version']}"))
        elif changed.strip():
            out.append(Refused("member-worktree-dirty", str(member["version"])))
    for old, new in prefixes:
        hit = next((new + rel[len(old):] for rel in tracked_under(rctx, old)
                    if (rctx.root / (new + rel[len(old):])).exists()), None)
        if hit is not None:
            out.append(Refused("archive-collision", hit))
            break
    return out


def _attributes(rctx: ck.RepoContext, paths: list[str]) -> dict[str, list[tuple[str, str]]] | None:
    """`git check-attr -a` per path (attribute, value), or None when git cannot answer."""
    found: dict[str, list[tuple[str, str]]] = {p: [] for p in paths}
    for start in range(0, len(paths), ATTR_BATCH):
        rc, out = _git(rctx, "check-attr", "-a", "-z", "--", *paths[start:start + ATTR_BATCH])
        if rc != 0:
            return None
        fields = out.split("\0")
        for index in range(0, len(fields) - 2, 3):
            found.setdefault(fields[index], []).append((fields[index + 1], fields[index + 2]))
    return found


def _attribute_refusals(rctx: ck.RepoContext, pairs: list[tuple[str, str]]) -> list[Refused]:
    """A move that changes a file's git attributes (eol, filter, diff) would change its bytes; refuse it."""
    attributes = _attributes(rctx, sorted({p for pair in pairs for p in pair}))
    if attributes is None:
        return [Refused("cannot-verify", "git attributes")]
    for old, new in pairs:
        if sorted(attributes.get(old, [])) != sorted(attributes.get(new, [])):
            return [Refused("attributes-differ", old)]
    return []


def _cross_reference_refusals(
    repairs: list[Repair], record: dict, version: str, by_version: dict[str, cm.Plan],
) -> list[Refused]:
    """A repair that rewrites another member's frozen plan would make the record tampered; refuse instead."""
    others = {by_version[str(m.get("version"))].rel for m in cm.effective_members(ck, record)
              if isinstance(m, dict) and m.get("version") != version and str(m.get("version")) in by_version}
    return [Refused("member-plan-cross-reference", rel) for rel in sorted({r.old_rel for r in repairs} & others)]


def _remove_empty_parents(rctx: ck.RepoContext, prefixes: list[tuple[str, str]], tree: str) -> list[str]:
    """Remove the folders a member archive emptied inside the active tree, deepest first."""
    removed: list[str] = []
    for old, _new in prefixes:
        parent = posixpath.dirname(old)
        while parent.startswith(tree + "/"):
            path = rctx.root / parent
            if not path.is_dir() or any(path.iterdir()):
                break
            path.rmdir()
            removed.append(parent)
            parent = posixpath.dirname(parent)
    return sorted(set(removed))


def _staged_blobs(rctx: ck.RepoContext, paths: list[str]) -> dict[str, str]:
    """The blob id staged at each path (`git ls-files -s`); refuses when one is missing."""
    blobs: dict[str, str] = {}
    for start in range(0, len(paths), ATTR_BATCH):
        rc, out = _git(rctx, "ls-files", "-s", "-z", "--", *paths[start:start + ATTR_BATCH])
        if rc != 0:
            raise Refused("cannot-verify", "staged blob ids")
        for entry in (e for e in out.split("\0") if e):
            meta, _, path = entry.partition("\t")
            parts = meta.split()
            if len(parts) == 3 and parts[2] == "0":
                blobs[path] = parts[1]
    missing = [p for p in paths if p not in blobs]
    if missing:
        raise Refused("cannot-verify", f"no staged blob for {missing[0]}")
    return blobs


def _sign_member(rctx: ck.RepoContext, record: dict, record_path: Path) -> None:
    # `members` is signed, so the archived identity is a signed update, never an unsigned edit.
    record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"", minor_protocol=1, execution_protocol=1)
    ck._write_record(record_path, record)


def cmd_archive_member(args: argparse.Namespace) -> int:
    rctx = _context(args)
    token, version = args.minor, args.member
    major, minor = cm.parse_minor(ck, token)
    if not cm.PLAN_TOKEN_RE.match(version or "") or cm.minor_of(version) != (major, minor):
        raise ck.Malformed("--member must name a plan version of --minor, such as v0.5.2")
    record, record_path = _record(rctx, token, args.session)
    if record is None:
        raise Refused("approval-not-covered", f"no live minor record for {token} in this session")
    if not args.apply:
        return _archive_member(rctx, args, token, version, record, record_path)
    with ck.minor_transaction(record):
        return _archive_member(rctx, args, token, version, record, record_path)


def _archive_member(
    rctx: ck.RepoContext, args: argparse.Namespace, token: str, version: str, record: dict, record_path: Path,
) -> int:
    """Every refusal, then the move, repair, proof, signed identity, and one commit."""
    members = cm.ordered_members(record)
    member = next((m for m in members if m.get("version") == version), None)
    if member is None:
        raise Refused("not-a-member", version)
    classes = {item.get("class") for item in cm.member_classes(record, member)}
    if "archive-member" not in classes or "archive-minor" not in cm._classes(record):
        approval_subject = "member" if any(member is added for added in record.get("minor_amendment_members", [])) else "minor record"
        raise Refused("approval-not-covered", f"the {approval_subject} does not carry archive-member")
    if members[-1] is member:
        raise Refused("use-minor-close", version)
    major, minor = cm.parse_minor(ck, token)
    dest = cm.ARCHIVE_TREE.format(M=major, m=minor)
    by_version = {p.version: p for p in cm.scan_plans(rctx.root, major, minor)}
    plan = by_version.get(version)
    if plan is None:
        raise Refused("plan-missing", version)
    tree = source_tree(rctx, major, minor)
    rc, listing = _git(rctx, "ls-files", "-z")
    if rc != 0:
        raise Refused("cannot-verify", "tracked files")
    files = [p for p in listing.split("\0") if p]
    prefixes = cm.member_moves(version, tree, files, member.get("plan_path")) if tree else []
    archived = member.get("archived")
    if not prefixes:
        if isinstance(archived, dict) and plan.rel == archived.get("plan_path") and cm.member_identity_ok(ck, member, plan):
            print(f"ALREADY ARCHIVED MEMBER {version} {plan.rel}")
            return EXIT_OK
        raise Refused("no-tree" if tree is None else "nothing-to-archive", version)
    assert tree is not None
    if map_moves(plan.rel, prefixes) == plan.rel:
        raise Refused("plan-not-member-owned", plan.rel)
    pairs = [(rel, map_moves(rel, prefixes)) for rel in files if map_moves(rel, prefixes) != rel]
    references = reference_preflight(rctx, files, prefixes)
    if references:
        for refusal in references:
            print(refusal.line())
        return EXIT_REFUSED
    preview_head = rctx._git_out("rev-parse", "HEAD")
    preview = plan_moves_repairs(rctx.root, [(rel, rel, map_moves(rel, prefixes)) for rel in files], prefixes)
    touched = sorted({old for old, _new in prefixes} | {r.old_rel for r in preview})
    refusals = [
        *_released_refusals(rctx, record, member),
        *_member_incomplete_refusals(rctx, record, member, plan),
        *_archive_branch_refusals(rctx, record, version),
        *branch_refusals(rctx, token, record, tree, cm.current_branch(rctx), cm._target(record), paths=touched),
        *_member_tree_refusals(rctx, member, prefixes),
        *_attribute_refusals(rctx, pairs),
        *_cross_reference_refusals(preview, record, version, by_version),
        *bound_plan_refusals(rctx, preview, record),
    ]
    checker = link_checker(rctx.root, args.link_checker)
    if checker is None:
        refusals.append(Refused("link-checker-unavailable", "docs-layout-refactor scripts/link-baseline.py"))
    summary = (f"links={sum(r.links for r in preview)} mentions={sum(r.mentions for r in preview)} "
               f"files={len(preview)}")
    if refusals:
        for refusal in refusals:
            print(refusal.line())
        return EXIT_REFUSED
    if not args.apply:
        for old, new in prefixes:
            print(f"WOULD MOVE {old} -> {new}")
        print(f"WOULD ARCHIVE MEMBER {version} {tree} -> {dest} prefixes={len(prefixes)} {summary}")
        return EXIT_OK
    assert checker is not None
    absent = object()
    previous = member.get("archived", absent)

    def seal(written: list[Repair]) -> Callable[[], bool]:
        new_plan = map_moves(plan.rel, prefixes)
        text = (rctx.root / new_plan).read_text(encoding="utf-8")
        moved = {*pairs, *((r.old_rel, r.new_rel) for r in written)}
        # Each pair signs the blob id staged at its new path, so only a commit carrying
        # exactly this content is ever recognized as this archive (contract, "Member archive").
        blobs = _staged_blobs(rctx, sorted({new for _old, new in moved}))
        member["archived"] = {
            "plan_path": new_plan,
            "plan_sha256": ck.plan_hash_text(text),
            "from": member.get("plan_path"),
            "original_sha256": member.get("plan_sha256"),
            "moved": sorted([old, new, blobs[new]] for old, new in moved),
            "at": ck._now(),
        }
        _sign_member(rctx, record, record_path)

        def unseal() -> bool:
            try:
                if previous is absent:
                    member.pop("archived", None)
                else:
                    member["archived"] = previous
                _sign_member(rctx, record, record_path)
            except (OSError, ck.Malformed):
                return False
            return True
        return unseal

    def verify(head: str) -> str:
        entries = cm.archive_entries(member.get("archived"))
        if entries is None:
            return "mismatch"
        if cm.raw_changes(rctx, head) is None:
            return "unknown"
        return "verified" if cm.is_archive_commit(rctx, head, 1, [entries]) else "mismatch"

    _apply_moves(rctx, prefixes, files, checker,
                 f"docs(archives): archive released member {version} of {token}", seal=seal, verify=verify,
                 prepared=(preview_head, preview))
    head = rctx._git_out("rev-parse", "--short", "HEAD")
    for rel in _remove_empty_parents(rctx, prefixes, tree):
        print(f"REMOVED empty {rel}")
    print(f"ARCHIVED MEMBER {version} {tree} -> {dest} commit={head} {summary} newly_broken=0")
    return EXIT_OK


# --------------------------------------------------------------------------- status


def cmd_status(args: argparse.Namespace) -> int:
    if getattr(args, "detail", False):
        return cm.render_detail(ck, args, status_mode=True)
    rctx = _context(args)
    token = args.minor
    cm.parse_minor(ck, token)
    state = cm.load_minor(ck, rctx, token, None)
    record = state.record
    if state.forced is not None:
        print(state.forced[0])
        return EXIT_REFUSED
    gaps, notices = cm.gaps_minor_status(ck, rctx, token, record)
    print(f"gaps.minor {gaps}")
    print(f"archive.minor {cm.archive_minor_status(ck, rctx, token, record)}")
    for notice in notices:
        print(notice, file=sys.stderr)
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    migrate = sub.add_parser("migrate", help="migrate one approved gap to the next minor")
    migrate.add_argument("--minor", required=True)
    migrate.add_argument("--id", required=True, help="the gap, such as v0.5#WN-3")
    migrate.add_argument("--to", help="later minor-start version, such as v2.15.0; no later than the run's next minor")
    migrate.add_argument("--reason", required=True, choices=cm.MIGRATION_REASONS)
    migrate.add_argument("--evidence", required=True)
    migrate.add_argument("--date")
    migrate.add_argument("--session")
    migrate.add_argument("--dry-run", action="store_true")
    migrate.add_argument("--repair-scope", help="exact signed corrective scope; retains its named technical blocker")
    migrate.add_argument("--repo", default=".")
    migrate.set_defaults(func=cmd_migrate)
    archive = sub.add_parser("archive", help="archive a closed minor (dry run by default)")
    archive.add_argument("--minor", required=True)
    mode = archive.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    archive.add_argument("--confirmed", action="store_true",
                         help="the user confirmed this archive in the docs-layout-refactor gate (no record)")
    archive.add_argument("--closing-branch")
    archive.add_argument("--integration-branch", default="develop")
    archive.add_argument("--session")
    archive.add_argument("--link-checker")
    archive.add_argument("--plan", help="archive on this one-plan run's record (its last plan only)")
    archive.add_argument("--repo", default=".")
    archive.set_defaults(func=cmd_archive)
    member = sub.add_parser("archive-member", help="archive one released member's own records early (dry run by default)")
    member.add_argument("--minor", required=True)
    member.add_argument("--member", required=True, help="the released member version, such as v0.5.2")
    member.add_argument("--session", required=True)
    member_mode = member.add_mutually_exclusive_group()
    member_mode.add_argument("--dry-run", action="store_true")
    member_mode.add_argument("--apply", action="store_true")
    member.add_argument("--link-checker")
    member.add_argument("--repo", default=".")
    member.set_defaults(func=cmd_archive_member)
    carry = sub.add_parser("carry", help="record a one-plan run's open gaps in the next version")
    carry.add_argument("--plan", required=True)
    carry.add_argument("--id", action="append", help="carry only this gap (repeatable), such as WN-3")
    carry.add_argument("--date")
    carry.add_argument("--session")
    carry.add_argument("--dry-run", action="store_true")
    carry.set_defaults(func=cmd_carry)
    status = sub.add_parser("status", help="print the gaps.minor and archive.minor lines")
    status.add_argument("--minor", required=True)
    status.add_argument("--repo", default=".")
    status.add_argument("--detail", action="store_true", help="bounded local diagnostics without run-record writes")
    status.set_defaults(func=cmd_status)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except cm.ObservationUnavailable:
        print("REFUSED: cannot-verify (controller observation unavailable)")
        return EXIT_REFUSED
    except ck.MinorConflict as exc:
        print(f"BLOCKED: {exc}")
        return EXIT_REFUSED
    except ck.Malformed as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except Forced as exc:
        print(str(exc))
        return EXIT_REFUSED
    except Refused as exc:
        print(exc.line())
        return EXIT_REFUSED


if __name__ == "__main__":
    raise SystemExit(main())
