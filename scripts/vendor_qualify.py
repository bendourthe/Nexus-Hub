"""Generate and test a candidate adapter profile for a new vendor build.

The Nexus-Hub Settings extension changes vendor files only on builds named in
`extensions/nexus-hub-settings/qualified-builds.json`, with a reviewed profile
in `src/vendorUiPatch.ts`. This script proposes both for one build of Codex,
Claude Code or Cursor:

1. It reads the build (a folder, a `.vsix`, or the newest package of a registry
   and platform target, fetched with HTTP range requests so only the few files
   it needs are downloaded).
2. It locates every recipe anchor and derives the build's minified names. An
   anchor that does not resolve uniquely produces NO candidate and a report
   that names the anchor; a partial profile is never written.
3. It applies the candidate to a copy with the extension's own compiled patch
   code, syntax-checks the result and runs the recipe checks against the copy.
4. It prints a report and, with `--out`, writes the candidate as JSON.

`--apply CANDIDATE` writes a candidate into the repository (the profile and the
list entry). It parses JSON and edits two files; it never runs vendor code, so
the job that opens the pull request can use it.

Nothing here decides what code is injected at run time: the output is a
proposal for review, shipped only through a release.

Usage:
    python scripts/vendor_qualify.py --vendor codex --dry-run
    python scripts/vendor_qualify.py --vendor claude --source open-vsx --target darwin-arm64 --out reports/vendor
    python scripts/vendor_qualify.py --vendor cursor --bundle "<Cursor resources/app folder>" --out reports/vendor
    python scripts/vendor_qualify.py --apply reports/vendor/codex-open-vsx-win32-x64.json
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
EXTENSION = REPO_ROOT / "extensions" / "nexus-hub-settings"
PATCH_SOURCE = EXTENSION / "src" / "vendorUiPatch.ts"
QUALIFIED_LIST = EXTENSION / "qualified-builds.json"

TARGETS = ("win32-x64", "darwin-arm64", "darwin-x64", "linux-x64")
SOURCES = ("marketplace", "open-vsx")
# The two registries, the host Open VSX redirects a download to, and the Marketplace's per-publisher download hosts.
ALLOWED_HOSTS = ("marketplace.visualstudio.com", "open-vsx.org", "openvsx.eclipsecontent.org")
ALLOWED_HOST_SUFFIXES = (".gallerycdn.vsassets.io",)
USER_AGENT = "nexus-hub-vendor-qualify"
IDENT = r"[$\w]+"
NAME = re.compile(r"^[$\w]+\Z")
CURSOR_WORKBENCH = "out/vs/workbench/workbench.desktop.main.js"
# A Codex webview asset this script reads. Vite builds (to 26.1120) name the asset; rspack builds (from 26.1201) number
# their chunks, at most one plain folder deep. No part holds a separator of any operating system or `..`, so a name
# can be joined to a working folder.
VITE_ASSET = re.compile(r"webview/assets/(app-initial|use-model-settings)-[A-Za-z0-9_.-]+\.js")
RSPACK_CHUNK = re.compile(r"webview/assets/(?:[a-z0-9-]{1,40}/)?[0-9]{1,12}\.[0-9a-f]{6,40}\.js")
ASSET = re.compile(rf"{VITE_ASSET.pattern}|{RSPACK_CHUNK.pattern}")
# An rspack build has thousands of chunks. Each is read in memory, one at a time, and kept only when it mentions the
# model settings hook or acquires the VS Code API: no other chunk can hold an anchor.
CHUNK_MARKS = (b"setModelAndReasoningEffortForNextTurn", b"acquireVsCodeApi()")
# A version, registry or platform target, wherever it is placed in a branch name, a title or a file name.
FIELD = re.compile(r"[\w.+-]{1,64}", re.ASCII)
# A version is also part of a branch name: plain parts joined by single separators, which git accepts as a ref.
VERSION = re.compile(r"[A-Za-z0-9]+(?:[.+_-][A-Za-z0-9]+)*", re.ASCII)
MAX_ARCHIVE_ENTRIES = 50_000
MAX_MEMBERS = 16
MAX_MEMBER_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 160 * 1024 * 1024
MAX_FETCH_BYTES = 256 * 1024 * 1024
# Decompressed bytes of rspack chunks read to find the few this script keeps.
MAX_SCAN_BYTES = 1024 * 1024 * 1024
# Bytes between two chunks that are still downloaded with them, so neighboring chunks share one request.
PREFETCH_GAP = 256 * 1024
MAX_QUERY_BYTES = 32 * 1024 * 1024

EXIT_OK, EXIT_FAILED, EXIT_FETCH_FAILED, EXIT_USAGE = 0, 2, 3, 64


@dataclass(frozen=True)
class Vendor:
    """Identity and file layout of one vendor."""

    key: str
    label: str
    publisher: str
    name: str
    exact_recipe: str
    host: str
    extra_recipes: tuple[str, ...] = ()


VENDORS: dict[str, Vendor] = {
    "claude": Vendor("claude", "Claude Code", "anthropic", "claude-code", "claude-ui-exact", "extension.js"),
    "codex": Vendor("codex", "Codex", "openai", "chatgpt", "codex-ui-exact", "out/extension.js", ("codex-tab-menu",)),
    "cursor": Vendor("cursor", "Cursor", "", "Cursor", "cursor-workbench-exact", CURSOR_WORKBENCH),
}


class AnchorError(Exception):
    """An anchor did not resolve uniquely, so no candidate exists."""

    def __init__(self, anchor: str, detail: str) -> None:
        super().__init__(f"{anchor}: {detail}")
        self.anchor = anchor
        self.detail = detail


class NoRecipeError(AnchorError):
    """Every recipe of the build failed: `failures` has one entry per recipe, and the first is the exact recipe's."""

    def __init__(self, failures: list[dict[str, str]]) -> None:
        super().__init__(failures[0]["anchor"], failures[0]["detail"])
        self.failures = failures


class FetchError(Exception):
    """A vendor package could not be fetched."""


@dataclass
class Bundle:
    """The files of one vendor build this script reads."""

    vendor: str
    version: str
    source: str
    target: str
    files: dict[str, bytes] = field(default_factory=dict)

    def text(self, relative: str) -> str:
        try:
            return self.files[relative].decode("utf-8")
        except UnicodeDecodeError as error:
            raise AnchorError("bundle.encoding", f"{relative} is not UTF-8 text") from error


@dataclass
class Candidate:
    """A proposal for one build: the recipes that passed, the profile of the exact recipe (empty when it did not pass)
    and the hash of the whole file each passed recipe changes. `failed` names every recipe that did not pass and why."""

    vendor: str
    version: str
    source: str
    target: str
    profile: dict[str, Any]
    files: dict[str, str]
    recipes: list[str]
    failed: list[dict[str, str]] = field(default_factory=list, compare=False)

    def as_json(self) -> dict[str, Any]:
        data: dict[str, Any] = {"schema": 1, "vendor": self.vendor, "version": self.version, "source": self.source, "target": self.target,
                                "profile": self.profile, "files": self.files, "recipes": self.recipes}
        if self.failed:
            data["failed"] = self.failed
        return data


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------- #
#  Anchors
# --------------------------------------------------------------------------- #


def unique(pattern: str, source: str, anchor: str) -> re.Match[str]:
    """The single match of `pattern`, or an AnchorError that names the anchor."""
    matches = list(re.finditer(pattern, source))
    if len(matches) != 1:
        raise AnchorError(anchor, "not found" if not matches else f"ambiguous ({len(matches)} matches)")
    return matches[0]


def single_name(pattern: str, source: str, anchor: str, exclude: tuple[str, ...] = ()) -> str:
    """The one identifier every match of `pattern` captures."""
    names = sorted({name for name in re.findall(pattern, source) if name not in exclude})
    if len(names) != 1:
        raise AnchorError(anchor, "not found" if not names else f"ambiguous ({', '.join(names[:5])})")
    return names[0]


def require(source: str, needle: str, anchor: str) -> None:
    if needle not in source:
        raise AnchorError(anchor, f"`{needle}` is not in this build")


# The statement that ends Claude Code's activation function, and the function header that follows it.
CLAUDE_BEFORE = rf"if\(({IDENT})\){IDENT}\(e,{IDENT},\1(?:,[^;]{{0,400}}?)?\)"
CLAUDE_AFTER = rf"\}}function {IDENT}\(e,t\)"
# The end of Codex's activation function.
CODEX_TAIL = rf"{IDENT}\(\)\.warning\(\"Desktop bridge init failed\",\{{safe:\{{\}},sensitive:\{{error:{IDENT}\}}\}}\)\}}\}}\)\(\)\}}"
# From 26.1201 the desktop bridge is gone; activation ends on the nux-reset command registration.
CODEX_TAIL_NUX = (rf"\.registerCommand\(\"chatgpt\.resetNuxState\",async\(\)=>\{{await {IDENT}\.reset\(\),"
                  rf"await {IDENT}\.resetNuxState\(\)\}}\)\)\}}")


def valid_version(version: Any) -> bool:
    return isinstance(version, str) and len(version) <= 64 and VERSION.fullmatch(version) is not None and not version.endswith(".lock")


def derive_claude(bundle: Bundle) -> dict[str, Any]:
    """Names of one Claude Code build, in `ClaudeProfile` form."""
    host, web = bundle.text("extension.js"), bundle.text("webview/index.js")
    end = unique(rf"(if\(({IDENT})\){IDENT}\(e,{IDENT},\2(?:,[^;]{{0,400}}?)?\))(\}}function {IDENT}\(e,t\))\{{try\{{e\.error\(`Activation failed",
                 host, "claude.host.activation-end")
    comms = single_name(rf"(?<![$\w.])({IDENT})\.shutdownAll\(\)", host, "claude.host.connections")
    for needle in ("allComms=new Set", "restartSessionsWhenIdle(", "writeUserSettingsAndPush("):
        require(host, needle, "claude.host.session-api")
    settings = unique(rf"let ({IDENT})=this\.connection\.value\?\.config\.value,({IDENT})=\1\?\.claudeSettings\?\.applied,({IDENT})=",
                      web, "claude.webview.settings")
    for needle in ("adoptAppliedEffort(", "fastModeState", "claudeChannelId"):
        require(web, needle, "claude.webview.signals")
    return {"comms": comms, "recovery": {"comms": comms}, "host": {"before": end.group(1), "after": end.group(3)},
            "webview": {"config": settings.group(1), "applied": settings.group(2), "next": settings.group(3)}}


PANEL = rf"async createNewPanel\(\)\{{let {IDENT}=({IDENT})\(\"/extension/panel/new\"\),[^}}]*\{{viewColumn:{IDENT},preserveFocus:!1,preview:!1\}}\)\}}"


def _panel_unique(original: str, route: str, alias: str) -> str:
    """The new-panel method with a unique route. The only text added to the vendor's own method is fixed here."""
    return original.replace(f'{route}("/extension/panel/new")', f'{route}("/extension/panel/new?nexus="+(0,{alias}.randomUUID)())')


def _codex_calls(settings: str, select: str, host_id: str, session: str, next_turn: str, draft: str) -> str:
    """The two bridge calls placed before the hook's memo check. Every argument is a name of the build."""
    arguments = f"{settings},{select},{host_id},{session}"
    return f"nexusUseEffortBridge({arguments});nexusUseDefaultsBridge({arguments},{next_turn},{draft});"


def _tracker_init(bridge: str) -> str:
    return f"{bridge}()"


def _codex_tail(host: str) -> str:
    """The last statement of the host's activate function: the old bridge warning, else the nux command."""
    old = list(re.finditer(CODEX_TAIL, host))
    new = list(re.finditer(CODEX_TAIL_NUX, host))
    if len(old) + len(new) != 1:
        raise AnchorError("codex.host.activation-end",
                          "not found" if not old and not new else f"ambiguous ({len(old) + len(new)} matches)")
    return (old or new)[0].group(0)


def _codex_host(host: str) -> dict[str, Any]:
    tail = _codex_tail(host)
    provider = single_name(rf"(?<![$\w.])({IDENT})\.triggerNewChatViaWebview\(\)", host, "codex.host.webview-provider")
    connection = single_name(rf"(?<![$\w.])({IDENT})\.startCodexProcess\(", host, "codex.host.connection", exclude=("this",))
    panel = unique(PANEL, host, "codex.host.new-panel")
    aliases = re.findall(rf"var ({IDENT})=require\(\"node:crypto\"\);", host)
    alias = next((name for name in aliases if f"(0,{name}.randomUUID)" in host), None)
    if alias is None:
        raise AnchorError("codex.host.crypto", "no node:crypto alias with randomUUID")
    return {"host": provider, "conn": connection, "tail": tail,
            "panel": {"original": panel.group(0), "unique": _panel_unique(panel.group(0), panel.group(1), alias)}}


# From 26.1201 `initializeWebview` takes the panel or view object: `{webview, onDidDispose}` are read from it, and a
# boolean (`"onDidChangeVisibility" in panel`, true for the sidebar view) replaces the "panel"/"sidebar" role argument.
CODEX_SETUP_ARGS = rf"async initializeWebview\(({IDENT}),({IDENT}),({IDENT}),({IDENT})\)\{{let ({IDENT})="
CODEX_SETUP_PANEL = (rf"async initializeWebview\(({IDENT})\)\{{let\{{webview:({IDENT}),onDidDispose:({IDENT})\}}=\1,"
                     rf"({IDENT})=\"onDidChangeVisibility\"in \1,({IDENT})=")


def _codex_webview_names(host: str) -> dict[str, str]:
    args, panel = list(re.finditer(CODEX_SETUP_ARGS, host)), list(re.finditer(CODEX_SETUP_PANEL, host))
    if len(args) + len(panel) != 1:
        raise AnchorError("codex.host.initialize-webview", "not found" if not args and not panel else f"ambiguous ({len(args) + len(panel)} matches)")
    if panel:
        owner, webview, dispose, sidebar, local = panel[0].groups()
        names = {"panel": owner, "sidebar": sidebar}
    else:
        webview, role, dispose, ready, local = args[0].groups()
        names = {"role": role, "ready": ready}
    message = unique(rf"let ({IDENT})={re.escape(webview)}\.onDidReceiveMessage\(({IDENT})=>\{{if\(({IDENT})\.markMessageReceived\(\)",
                     host, "codex.host.webview-messages")
    subscription, incoming, watchdog = message.groups()
    html = unique(rf"this\.subscriptions\.push\({re.escape(subscription)},{re.escape(dispose)}\(\(\)=>\{{{re.escape(watchdog)}\.dispose\(\),"
                  rf"this\.chunkedMessageSender\.dispose\({re.escape(webview)}\)\}}\)\),{re.escape(webview)}\.html=(.{{1,160}}?),{re.escape(watchdog)}\.start\(\)",
                  host, "codex.host.webview-html")
    return {"webview": webview, **names, "dispose": dispose, "local": local, "message": incoming,
            "watchdog": watchdog, "subscription": subscription, "html": html.group(1)}


HOOK_HEAD = rf"let ({IDENT});return ({IDENT})\[\d+\]!==({IDENT})\|\|\2\[\d+\]!==({IDENT})\|\|\2\[\d+\]!==({IDENT})\|\|\2\[\d+\]!==({IDENT})\?"
HOOK_ANCHOR = HOOK_HEAD + rf"(?=\(\1=\{{\.\.\.\5,modelSettings:\3,setModelAndReasoningEffortForNextTurn:\6,setModelAndReasoningEffort:\4\}})"


def _codex_webview(web: str) -> dict[str, Any]:
    hook = unique(HOOK_ANCHOR, web, "codex.webview.model-settings")
    _, _, settings, select, base, next_turn = hook.groups()
    body = web[web.rfind("function ", 0, hook.start()):hook.start()]
    session = re.search(rf"({IDENT})=({IDENT})===void 0\?null:\2", body)
    host_id = re.search(rf"\{{[^{{}}]*\bhostId:({IDENT})[^{{}}]*\}}={re.escape(base)}[,;]", body)
    draft = re.search(rf"isNewThreadDraft:({IDENT})", body)
    if not session or not host_id or not draft:
        raise AnchorError("codex.webview.model-settings-names", "session, hostId or isNewThreadDraft was not found in the hook")
    react = single_name(rf"\(0,({IDENT})\.use\)\(", body, "codex.webview.react")
    query = unique(rf"function ({IDENT})\(e\)\{{let t=\(0,{IDENT}\.c\)\(\d+\),\{{catalog:{IDENT},isEnabled:{IDENT}\}}=", web, "codex.webview.model-catalog").group(1)
    bridge = unique(rf"function ({IDENT})\(\)\{{return\(\1={IDENT}\(\(\(\)=>\{{({IDENT})=acquireVsCodeApi\(\)\}}\)\)\)\(\)\}}", web, "codex.webview.vscode-bridge")
    return {"anchor": hook.group(0), "calls": _codex_calls(settings, select, host_id.group(1), session.group(1), next_turn, draft.group(1)),
            "hook": {"react": react, "query": query}, "tracker": {"react": react, "init": _tracker_init(bridge.group(1)), "vscode": bridge.group(2)}, "prelude": ""}


# From 26.1201 the webview is an rspack build. The model settings hook returns its setters from one memoized object,
# the next-turn setter is a method of that object, and the module reads React, the model catalog and the VS Code API
# through its own `require` (the module's third parameter). Code appended to a chunk cannot see a module's names, so
# the bridge functions are placed at the start of the hook's module and the calls before the hook's final `return`.
RSPACK_HOOK = (rf"return ({IDENT})\[\d+\]!==[^?]{{1,600}}?\?\(({IDENT})=\{{modelSettings:({IDENT}),setDefaultModelAndReasoningEffort:{IDENT},"
               rf"async setModelAndReasoningEffortForNextTurn\(({IDENT}),({IDENT})\)\{{let ({IDENT})=({IDENT})\(\4\);"
               rf"\(0,({IDENT})\.({IDENT})\)\(({IDENT}),({IDENT}),\6\),await ({IDENT})\(\{{model:\6,reasoningEffort:\5\}}\)\}},"
               rf"setModelAndReasoningEffort:({IDENT})\}}")
RSPACK_HEAD = rf"({IDENT})\(({IDENT}),({IDENT}),({IDENT})\)\{{"
RSPACK_VSCODE = rf"[,{{]({IDENT})\(({IDENT}),({IDENT}),({IDENT})\)\{{let ({IDENT})=acquireVsCodeApi\(\);\4\.d\(\3,\{{\}},\{{({IDENT}):\5\}}\)\}}"
RSPACK_QUERY = "nexusUseModelCatalog"
RSPACK_TRACKER_INIT, RSPACK_TRACKER_VSCODE = "nexusInitVscode()", "nexusVscode"


def _rspack_prelude(require: str, vscode_module: str, vscode_export: str, catalog: str, catalog_export: str) -> str:
    """Module-level code before the bridge functions. Every argument is a plain name of the build."""
    return (f'let nexusVscode;function nexusInitVscode(){{nexusVscode??={require}("{vscode_module}").{vscode_export}}}'
            f"function nexusUseModelCatalog(options){{return(0,{catalog}.{catalog_export})(options)}}")


def _rspack_calls(settings: str, select: str, host_id: str, session: str, draft: str, resolve: str, module: str, mark: str,
                  store: str, write: str) -> str:
    """The bridge calls placed before the hook's final return. The next-turn setter is the vendor's own method, call for
    call: 26.1201 dropped its thread-settings argument, so a change that needs one (a Fast tier for an open
    conversation) is refused (`false`) and reported instead of being sent in a form the vendor no longer takes."""
    arguments = f"{settings},{select},{host_id},{session}"
    next_turn = (f"async(nexusModel,nexusLevel,nexusOptions)=>{{if(nexusOptions?.threadSettings&&Object.keys(nexusOptions.threadSettings).length)return false;"
                 f"const nexusResolved={resolve}(nexusModel);(0,{module}.{mark})({store},{session},nexusResolved);"
                 f"await {write}({{model:nexusResolved,reasoningEffort:nexusLevel}})}}")
    return f"nexusUseEffortBridge({arguments});nexusUseDefaultsBridge({arguments},{next_turn},{draft});"


# A character after which a `/` starts a regular expression rather than a division.
_REGEX_AFTER = set("(,=:[!&|?{};+-*%<>~^")
_REGEX_KEYWORDS = ("return", "typeof", "case", "do", "else", "in", "of", "void", "yield", "await", "delete", "throw", "new")


def _block_end(code: str, opening: int) -> int:
    """The index just after the `}` that closes the `{` at `opening`, skipping strings, templates, comments and
    regular expressions. -1 when the block does not close inside `code`."""
    depth, i, size = 0, opening, len(code)
    templates: list[int] = []  # brace depth at which each open template's `${` started
    previous = ""
    while i < size:
        char = code[i]
        if char in "\"'":
            i += 1
            while i < size and code[i] != char:
                i += 2 if code[i] == "\\" else 1
            previous = char
        elif char == "`" or (char == "}" and templates and templates[-1] == depth):
            if char == "}":
                templates.pop()
            i += 1
            while i < size and code[i] != "`":
                if code[i] == "\\":
                    i += 2
                    continue
                if code.startswith("${", i):
                    templates.append(depth)
                    i += 1
                    break
                i += 1
            previous = "`"
        elif code.startswith("//", i):
            i = code.find("\n", i)
            i = size if i < 0 else i
            continue
        elif code.startswith("/*", i):
            i = code.find("*/", i + 2)
            i = size if i < 0 else i + 1
        elif char == "/" and (previous in _REGEX_AFTER or previous == "" or code[:i].rstrip().endswith(_REGEX_KEYWORDS)):
            i += 1
            in_class = False
            while i < size and (code[i] != "/" or in_class):
                if code[i] == "\\":
                    i += 1
                elif code[i] == "[":
                    in_class = True
                elif code[i] == "]":
                    in_class = False
                i += 1
            previous = "/r"
        elif char == "{":
            depth += 1
            previous = char
        elif char == "}":
            depth -= 1
            if depth == 0:
                return i + 1
            previous = char
        elif not char.isspace():
            previous = char
        i += 1
    return -1


def _module_start(web: str, at: int) -> re.Match[str]:
    """The header of the rspack module whose body holds position `at`: the nearest `key(a,b,require){` before it whose
    block closes after `at` and that defines its exports through `require.d(`. Its shape is not assumed: a module
    may open with its exports or with its imports."""
    for head in reversed(list(re.finditer(rf"[,{{]({IDENT})\(({IDENT}),({IDENT}),({IDENT})\)\{{", web[:at]))):
        end = _block_end(web, head.end() - 1)
        if end > at and f"{head.group(4)}.d(" in web[head.end():at]:
            return head
    raise AnchorError("codex.webview.module", "the hook is not inside an rspack module")


def _codex_webview_rspack(web: str, api: str) -> dict[str, Any]:
    hook = unique(RSPACK_HOOK, web, "codex.webview.model-settings")
    _, _, settings, _, _, _, resolve, module, mark, store, session, write, select = hook.groups()
    start = _module_start(web, hook.start())
    require = start.group(4)
    head = re.match(RSPACK_HEAD, web[start.start() + 1:start.end()]).group(0)
    if web.count(head) != 1:
        raise AnchorError("codex.webview.module", "the module header is not unique in the chunk")
    # The hook starts by reading its conversation id into the session name the anchor's setter uses.
    entries = list(re.finditer(rf"\(0,{IDENT}\.c\)\(\d+\),{re.escape(session)}=void 0===e\?null:e;", web[start.end():hook.start()]))
    entry = entries[-1] if entries else None
    body = web[start.end() + entry.start():hook.start()] if entry else ""
    host = re.search(rf"({IDENT})=\(0,{IDENT}\.{IDENT}\)\({re.escape(session)}\),({IDENT})=\1\.hostId[,;]", body)
    draft = re.search(rf"\{{draftSettings:{IDENT},isNewThreadDraft:({IDENT}),", body)
    if not entry or not host or not draft:
        raise AnchorError("codex.webview.model-settings-names", "conversationId, hostId or isNewThreadDraft was not found in the hook")
    react = single_name(rf"\(0,({IDENT})\.use\)\(", body, "codex.webview.react")
    scope = web[start.end():hook.start()]
    catalog, catalog_export = _single_pair(rf"let\{{data:{IDENT},isLoading:{IDENT}\}}=\(0,({IDENT})\.({IDENT})\)\({IDENT}\)", scope, "codex.webview.model-catalog")
    header = web[start.end():hook.start()]
    for name, anchor in ((react, "codex.webview.react"), (catalog, "codex.webview.model-catalog")):
        if not re.search(rf"[,\s]{re.escape(name)}={re.escape(require)}\(\"", header):
            raise AnchorError(anchor, f"{name} is not a module this hook's module requires")
    vscode = unique(RSPACK_VSCODE, api, "codex.webview.vscode-bridge")
    vscode_module, vscode_export = vscode.group(1), vscode.group(6)
    return {"anchor": hook.group(0), "calls": _rspack_calls(settings, select, host.group(2), session, draft.group(1), resolve, module, mark, store, write),
            "hook": {"react": react, "query": RSPACK_QUERY},
            "tracker": {"react": react, "init": RSPACK_TRACKER_INIT, "vscode": RSPACK_TRACKER_VSCODE},
            "prelude": _rspack_prelude(require, vscode_module, vscode_export, catalog, catalog_export), "head": head}


def _single_pair(pattern: str, source: str, anchor: str) -> tuple[str, str]:
    """The one (name, name) pair every match of `pattern` captures."""
    pairs = sorted(set(re.findall(pattern, source)))
    if len(pairs) != 1:
        raise AnchorError(anchor, "not found" if not pairs else f"ambiguous ({len(pairs)} pairs)")
    return pairs[0]


def codex_webview_asset(bundle: Bundle) -> str:
    """The one webview asset that holds the model settings hook."""
    assets = sorted(name for name in bundle.files if ASSET.fullmatch(name))
    holders = [name for name in assets if re.search(RSPACK_HOOK if RSPACK_CHUNK.fullmatch(name) else HOOK_ANCHOR, bundle.text(name))]
    if len(holders) != 1:
        raise AnchorError("codex.webview.asset", "not found" if not holders else f"ambiguous ({len(holders)} files)")
    return holders[0]


def derive_codex(bundle: Bundle) -> dict[str, Any]:
    """Names of one Codex build, in `CodexProfile` form."""
    host = bundle.text("out/extension.js")
    profile = _codex_host(host)
    profile["webviewNames"] = _codex_webview_names(host)
    asset = codex_webview_asset(bundle)
    if RSPACK_CHUNK.fullmatch(asset):
        apis = [name for name in bundle.files if RSPACK_CHUNK.fullmatch(name) and "acquireVsCodeApi()" in bundle.text(name)]
        if len(apis) != 1:
            raise AnchorError("codex.webview.vscode-bridge", "not found" if not apis else f"ambiguous ({len(apis)} files)")
        profile["webview"] = _codex_webview_rspack(bundle.text(asset), bundle.text(apis[0]))
    else:
        profile["webview"] = _codex_webview(bundle.text(asset))
    return profile


def derive_cursor(bundle: Bundle) -> dict[str, Any]:
    """Names of one Cursor workbench, in `CursorNames` form."""
    workbench = bundle.text(CURSOR_WORKBENCH)
    action = unique(rf"({IDENT})\(class extends ({IDENT})\{{constructor\(\)\{{super\(\{{id:\"cursorai\.action\.switchToModelSlug\"", workbench, "cursor.workbench.model-action")
    model = unique(rf"(?<![$\w.])({IDENT})={IDENT}\(\"modelConfigService\"\)", workbench, "cursor.workbench.model-service").group(1)
    data = unique(rf"(?<![$\w.])({IDENT})={IDENT}\(\"composerDataService\"\)", workbench, "cursor.workbench.composer-data-service").group(1)
    variant = unique(rf"function ({IDENT})\(e,t,i\)\{{return {IDENT}\(\[e\],e\.name,t,\{{maxMode:i\}}\)\?\.variant\}}", workbench, "cursor.workbench.variant-resolver").group(1)
    for needle in ("getAvailableDefaultModels(){", "resolveModelParametersForSubmission(", "get selectedComposerIds()", "setModelConfigForComposer("):
        require(workbench, needle, "cursor.workbench.service-api")
    return {"register": action.group(1), "base": action.group(2), "modelService": model, "dataService": data, "variant": variant}


MANIFEST = "package.json"


def derive_codex_menu(bundle: Bundle) -> None:
    """The tab menu recipe reads the manifest alone: it needs the editor title menu, the new-panel command and the side bar entry."""
    try:
        manifest = json.loads(bundle.text(MANIFEST))
    except ValueError as error:
        raise AnchorError("codex.manifest.tab-menu", "the manifest is not valid JSON") from error
    contributes = manifest.get("contributes") if isinstance(manifest, dict) else None
    commands = contributes.get("commands") if isinstance(contributes, dict) else None
    menus = contributes.get("menus") if isinstance(contributes, dict) else None
    menu = menus.get("editor/title") if isinstance(menus, dict) else None
    if not isinstance(commands, list) or not isinstance(menu, list):
        raise AnchorError("codex.manifest.tab-menu", "the editor title menu is not in this build")
    sidebar = next((item for item in commands if isinstance(item, dict) and item.get("command") == "chatgpt.openSidebar"), None)
    panel = next((item for item in commands if isinstance(item, dict) and item.get("command") == "chatgpt.newCodexPanel"), None)
    if not sidebar or not sidebar.get("icon") or not panel or not any(isinstance(item, dict) and item.get("command") == "chatgpt.openSidebar" for item in menu):
        raise AnchorError("codex.manifest.tab-menu", "the side bar command, its icon, the new panel command or the menu entry is missing")


def derive(bundle: Bundle) -> Candidate:
    """Derive and check each recipe on its own. A recipe that fails is named and the others continue; when none passes
    the error carries one entry per recipe. The exact adapter is derived last, so its anchors never decide the others."""
    vendor = VENDORS[bundle.vendor]
    if not valid_version(bundle.version):
        raise AnchorError("manifest.version", "the version in the build's manifest is not a plain version")
    passed: list[str] = []
    failed: list[dict[str, str]] = []
    files: dict[str, str] = {}
    profile: dict[str, Any] = {}
    for recipe in vendor.extra_recipes:
        try:
            derive_codex_menu(bundle)
            files[MANIFEST] = sha256(bundle.files[MANIFEST])
            passed.append(recipe)
        except AnchorError as error:
            failed.append({"recipe": recipe, "anchor": error.anchor, "detail": error.detail})
    try:
        if bundle.vendor == "claude":
            names, changed = derive_claude(bundle), ["extension.js", "webview/index.js"]
        elif bundle.vendor == "codex":
            names, changed = derive_codex(bundle), ["out/extension.js", codex_webview_asset(bundle)]
        else:
            names, changed = derive_cursor(bundle), [CURSOR_WORKBENCH]
        _check_names(names)
        profile = names
        files = {**{relative: sha256(bundle.files[relative]) for relative in changed}, **files}
        passed.insert(0, vendor.exact_recipe)
    except AnchorError as error:
        failed.insert(0, {"recipe": vendor.exact_recipe, "anchor": error.anchor, "detail": error.detail})
    if not passed:
        raise NoRecipeError(failed)
    return Candidate(bundle.vendor, bundle.version, bundle.source, bundle.target, profile, files, passed, failed)


NAME_KEYS = {"comms", "config", "applied", "next", "host", "conn", "webview", "role", "dispose", "ready", "panel", "sidebar", "local", "message", "watchdog",
             "subscription", "react", "query", "vscode", "register", "base", "modelService", "dataService", "variant"}


def _check_names(value: Any, key: str = "") -> None:
    """Every derived identifier must be a plain identifier: nothing else is ever placed in generated code as a name."""
    if isinstance(value, dict):
        for name, item in value.items():
            _check_names(item, name)
    elif key in NAME_KEYS and not (isinstance(value, str) and NAME.match(value)):
        raise AnchorError(f"name.{key}", "the derived name is not a plain identifier")


# Every key a profile may hold. A candidate file with another key, a missing key or a value that is not text is refused.
_TEXT = None
_SETUP_COMMON = {"webview": _TEXT, "dispose": _TEXT, "local": _TEXT, "message": _TEXT, "watchdog": _TEXT, "subscription": _TEXT, "html": _TEXT}
# The two forms of `initializeWebview`: four arguments (to 26.1120), or one panel object (from 26.1201).
SETUP_SHAPES = ({**_SETUP_COMMON, "role": _TEXT, "ready": _TEXT}, {**_SETUP_COMMON, "panel": _TEXT, "sidebar": _TEXT})
PROFILE_SHAPES: dict[str, dict[str, Any]] = {
    "claude": {"comms": _TEXT, "recovery": {"comms": _TEXT}, "host": {"before": _TEXT, "after": _TEXT},
               "webview": {"config": _TEXT, "applied": _TEXT, "next": _TEXT}},
    "codex": {"host": _TEXT, "conn": _TEXT, "tail": _TEXT, "panel": {"original": _TEXT, "unique": _TEXT},
              "webviewNames": SETUP_SHAPES[0],
              "webview": {"anchor": _TEXT, "calls": _TEXT, "hook": {"react": _TEXT, "query": _TEXT},
                          "tracker": {"react": _TEXT, "init": _TEXT, "vscode": _TEXT}, "prelude": _TEXT}},
    "cursor": {"register": _TEXT, "base": _TEXT, "modelService": _TEXT, "dataService": _TEXT, "variant": _TEXT},
}


RSPACK_PRELUDE = (rf"let nexusVscode;function nexusInitVscode\(\)\{{nexusVscode\?\?=({IDENT})\(\"({IDENT})\"\)\.({IDENT})\}}"
                  rf"function nexusUseModelCatalog\(options\)\{{return\(0,({IDENT})\.({IDENT})\)\(options\)\}}")


def _check_rspack_webview(web: dict[str, Any]) -> None:
    """The rspack form: the module header and the hook's return are anchors; prelude, calls and tracker are code."""
    hook, head = re.fullmatch(RSPACK_HOOK, web["anchor"]), re.fullmatch(RSPACK_HEAD, web["head"])
    if not hook or not head:
        raise ValueError("the candidate's anchor webview.anchor or webview.head is not the hook's return or a module header")
    prelude = re.fullmatch(RSPACK_PRELUDE, web["prelude"])
    if not prelude or prelude[1] != head[4] or web["prelude"] != _rspack_prelude(*prelude.groups()):
        raise ValueError("the candidate's code field webview.prelude is not built from the names of its module")
    _, _, settings, _, _, _, resolve, module, mark, store, session, write, select = hook.groups()
    ends = re.fullmatch(rf"nexusUseEffortBridge\({re.escape(settings)},{re.escape(select)},({IDENT}),{re.escape(session)}\);.*,({IDENT})\);", web["calls"])
    if not ends or web["calls"] != _rspack_calls(settings, select, ends[1], session, ends[2], resolve, module, mark, store, write):
        raise ValueError("the candidate's code field webview.calls is not built from the names of its anchor")
    tracker = {"react": web["hook"]["react"], "init": RSPACK_TRACKER_INIT, "vscode": RSPACK_TRACKER_VSCODE}
    if web["hook"]["query"] != RSPACK_QUERY or web["tracker"] != tracker:
        raise ValueError("the candidate's code field tracker.init or hook.query is not the fixed rspack bridge")


def _has_shape(value: Any, shape: dict[str, Any] | None) -> bool:
    if shape is None:
        return isinstance(value, str)
    return isinstance(value, dict) and set(value) == set(shape) and all(_has_shape(value[key], item) for key, item in shape.items())


def _check_code_fields(vendor: str, profile: dict[str, Any]) -> None:
    """Refuse a candidate whose injected text is not exactly what this script builds from the build's names.

    Anchor fields (`tail`, `panel.original`, `host.before`, `host.after`, `webview.anchor`, `webviewNames.html`) are
    search text: the patch code finds them in the vendor file and fails when they are absent. The patch code places
    its fixed API text at three of them (`host.before`, `host.after`, `tail`), so an anchor also decides WHERE that
    text goes: each must have the form of the one statement this script derives it from, or a candidate could move
    the API into another function. Four Codex fields are different again, because the patch code places them in the
    vendor file as code: `webview.prelude`, `webview.calls`, `tracker.init` and `panel.unique`. They are accepted
    only when they equal the fixed templates above, filled with plain identifiers that agree with the anchors.
    """
    shapes = [PROFILE_SHAPES[vendor]]
    if vendor == "codex":
        # A Vite webview (to 26.1120) or an rspack webview, whose bridge goes at the start of a module (`head`).
        webviews = (PROFILE_SHAPES[vendor]["webview"], {**PROFILE_SHAPES[vendor]["webview"], "head": _TEXT})
        shapes = [{**PROFILE_SHAPES[vendor], "webviewNames": setup, "webview": web} for setup in SETUP_SHAPES for web in webviews]
    if not any(_has_shape(profile, shape) for shape in shapes):
        raise ValueError("the candidate's profile does not have the expected fields")
    if vendor == "claude" and not (re.fullmatch(CLAUDE_BEFORE, profile["host"]["before"]) and re.fullmatch(CLAUDE_AFTER, profile["host"]["after"])):
        raise ValueError("the candidate's anchor host.before or host.after is not the end of the activation function")
    if vendor != "codex":
        return
    if not (re.fullmatch(CODEX_TAIL, profile["tail"]) or re.fullmatch(CODEX_TAIL_NUX, profile["tail"])):
        raise ValueError("the candidate's anchor tail is not the end of the activation function")
    web, panel = profile["webview"], profile["panel"]
    if "head" in web:
        _check_rspack_webview(web)
    else:
        if web["prelude"] != "":
            raise ValueError("the candidate's code field webview.prelude must be empty")
        hook = re.fullmatch(HOOK_HEAD, web["anchor"])
        calls = re.fullmatch(rf"nexusUseEffortBridge\(({IDENT}),({IDENT}),({IDENT}),({IDENT})\);nexusUseDefaultsBridge\(\1,\2,\3,\4,({IDENT}),({IDENT})\);", web["calls"])
        if not hook or not calls or (calls[1], calls[2], calls[5]) != (hook[3], hook[4], hook[6]) or web["calls"] != _codex_calls(*calls.groups()):
            raise ValueError("the candidate's code field webview.calls is not built from the names of its anchor")
        bridge = web["tracker"]["init"].removesuffix("()")
        if not NAME.match(bridge) or web["tracker"]["init"] != _tracker_init(bridge):
            raise ValueError("the candidate's code field tracker.init is not a call of one plain name")
    original = re.fullmatch(PANEL, panel["original"])
    alias = re.search(rf'\("/extension/panel/new\?nexus="\+\(0,({IDENT})\.randomUUID\)\(\)\)', panel["unique"])
    if not original or not alias or panel["unique"] != _panel_unique(panel["original"], original[1], alias[1]):
        raise ValueError("the candidate's code field panel.unique is not the original method with the unique route")


# --------------------------------------------------------------------------- #
#  Reading a build
# --------------------------------------------------------------------------- #


def allowed_url(url: str) -> bool:
    """HTTPS to a registry or its download host, and nothing else."""
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (host in ALLOWED_HOSTS or any(host.endswith(suffix) and len(host) > len(suffix) for suffix in ALLOWED_HOST_SUFFIXES))


def _require_allowed(url: str) -> None:
    if not allowed_url(url):
        raise FetchError(f"{urllib.parse.urlparse(url).hostname or 'this address'} is not a registry this script reads")


class RegistryRedirects(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to another allowed host."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        _require_allowed(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(request: urllib.request.Request, timeout: float = 60) -> Any:
    """The default opener: no redirect leaves the registries."""
    return urllib.request.build_opener(RegistryRedirects).open(request, timeout=timeout)


class RangeReader(io.RawIOBase):
    """A read-only file over HTTP range requests, so a few members of a large package can be read without downloading it."""

    def __init__(self, url: str, opener: Callable[..., Any] = open_url) -> None:
        _require_allowed(url)
        self.url, self.pos, self.fetched, self._open = url, 0, 0, opener
        self.blocks: list[tuple[int, bytes]] = []
        with self._open(urllib.request.Request(url, headers={"Range": "bytes=0-0", "User-Agent": USER_AGENT}), timeout=60) as response:
            status, content_range = getattr(response, "status", None), response.headers.get("Content-Range", "")
        match = re.fullmatch(r"bytes 0-0/(\d+)", content_range.strip())
        if status != 206 or not match:
            raise FetchError("the server does not support range requests for this package")
        self.size = int(match.group(1))

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = 0) -> int:
        self.pos = offset if whence == 0 else self.pos + offset if whence == 1 else self.size + offset
        return self.pos

    def _get(self, start: int, end: int) -> bytes:
        """Bytes `start` to `end` (inclusive), in one range request."""
        request = urllib.request.Request(self.url, headers={"Range": f"bytes={start}-{end}", "User-Agent": USER_AGENT})
        wanted = end - start + 1
        with self._open(request, timeout=120) as response:
            status, data = getattr(response, "status", None), response.read(wanted + 1)
        # A reply that is not a partial reply, or that is longer than the range asked for, is not trusted.
        if status != 206 or len(data) > wanted:
            raise FetchError("the server did not answer the range request as asked")
        self.fetched += len(data)
        if self.fetched > MAX_FETCH_BYTES:
            raise FetchError("the package needs more data than this script downloads")
        return data

    def prefetch(self, ranges: list[tuple[int, int]]) -> None:
        """Download these byte ranges (start, end exclusive) once; later reads inside them make no request."""
        for start, end in ranges:
            start, end = max(0, start), min(self.size, end)
            if start < end:
                self.blocks.append((start, self._get(start, end - 1)))

    def readinto(self, buffer: Any) -> int:
        if not len(buffer) or self.pos >= self.size:
            return 0
        for start, block in self.blocks:
            if start <= self.pos < start + len(block):
                data = block[self.pos - start: self.pos - start + len(buffer)]
                break
        else:
            data = self._get(self.pos, min(self.size, self.pos + len(buffer)) - 1)
        buffer[: len(data)] = data
        self.pos += len(data)
        return len(data)


def wanted_member(vendor: str, relative: str) -> bool:
    if ".." in relative or "\\" in relative:
        return False
    if relative == "package.json":
        return True
    if vendor == "claude":
        return relative in ("extension.js", "webview/index.js")
    return relative == "out/extension.js" or ASSET.fullmatch(relative) is not None


def _read_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo, relative: str) -> bytes:
    if info.file_size > MAX_MEMBER_BYTES:
        raise FetchError(f"{relative} is larger than this script reads")
    # The size a package states is not trusted: the read itself stops at the limit.
    with archive.open(info) as member:
        data = member.read(MAX_MEMBER_BYTES + 1)
    if len(data) > MAX_MEMBER_BYTES:
        raise FetchError(f"{relative} is larger than this script reads")
    return data


def _chunk_ranges(chunks: list[zipfile.ZipInfo]) -> list[tuple[int, int]]:
    """The byte ranges that hold these members, neighbors merged, so a remote package is read in a few requests."""
    ranges: list[list[int]] = []
    for info in sorted(chunks, key=lambda item: item.header_offset):
        start = info.header_offset
        # The local header is 30 bytes, the name and an extra field whose local length can differ: allow 1 KiB.
        end = start + 30 + len(info.filename.encode("utf-8")) + 1024 + info.compress_size
        if ranges and start - ranges[-1][1] <= PREFETCH_GAP:
            ranges[-1][1] = max(ranges[-1][1], end)
        else:
            ranges.append([start, end])
    return [(start, end) for start, end in ranges]


class ChunkScan:
    """Read rspack chunks one at a time and keep only the ones that can hold an anchor, within a byte budget."""

    def __init__(self) -> None:
        self.scanned = 0
        self.kept: dict[str, bytes] = {}

    def offer(self, relative: str, data: bytes) -> None:
        self.scanned += len(data)
        if self.scanned > MAX_SCAN_BYTES:
            raise FetchError("the webview chunks are larger than this script reads")
        if any(mark in data for mark in CHUNK_MARKS):
            self.kept[relative] = data
            if len(self.kept) > MAX_MEMBERS:
                raise FetchError("too many webview chunks mention the model settings hook")


def read_archive(vendor: str, archive: zipfile.ZipFile, prefetch: Callable[[list[tuple[int, int]]], None] | None = None) -> dict[str, bytes]:
    """The members of a `.vsix` this script needs, within fixed limits. Nothing is extracted to disk and nothing in it is run."""
    entries = archive.infolist()
    if len(entries) > MAX_ARCHIVE_ENTRIES:
        raise FetchError("the package lists more files than this script reads")
    wanted = [info for info in entries if info.filename.startswith("extension/") and wanted_member(vendor, info.filename.removeprefix("extension/"))]
    chunks = [info for info in wanted if RSPACK_CHUNK.fullmatch(info.filename.removeprefix("extension/"))]
    direct = [info for info in wanted if not RSPACK_CHUNK.fullmatch(info.filename.removeprefix("extension/"))]
    if len(direct) > MAX_MEMBERS:
        raise FetchError("the package holds more matching files than this script reads")
    files: dict[str, bytes] = {}
    total = 0
    for info in direct:
        relative = info.filename.removeprefix("extension/")
        files[relative] = _read_member(archive, info, relative)
        total += len(files[relative])
        if total > MAX_TOTAL_BYTES:
            raise FetchError(f"{relative} is larger than this script reads")
    if chunks:
        if prefetch is not None:
            prefetch(_chunk_ranges(chunks))
        scan = ChunkScan()
        for info in chunks:
            relative = info.filename.removeprefix("extension/")
            scan.offer(relative, _read_member(archive, info, relative))
        files.update(scan.kept)
    return files


def manifest_version(vendor: str, files: dict[str, bytes]) -> str:
    """The version the build's own manifest states, after checking the build is the vendor's."""
    info, manifest = VENDORS[vendor], json.loads(files["package.json"].decode("utf-8"))
    identity_ok = manifest.get("name") == info.name and (vendor == "cursor" or str(manifest.get("publisher", "")).lower() == info.publisher)
    if not identity_ok or not isinstance(manifest.get("version"), str):
        raise AnchorError("manifest.identity", f"the package is not {info.label}")
    return str(manifest["version"])


def load_bundle(vendor: str, path: Path, source: str, target: str) -> Bundle:
    """Read a build from a folder or a `.vsix` file."""
    files: dict[str, bytes] = {}
    if path.is_dir():
        candidates = ["package.json", "product.json", CURSOR_WORKBENCH] if vendor == "cursor" else ["package.json", "extension.js", "webview/index.js", "out/extension.js"]
        assets = path / "webview" / "assets"
        scan = ChunkScan()
        if vendor == "codex" and assets.is_dir():
            for item in sorted(assets.rglob("*.js")):
                relative = item.relative_to(path).as_posix()
                if not item.is_file() or not wanted_member(vendor, relative):
                    continue
                if RSPACK_CHUNK.fullmatch(relative):
                    scan.offer(relative, item.read_bytes())
                else:
                    candidates.append(relative)
        files = {relative: (path / relative).read_bytes() for relative in candidates if (path / relative).is_file()}
        files.update(scan.kept)
    else:
        with zipfile.ZipFile(path) as archive:
            files = read_archive(vendor, archive)
    return _bundle(vendor, files, source, target)


def _bundle(vendor: str, files: dict[str, bytes], source: str, target: str) -> Bundle:
    if "package.json" not in files or VENDORS[vendor].host not in files:
        raise AnchorError("bundle.files", f"{VENDORS[vendor].host} or package.json is missing")
    return Bundle(vendor, manifest_version(vendor, files), source, target, files)


def _get_json(url: str, opener: Callable[..., Any], data: bytes | None = None) -> Any:
    _require_allowed(url)
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json;api-version=3.0-preview.1", "Content-Type": "application/json"}
    with opener(urllib.request.Request(url, data=data, headers=headers), timeout=60) as response:
        body = response.read(MAX_QUERY_BYTES + 1)
    if len(body) > MAX_QUERY_BYTES:
        raise FetchError("the registry's answer is larger than this script reads")
    return json.loads(body.decode("utf-8"))


# Both registries answer the editor's gallery query, which states for every version whether it is a pre-release.
GALLERY_QUERY = {"marketplace": "https://marketplace.visualstudio.com/_apis/public/gallery/extensionquery",
                 "open-vsx": "https://open-vsx.org/vscode/gallery/extensionquery"}
REGISTRY_LABELS = {"marketplace": "the Marketplace", "open-vsx": "Open VSX"}
PACKAGE_ASSET = "Microsoft.VisualStudio.Services.VSIXPackage"
PRERELEASE_PROPERTY = "Microsoft.VisualStudio.Code.PreRelease"
# Versions, files, version properties, and only validated versions.
GALLERY_FLAGS = 0x1 | 0x2 | 0x10 | 0x80


def _is_prerelease(version: dict[str, Any]) -> bool:
    properties = version.get("properties")
    return isinstance(properties, list) and any(isinstance(item, dict) and item.get("key") == PRERELEASE_PROPERTY and item.get("value") == "true" for item in properties)


def _package_address(version: dict[str, Any]) -> str | None:
    files = version.get("files")
    for item in files if isinstance(files, list) else []:
        if isinstance(item, dict) and item.get("assetType") == PACKAGE_ASSET and isinstance(item.get("source"), str):
            return str(item["source"])
    return f"{version['assetUri']}/{PACKAGE_ASSET}" if isinstance(version.get("assetUri"), str) else None


def newest_package(vendor: str, source: str, target: str, opener: Callable[..., Any] = open_url) -> tuple[str, str]:
    """(version, download address) of the newest STABLE package of a vendor for one registry and platform target.

    A vendor can publish each build twice, as a stable version and as a pre-release under another version number
    (Codex does: 26.1123.x and 26.51123.x). An editor installs the stable one unless the user opts in, and the
    extension matches a list entry by the version the installed build states. So the stable version is the one
    to qualify; a pre-release is skipped.
    """
    info = VENDORS[vendor]
    query = {"filters": [{"criteria": [{"filterType": 7, "value": f"{info.publisher}.{info.name}"}], "pageSize": 1}], "flags": GALLERY_FLAGS}
    data = _get_json(GALLERY_QUERY[source], opener, json.dumps(query).encode("utf-8"))
    for version in data["results"][0]["extensions"][0]["versions"]:
        if not isinstance(version, dict) or version.get("targetPlatform") != target or _is_prerelease(version):
            continue
        address = _package_address(version)
        if isinstance(version.get("version"), str) and address is not None:
            return version["version"], address
    raise FetchError(f"{REGISTRY_LABELS[source]} returned no stable package for this target")


def fetch_bundle(vendor: str, source: str, target: str, opener: Callable[..., Any] = open_url, attempts: int = 3,
                 wait: Callable[[float], None] = time.sleep) -> Bundle:
    """Fetch the newest build. A failed download is retried twice, then reported as fetch-failed."""
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            _, address = newest_package(vendor, source, target, opener)
            raw = RangeReader(address, opener)
            reader = io.BufferedReader(raw, buffer_size=1 << 20)
            with zipfile.ZipFile(reader) as archive:
                return _bundle(vendor, read_archive(vendor, archive, raw.prefetch), source, target)
        except AnchorError:
            raise
        except (OSError, ValueError, KeyError, IndexError, zipfile.BadZipFile, FetchError) as error:
            last = error
            if attempt + 1 < attempts:
                wait(5.0 * (attempt + 1))
    raise FetchError(str(last))


# --------------------------------------------------------------------------- #
#  Checking a candidate against a copy
# --------------------------------------------------------------------------- #

# Runs inside Node with the extension's compiled patch code. It patches copies of the build's files in a temporary
# folder, syntax-checks every result and runs the recipe checks. The vendor code is parsed, never executed.
VERIFY_JS = r"""
const fs = require("node:fs"), path = require("node:path"), { execFileSync } = require("node:child_process");
const [out, work, request] = process.argv.slice(1);
const patch = require(path.join(out, "vendorUiPatch.js")), cursor = require(path.join(out, "cursorEffort.js"));
const { vendor, profile, files, inventory } = JSON.parse(fs.readFileSync(request, "utf8"));
if (inventory) {
  const recipes = {};
  for (const [name, list] of Object.entries(patch.UI_RECIPES)) { recipes[name] = list.map((recipe) => ({ version: recipe.version, files: recipe.files })); }
  process.stdout.write(JSON.stringify({ recipes })); process.exit(0);
}
const checks = [];
const check = (name, ok) => { checks.push({ name, ok: !!ok }); };
// Every file this script reads or writes stays inside the working copy.
const inside = (file) => { const rel = path.relative(work, file); if (!rel || rel.startsWith("..") || path.isAbsolute(rel)) { throw new Error("A file path leaves the working copy."); } return file; };
const count = (text, needle) => text.split(needle).length - 1;
const refuses = (work) => { try { work(); return false; } catch { return true; } };
for (const relative of files) {
  const original = fs.readFileSync(inside(path.join(work, relative)), "utf8");
  const apply = (text) => vendor === "claude" ? patch.patchClaude(profile, relative, text) : vendor === "codex" ? patch.patchCodex(profile, relative, text)
    : cursor.patchCursorWorkbench(text, profile, require("node:crypto").createHash("sha256").update(text).digest("hex"));
  const patched = apply(original);
  const module = vendor === "codex" && relative.startsWith("webview/");
  const copy = inside(path.join(work, relative + (module ? ".patched.mjs" : ".patched.js")));
  fs.writeFileSync(copy, patched);
  let parsed = true;
  try { execFileSync(process.execPath, ["--check", copy], { windowsHide: true, stdio: "pipe", timeout: 120000 }); } catch { parsed = false; }
  check(relative + ": patched file passes the syntax check", parsed);
  check(relative + ": patch changes the file", patched !== original && patched.length > original.length);
  // The host patches consume their anchors; the Codex webview and Cursor anchors stay in place by design.
  if (vendor === "claude" || relative === "out/extension.js") { check(relative + ": patch refuses its own output", refuses(() => apply(patched))); }
  if (vendor === "claude" && relative === "extension.js") {
    check("host: one bridge API, returned between the two activation anchors", count(patched, "nexusEffortBridgeVersion:3") === 1 && patched.includes(profile.host.before + ";return{nexusEffortBridgeVersion:3,") && count(patched, "nexusRestartProvider()") === 1);
    check("host: the API reads the connections singleton", patched.includes(profile.comms + "?.allComms"));
  }
  if (vendor === "claude" && relative === "webview/index.js") {
    check("webview: effort and speed adoption read this build's config variable", patched.includes("const nexus=" + profile.webview.config + "?.nexusEffort;") && patched.includes("const nexusFast=" + profile.webview.config + "?.nexusFast?.[this.claudeChannelId];"));
    check("webview: the original settings statement is kept", patched.includes("let " + profile.webview.applied + "=" + profile.webview.config + "?.claudeSettings?.applied," + profile.webview.next + "="));
  }
  if (vendor === "codex" && relative === "out/extension.js") {
    check("host: one bridge API with refresh and restart", count(patched, "nexusEffortBridgeVersion:3") === 1 && count(patched, "async nexusRefreshTab()") === 1 && count(patched, "async nexusRestartProvider()") === 1);
    check("host: the refresh method is added once, before initializeWebview", count(patched, "async nexusRefreshPanels(all)") === 1);
    check("host: a new panel gets a unique route", patched.includes(profile.panel.unique) && !patched.includes(profile.panel.original));
  }
  if (vendor === "codex" && relative.startsWith("webview/")) {
    check("webview: both bridges are called once, before the hook's memo check", count(patched, profile.webview.calls + profile.webview.anchor) === 1);
    check("webview: both bridge functions are defined once", count(patched, "function nexusUseEffortBridge(") === 1 && count(patched, "function nexusUseDefaultsBridge(") === 1);
    if (profile.webview.head) {
      check("webview: the bridge is placed once, at the start of the hook's module", count(patched, profile.webview.head + profile.webview.prelude) === 1);
      // A bridge placed in another module parses but throws "is not defined" when the hook renders, so every name the
      // calls use must resolve. TypeScript's checker proves it; without TypeScript the check fails.
      let resolved = false;
      try {
        const ts = require(path.join(out, "..", "node_modules", "typescript"));
        const scope = inside(path.join(work, relative + ".scope.js")); fs.writeFileSync(scope, patched);
        const program = ts.createProgram([scope], { allowJs: true, checkJs: true, noEmit: true, noLib: true, skipLibCheck: true });
        const names = ["nexusUseEffortBridge", "nexusUseDefaultsBridge", "nexusUseModelCatalog", "nexusInitVscode", "nexusVscode"];
        resolved = !ts.getPreEmitDiagnostics(program).some((d) => d.code === 2304 && names.some((n) => ts.flattenDiagnosticMessageText(d.messageText, " ").includes("'" + n + "'")));
      } catch { resolved = false; }
      check("webview: every bridge name the calls use resolves in the hook's module", resolved);
    }
  }
  if (vendor === "cursor") {
    check("workbench: both actions are registered once, before the model action", count(patched, "nexusHubSettings.cursor.applyEffort") === 1 && count(patched, "nexusHubSettings.cursor.applyFastMode") === 1);
    const product = fs.readFileSync(path.join(work, "product.json"), "utf8");
    const digest = (text) => require("node:crypto").createHash("sha256").update(text).digest("hex");
    check("product: the integrity entry of the workbench is updated and no other", !refuses(() => cursor.cursorProductManifest(product, digest(patched), digest(original))));
  }
}
if (vendor === "codex") {
  // The menu recipe is applied to a copy of the manifest and its output is read back, so a menu-only candidate is checked on a patched copy too.
  let patchedManifest = null;
  try {
    patchedManifest = JSON.parse(patch.codexTabManifest(fs.readFileSync(inside(path.join(work, "package.json")), "utf8")));
    fs.writeFileSync(inside(path.join(work, "package.json.patched.json")), JSON.stringify(patchedManifest));
  } catch { patchedManifest = null; }
  check("manifest: the tab menu recipe applies to a copy of package.json", patchedManifest !== null);
  const title = patchedManifest?.contributes?.menus?.["editor/title"] ?? [], commands = patchedManifest?.contributes?.commands ?? [];
  check("manifest: the patched copy adds the Nexus route once and gates the vendor button behind it", commands.filter((entry) => entry.command === "nexusHubSettings.openCodex").length === 1 && title.filter((entry) => entry.command === "nexusHubSettings.openCodex").length === 1 && title.some((entry) => entry.command === "chatgpt.openSidebar" && String(entry.when).startsWith("!nexusHubSettings.enabled")));
}
process.stdout.write(JSON.stringify({ checks }));
"""


def _run_node(arguments: list[str], timeout: int = 600) -> subprocess.CompletedProcess[str]:
    """Run Node without a console window (Windows) and without a shell."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(["node", *arguments], capture_output=True, text=True, timeout=timeout, check=False, creationflags=flags)


def _compiled() -> Path:
    out = EXTENSION / "out"
    if not (out / "vendorUiPatch.js").is_file():
        raise AnchorError("verify.compiled-extension", "run `npm ci` and `npm run compile` in extensions/nexus-hub-settings first")
    return out


def _node_request(work: Path, request: dict[str, Any]) -> dict[str, Any]:
    (work / "request.json").write_text(json.dumps(request), encoding="utf-8")
    result = _run_node(["-e", VERIFY_JS, str(_compiled()), str(work), str(work / "request.json")])
    if result.returncode != 0:
        lines = (result.stderr or "").strip().splitlines()
        raise AnchorError("verify.apply", lines[-1] if lines else "the patch could not be applied to the copy")
    return dict(json.loads(result.stdout))


def recipe_inventory() -> dict[str, list[dict[str, Any]]]:
    """Versions and file hashes of the recipes the extension already has."""
    with tempfile.TemporaryDirectory(prefix="vendor-qualify-") as folder:
        return dict(_node_request(Path(folder), {"inventory": True})["recipes"])


def copy_path(work: Path, relative: str) -> Path:
    """Where a file of the build goes in the working copy; a name that would leave the copy is refused before any write."""
    base, destination = work.resolve(), (work / relative).resolve()
    if ".." in relative or "\\" in relative or destination == base or not destination.is_relative_to(base):
        raise AnchorError("bundle.files", f"{relative!r} is not a path inside the build")
    return destination


def verify(bundle: Bundle, candidate: Candidate) -> list[dict[str, Any]]:
    """Apply the candidate to a copy of the build, syntax-check it and run the recipe checks."""
    with tempfile.TemporaryDirectory(prefix="vendor-qualify-") as folder:
        work = Path(folder).resolve()
        for relative in [*candidate.files, "package.json", *(["product.json"] if candidate.vendor == "cursor" else [])]:
            if relative not in bundle.files:
                raise AnchorError("bundle.files", f"{relative} is missing")
            destination = copy_path(work, relative)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(bundle.files[relative])
        exact = [relative for relative in candidate.files if relative != MANIFEST] if VENDORS[candidate.vendor].exact_recipe in candidate.recipes else []
        checks = list(_node_request(work, {"vendor": candidate.vendor, "profile": candidate.profile, "files": exact})["checks"])
    failed = [item["name"] for item in checks if not item["ok"]]
    if failed:
        raise AnchorError("verify.recipe-test", failed[0])
    return checks


# --------------------------------------------------------------------------- #
#  Writing a candidate into the repository
# --------------------------------------------------------------------------- #

PROFILE_TYPES = {"claude": "ClaudeProfile", "codex": "CodexProfile", "cursor": "CursorNames"}


def constant_name(vendor: str, version: str) -> str:
    return f"{vendor.upper()}_{re.sub(r'[^0-9A-Za-z]+', '_', version)}"


def render_profile(candidate: Candidate) -> str:
    """The profile as a constant in `vendorUiPatch.ts` form. Every value is a JSON string literal, never raw text."""
    body = json.dumps(candidate.profile, indent=2, ensure_ascii=True)
    header = f"// Proposed by scripts/vendor_qualify.py from the {candidate.source} package for {candidate.target}; reviewed before merge."
    return f"{header}\nconst {constant_name(candidate.vendor, candidate.version)}: {PROFILE_TYPES[candidate.vendor]} = {body};\n"


def exact_files(files: dict[str, str]) -> dict[str, str]:
    """The files of the exact recipe: the list also names the manifest for the Codex menu recipe, which is not an adapter file."""
    return {relative: digest for relative, digest in files.items() if relative != MANIFEST}


def files_agree(listed: dict[str, str], proposed: dict[str, str]) -> bool:
    """Two entries for one build agree when the adapter files are the same and any manifest hash both name is the same."""
    manifest_same = listed.get(MANIFEST, proposed.get(MANIFEST)) == proposed.get(MANIFEST, listed.get(MANIFEST))
    return exact_files(listed) == exact_files(proposed) and manifest_same


def render_recipe(candidate: Candidate) -> str:
    files = json.dumps(exact_files(candidate.files), ensure_ascii=True)
    return f"    {{ version: {json.dumps(candidate.version)}, files: {files}, {candidate.vendor}: {constant_name(candidate.vendor, candidate.version)} }},\n"


def list_entry(candidate: Candidate) -> dict[str, Any]:
    return {"vendor": candidate.vendor, "version": candidate.version, "source": candidate.source, "target": candidate.target,
            "files": candidate.files, "recipes": candidate.recipes}


def _recipe_files(vendor: str, names: set[str], recipes: list[str]) -> bool:
    """A list entry names exactly the files the passed recipes change, and no other path: the exact recipe's files and, for the
    Codex menu recipe, the whole manifest."""
    menu = bool(VENDORS[vendor].extra_recipes) and VENDORS[vendor].extra_recipes[0] in recipes
    exact = VENDORS[vendor].exact_recipe in recipes
    rest = names - ({MANIFEST} if menu else set())
    if MANIFEST in names and not menu:
        return False
    if not exact:
        return not rest and menu
    if vendor == "claude":
        return rest == {"extension.js", "webview/index.js"}
    if vendor == "cursor":
        return rest == {CURSOR_WORKBENCH}
    assets = rest - {"out/extension.js"}
    return "out/extension.js" in rest and len(assets) == 1 and all(wanted_member("codex", name) and ASSET.fullmatch(name) for name in assets)


def parse_candidate(data: Any) -> Candidate:
    """Validate a candidate file. It is data from an unprivileged job, so every field is checked before use."""
    if not isinstance(data, dict) or data.get("schema") != 1 or data.get("vendor") not in VENDORS:
        raise ValueError("the candidate file is not valid")
    vendor = VENDORS[data["vendor"]]
    files, recipes, profile = data.get("files"), data.get("recipes"), data.get("profile")
    texts = [data.get("version"), data.get("source"), data.get("target")]
    if not all(isinstance(item, str) and FIELD.fullmatch(item) and ".." not in item for item in texts) or not valid_version(data.get("version")):
        raise ValueError("the candidate's version, source or target is not valid")
    if not isinstance(files, dict) or not files or not all(isinstance(key, str) and re.fullmatch(r"[\w./-]{1,200}", key) and ".." not in key
                                                          and isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) for key, value in files.items()):
        raise ValueError("the candidate's file hashes are not valid")
    canonical = [vendor.exact_recipe, *vendor.extra_recipes]
    if not isinstance(recipes, list) or not recipes or any(recipe not in canonical for recipe in recipes) or recipes != [item for item in canonical if item in recipes] or not isinstance(profile, dict):
        raise ValueError("the candidate's recipes or profile are not valid")
    if not _recipe_files(data["vendor"], set(files), recipes):
        raise ValueError("the candidate's files are not the files this vendor's recipe changes")
    if vendor.exact_recipe in recipes:
        try:
            _check_names(profile)
        except AnchorError as error:
            raise ValueError(str(error)) from error
        _check_code_fields(data["vendor"], profile)
    elif profile:
        raise ValueError("a candidate without the exact recipe carries no profile")
    return Candidate(data["vendor"], data["version"], data["source"], data["target"], profile, dict(files), list(recipes))


def apply_candidate(candidate: Candidate, patch_source: Path = PATCH_SOURCE, qualified_list: Path = QUALIFIED_LIST) -> list[str]:
    """Add the profile and the list entry. Returns what changed; an entry that is already present changes nothing."""
    changed: list[str] = []
    exact = VENDORS[candidate.vendor].exact_recipe in candidate.recipes
    listed = json.loads(qualified_list.read_text(encoding="utf-8"))
    entry = list_entry(candidate)
    same_build = [item for item in listed["builds"] if item["vendor"] == candidate.vendor and item["version"] == candidate.version]
    # A build listed with fewer recipes, for example the menu alone, is replaced when a later candidate carries more recipes and the
    # same manifest hash. The earlier entry is not a conflict: it names the same build.
    upgraded = [item for item in same_build if _is_upgrade(item, candidate)]
    if any(not files_agree(item["files"], candidate.files) for item in same_build if item not in upgraded and (exact or MANIFEST in item["files"])):
        raise ValueError(f"{candidate.vendor} {candidate.version} is already listed with different files")
    source = patch_source.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in source else "\n"
    source = source.replace("\r\n", "\n")
    if exact and f'version: {json.dumps(candidate.version)},' not in _recipe_block(source, candidate.vendor):
        profiles, recipes = "// vendor-qualify:profiles\n", f"    // vendor-qualify:{candidate.vendor}-recipes\n"
        if source.count(profiles) != 1 or source.count(recipes) != 1:
            raise ValueError("the insertion markers in vendorUiPatch.ts are missing or repeated")
        source = source.replace(profiles, render_profile(candidate) + profiles).replace(recipes, render_recipe(candidate) + recipes)
        patch_source.write_text(source.replace("\n", newline), encoding="utf-8", newline="")
        changed.append(patch_source.name)
    replaced = [item for item in upgraded if item.get("source") == candidate.source and item.get("target") == candidate.target]
    if replaced:
        listed["builds"][listed["builds"].index(replaced[0])] = entry
        for stale in replaced[1:]:
            listed["builds"].remove(stale)
        qualified_list.write_text(json.dumps(listed, indent=2) + "\n", encoding="utf-8", newline="\n")
        changed.append(qualified_list.name)
    elif not any(item.get("source") == candidate.source and item.get("target") == candidate.target for item in same_build):
        listed["builds"].append(entry)
        qualified_list.write_text(json.dumps(listed, indent=2) + "\n", encoding="utf-8", newline="\n")
        changed.append(qualified_list.name)
    return changed


def _is_upgrade(item: dict[str, Any], candidate: Candidate) -> bool:
    """True when a listed entry's recipes are a strict subset of the candidate's and both name the same manifest hash."""
    recipes = item.get("recipes")
    files = item.get("files", {})
    return (isinstance(recipes, list) and bool(recipes) and set(recipes) < set(candidate.recipes)
            and MANIFEST in files and files[MANIFEST] == candidate.files.get(MANIFEST))


def _recipe_block(source: str, vendor: str) -> str:
    start = source.index("export const UI_RECIPES")
    block = source[start:source.index("};", start)]
    marker = f"// vendor-qualify:{vendor}-recipes"
    return block[block.index(f"  {vendor}: ["):block.index(marker)] if marker in block else block


# --------------------------------------------------------------------------- #
#  Command line
# --------------------------------------------------------------------------- #


def qualify(bundle: Bundle, verifier: Callable[[Bundle, Candidate], list[dict[str, Any]]] = verify,
            inventory: Callable[[], dict[str, list[dict[str, Any]]]] = recipe_inventory) -> dict[str, Any]:
    """Derive, check and report on one build. The report always says which build was read."""
    report: dict[str, Any] = {"vendor": bundle.vendor, "source": bundle.source, "target": bundle.target, "version": bundle.version}
    try:
        candidate = derive(bundle)
        known = [recipe for recipe in inventory().get(bundle.vendor, []) if recipe["version"] == bundle.version]
        if known and VENDORS[bundle.vendor].exact_recipe in candidate.recipes and known[0]["files"] != exact_files(candidate.files):
            raise AnchorError("list.version", "this version is already qualified with different files")
        report["checks"] = verifier(bundle, candidate)
    except NoRecipeError as error:
        return {**report, "status": "failed", "anchor": error.anchor, "detail": error.detail, **({"recipes": error.failures} if len(error.failures) > 1 else {})}
    except AnchorError as error:
        return {**report, "status": "failed", "anchor": error.anchor, "detail": error.detail}
    return {**report, "status": "already-qualified" if known else "qualified", "candidate": candidate.as_json(),
            **({"failed_recipes": candidate.failed} if candidate.failed else {})}


def describe(report: dict[str, Any]) -> str:
    """The report in plain lines, for a log, a pull request body or an issue."""
    head = f"{VENDORS[report['vendor']].label} {report.get('version', 'unknown version')} ({report['source']}, {report['target']})"
    if report["status"] == "fetch-failed":
        return f"{head}: fetch-failed. {report['detail']}"
    if report["status"] == "failed":
        recipes = "".join(f" Recipe `{item['recipe']}` failed at `{item['anchor']}`: {item['detail']}." for item in report.get("recipes", []))
        return f"{head}: not qualified. Anchor `{report['anchor']}`: {report['detail']}.{recipes} No candidate was written."
    passed = sum(1 for item in report["checks"] if item["ok"])
    state = "already qualified" if report["status"] == "already-qualified" else "candidate ready"
    names = f" for {', '.join('`' + recipe + '`' for recipe in report['candidate']['recipes'])}" if report.get("failed_recipes") else ""
    scope = "on a patched copy" if VENDORS[report["vendor"]].exact_recipe in report["candidate"]["recipes"] else "on a patched copy of the manifest; no adapter file was checked"
    lines = [f"{head}: {state}{names}. {passed} of {len(report['checks'])} checks passed {scope}."]
    lines += [f"  Recipe `{item['recipe']}` is not in the candidate: anchor `{item['anchor']}`: {item['detail']}." for item in report.get("failed_recipes", [])]
    return "\n".join(lines)


def code_span(value: Any, limit: int = 200) -> str:
    """Text from a report as a Markdown code span: printable ASCII only, no backtick, one line, bounded."""
    cleaned = "".join(char if 32 <= ord(char) < 127 and char != "`" else " " for char in str(value))
    return f"`{' '.join(cleaned.split())[:limit] or 'unknown'}`"


def field_span(value: Any) -> str:
    """A version, registry, target or anchor name as a code span, or `invalid` when it is not one."""
    return code_span(value) if isinstance(value, str) and FIELD.fullmatch(value) else "`invalid`"


def applied_candidates(paths: list[Path]) -> list[Candidate]:
    """The candidates of one vendor, each validated the same way `--apply` validates it."""
    candidates = [parse_candidate(json.loads(path.read_text(encoding="utf-8"))) for path in paths]
    if not candidates or len({candidate.vendor for candidate in candidates}) != 1:
        raise ValueError("the candidate files are not of one vendor")
    return candidates


def applied_version(candidates: list[Candidate]) -> str:
    """The versions of the applied candidates, for a branch name and a title."""
    return "+".join(sorted({candidate.version for candidate in candidates}))


def applied_summary(candidates: list[Candidate]) -> list[str]:
    return [f"- {VENDORS[candidate.vendor].label} {field_span(candidate.version)} ({field_span(candidate.source)}, {field_span(candidate.target)}): "
            f"{len(candidate.files)} listed file(s), recipes {', '.join(field_span(recipe) for recipe in candidate.recipes)}" for candidate in candidates]


def failed_summary(folder: Path, vendor: str) -> list[str]:
    """One line per build of a vendor that failed qualification. Reports come from the unprivileged job, so nothing in them is trusted."""
    lines: list[str] = []
    for path in sorted(folder.glob(f"{vendor}-*.report.json")):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(report, dict) and report.get("status") == "failed":
            recipes = report.get("recipes") if isinstance(report.get("recipes"), list) else []
            head = f"- {field_span(report.get('version'))} ({field_span(report.get('source'))}, {field_span(report.get('target'))}): "
            if recipes:
                lines.extend(f"{head}recipe {field_span(item.get('recipe'))}, anchor {field_span(item.get('anchor'))}: {code_span(item.get('detail', ''))}" for item in recipes if isinstance(item, dict))
            else:
                lines.append(f"{head}anchor {field_span(report.get('anchor'))}: {code_span(report.get('detail', ''))}")
    return lines


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Propose and test an adapter profile for a new vendor build.")
    parser.add_argument("--vendor", choices=sorted(VENDORS))
    parser.add_argument("--source", choices=SOURCES, default="marketplace", help="registry to fetch from (ignored with --bundle)")
    parser.add_argument("--target", choices=TARGETS, default="win32-x64", help="platform target of the package")
    parser.add_argument("--bundle", type=Path, help="a vendor extension folder, a .vsix file, or the Cursor resources/app folder")
    parser.add_argument("--out", type=Path, help="folder for the report and, when qualified, the candidate")
    parser.add_argument("--dry-run", action="store_true", help="print the build found, the candidate and the test result; write nothing")
    parser.add_argument("--apply", type=Path, metavar="CANDIDATE", help="write a candidate file into the repository; runs no vendor code")
    parser.add_argument("--applied-version", type=Path, nargs="+", metavar="CANDIDATE", help="print the versions of validated candidate files, for a branch name")
    parser.add_argument("--applied-summary", type=Path, nargs="+", metavar="CANDIDATE", help="print one Markdown line per validated candidate file")
    parser.add_argument("--failed-summary", nargs=2, metavar=("FOLDER", "VENDOR"), help="print one Markdown line per failed report of VENDOR in FOLDER")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    return parser


def _apply(path: Path) -> int:
    try:
        candidate = parse_candidate(json.loads(path.read_text(encoding="utf-8")))
        changed = apply_candidate(candidate)
    except (OSError, ValueError, KeyError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return EXIT_FAILED
    print(f"{VENDORS[candidate.vendor].label} {candidate.version}: " + (f"updated {', '.join(changed)}" if changed else "already present; nothing changed"))
    return EXIT_OK


def _read(args: argparse.Namespace) -> Bundle | dict[str, Any]:
    source = "cursor-app" if args.vendor == "cursor" else args.source
    base = {"vendor": args.vendor, "source": source, "target": args.target}
    try:
        if args.bundle is not None:
            return load_bundle(args.vendor, args.bundle, source, args.target)
        if args.vendor == "cursor":
            return {**base, "status": "failed", "anchor": "bundle.path", "detail": "Cursor has no registry package; pass --bundle with its resources/app folder"}
        return fetch_bundle(args.vendor, source, args.target)
    except FetchError as error:
        return {**base, "status": "fetch-failed", "detail": str(error)}
    except (AnchorError, OSError, KeyError, ValueError) as error:
        anchor = error.anchor if isinstance(error, AnchorError) else "bundle.files"
        detail = error.detail if isinstance(error, AnchorError) else str(error)
        return {**base, "status": "failed", "anchor": anchor, "detail": detail}


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.apply is not None:
        return _apply(args.apply)
    if args.applied_version is not None or args.applied_summary is not None:
        try:
            candidates = applied_candidates(args.applied_version or args.applied_summary)
        except (OSError, ValueError, KeyError) as error:
            print(f"ERROR: {error}", file=sys.stderr)
            return EXIT_FAILED
        print(applied_version(candidates) if args.applied_version is not None else "\n".join(applied_summary(candidates)))
        return EXIT_OK
    if args.failed_summary is not None:
        if args.failed_summary[1] not in VENDORS:
            print("ERROR: the vendor is not known", file=sys.stderr)
            return EXIT_USAGE
        print("\n".join(failed_summary(Path(args.failed_summary[0]), args.failed_summary[1])))
        return EXIT_OK
    if args.vendor is None:
        print("ERROR: --vendor is required", file=sys.stderr)
        return EXIT_USAGE
    read = _read(args)
    report = qualify(read) if isinstance(read, Bundle) else read
    if args.out is not None and not args.dry_run:
        args.out.mkdir(parents=True, exist_ok=True)
        stem = f"{report['vendor']}-{report['source']}-{report['target']}"
        (args.out / f"{stem}.report.json").write_text(json.dumps({key: value for key, value in report.items() if key != "candidate"}, indent=2) + "\n", encoding="utf-8")
        if report["status"] == "qualified":
            (args.out / f"{stem}.json").write_text(json.dumps(report["candidate"], indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2) if args.json else describe(report))
    if args.dry_run and not args.json and "candidate" in report and VENDORS[report["vendor"]].exact_recipe in report["candidate"]["recipes"]:
        print(render_profile(parse_candidate(report["candidate"])), end="")
    return EXIT_FETCH_FAILED if report["status"] == "fetch-failed" else EXIT_FAILED if report["status"] == "failed" else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
