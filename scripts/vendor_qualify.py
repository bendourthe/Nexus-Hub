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
ALLOWED_HOSTS = ("marketplace.visualstudio.com", "open-vsx.org")
USER_AGENT = "nexus-hub-vendor-qualify"
IDENT = r"[$\w]+"
NAME = re.compile(r"^[$\w]+$")
CURSOR_WORKBENCH = "out/vs/workbench/workbench.desktop.main.js"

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
        return self.files[relative].decode("utf-8")


@dataclass
class Candidate:
    """A complete proposal for one build: the profile and the list entry."""

    vendor: str
    version: str
    source: str
    target: str
    profile: dict[str, Any]
    files: dict[str, str]
    recipes: list[str]

    def as_json(self) -> dict[str, Any]:
        return {"schema": 1, "vendor": self.vendor, "version": self.version, "source": self.source, "target": self.target,
                "profile": self.profile, "files": self.files, "recipes": self.recipes}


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


def _codex_host(host: str) -> dict[str, Any]:
    tail = unique(rf"{IDENT}\(\)\.warning\(\"Desktop bridge init failed\",\{{safe:\{{\}},sensitive:\{{error:{IDENT}\}}\}}\)\}}\}}\)\(\)\}}",
                  host, "codex.host.activation-end").group(0)
    provider = single_name(rf"(?<![$\w.])({IDENT})\.triggerNewChatViaWebview\(\)", host, "codex.host.webview-provider")
    connection = single_name(rf"(?<![$\w.])({IDENT})\.startCodexProcess\(", host, "codex.host.connection", exclude=("this",))
    panel = unique(rf"async createNewPanel\(\)\{{let {IDENT}=({IDENT})\(\"/extension/panel/new\"\),[^}}]*\{{viewColumn:{IDENT},preserveFocus:!1,preview:!1\}}\)\}}",
                   host, "codex.host.new-panel")
    aliases = re.findall(rf"var ({IDENT})=require\(\"node:crypto\"\);", host)
    alias = next((name for name in aliases if f"(0,{name}.randomUUID)" in host), None)
    if alias is None:
        raise AnchorError("codex.host.crypto", "no node:crypto alias with randomUUID")
    route = f'{panel.group(1)}("/extension/panel/new")'
    return {"host": provider, "conn": connection, "tail": tail,
            "panel": {"original": panel.group(0), "unique": panel.group(0).replace(route, f'{panel.group(1)}("/extension/panel/new?nexus="+(0,{alias}.randomUUID)())')}}


def _codex_webview_names(host: str) -> dict[str, str]:
    sig = unique(rf"async initializeWebview\(({IDENT}),({IDENT}),({IDENT}),({IDENT})\)\{{let ({IDENT})=", host, "codex.host.initialize-webview")
    webview, role, dispose, ready, local = sig.groups()
    message = unique(rf"let ({IDENT})={re.escape(webview)}\.onDidReceiveMessage\(({IDENT})=>\{{if\(({IDENT})\.markMessageReceived\(\)",
                     host, "codex.host.webview-messages")
    subscription, incoming, watchdog = message.groups()
    html = unique(rf"this\.subscriptions\.push\({re.escape(subscription)},{re.escape(dispose)}\(\(\)=>\{{{re.escape(watchdog)}\.dispose\(\),"
                  rf"this\.chunkedMessageSender\.dispose\({re.escape(webview)}\)\}}\)\),{re.escape(webview)}\.html=(.{{1,160}}?),{re.escape(watchdog)}\.start\(\)",
                  host, "codex.host.webview-html")
    return {"webview": webview, "role": role, "dispose": dispose, "ready": ready, "local": local, "message": incoming,
            "watchdog": watchdog, "subscription": subscription, "html": html.group(1)}


HOOK_ANCHOR = (rf"let ({IDENT});return ({IDENT})\[\d+\]!==({IDENT})\|\|\2\[\d+\]!==({IDENT})\|\|\2\[\d+\]!==({IDENT})\|\|\2\[\d+\]!==({IDENT})\?"
               rf"(?=\(\1=\{{\.\.\.\5,modelSettings:\3,setModelAndReasoningEffortForNextTurn:\6,setModelAndReasoningEffort:\4\}})")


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
    arguments = f"{settings},{select},{host_id.group(1)},{session.group(1)}"
    return {"anchor": hook.group(0), "calls": f"nexusUseEffortBridge({arguments});nexusUseDefaultsBridge({arguments},{next_turn},{draft.group(1)});",
            "hook": {"react": react, "query": query}, "tracker": {"react": react, "init": f"{bridge.group(1)}()", "vscode": bridge.group(2)}, "prelude": ""}


def codex_webview_asset(bundle: Bundle) -> str:
    """The one webview asset that holds the model settings hook."""
    assets = sorted(name for name in bundle.files if re.fullmatch(r"webview/assets/(app-initial|use-model-settings)-[^/]*\.js", name))
    holders = [name for name in assets if re.search(HOOK_ANCHOR, bundle.text(name))]
    if len(holders) != 1:
        raise AnchorError("codex.webview.asset", "not found" if not holders else f"ambiguous ({len(holders)} files)")
    return holders[0]


def derive_codex(bundle: Bundle) -> dict[str, Any]:
    """Names of one Codex build, in `CodexProfile` form."""
    host = bundle.text("out/extension.js")
    profile = _codex_host(host)
    profile["webviewNames"] = _codex_webview_names(host)
    profile["webview"] = _codex_webview(bundle.text(codex_webview_asset(bundle)))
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


def derive(bundle: Bundle) -> Candidate:
    """Locate every anchor of the vendor's recipes; raise AnchorError rather than return a partial candidate."""
    vendor = VENDORS[bundle.vendor]
    if bundle.vendor == "claude":
        profile, changed = derive_claude(bundle), ["extension.js", "webview/index.js"]
    elif bundle.vendor == "codex":
        profile, changed = derive_codex(bundle), ["out/extension.js", codex_webview_asset(bundle)]
    else:
        profile, changed = derive_cursor(bundle), [CURSOR_WORKBENCH]
    _check_names(profile)
    files = {relative: sha256(bundle.files[relative]) for relative in changed}
    return Candidate(bundle.vendor, bundle.version, bundle.source, bundle.target, profile, files, [vendor.exact_recipe, *vendor.extra_recipes])


NAME_KEYS = {"comms", "config", "applied", "next", "host", "conn", "webview", "role", "dispose", "ready", "local", "message", "watchdog",
             "subscription", "react", "query", "vscode", "register", "base", "modelService", "dataService", "variant"}


def _check_names(value: Any, key: str = "") -> None:
    """Every derived identifier must be a plain identifier: nothing else is ever placed in generated code as a name."""
    if isinstance(value, dict):
        for name, item in value.items():
            _check_names(item, name)
    elif key in NAME_KEYS and not (isinstance(value, str) and NAME.match(value)):
        raise AnchorError(f"name.{key}", "the derived name is not a plain identifier")


# --------------------------------------------------------------------------- #
#  Reading a build
# --------------------------------------------------------------------------- #


class RangeReader(io.RawIOBase):
    """A read-only file over HTTP range requests, so a few members of a large package can be read without downloading it."""

    def __init__(self, url: str, opener: Callable[..., Any] = urllib.request.urlopen) -> None:
        self.url, self.pos, self._open = url, 0, opener
        with self._open(urllib.request.Request(url, headers={"Range": "bytes=0-0", "User-Agent": USER_AGENT}), timeout=60) as response:
            content_range = response.headers.get("Content-Range", "")
        match = re.fullmatch(r"bytes 0-0/(\d+)", content_range.strip())
        if not match:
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

    def readinto(self, buffer: Any) -> int:
        if not len(buffer) or self.pos >= self.size:
            return 0
        end = min(self.size, self.pos + len(buffer)) - 1
        request = urllib.request.Request(self.url, headers={"Range": f"bytes={self.pos}-{end}", "User-Agent": USER_AGENT})
        with self._open(request, timeout=120) as response:
            data = response.read()
        buffer[: len(data)] = data
        self.pos += len(data)
        return len(data)


def wanted_member(vendor: str, relative: str) -> bool:
    if relative == "package.json":
        return True
    if vendor == "claude":
        return relative in ("extension.js", "webview/index.js")
    return relative == "out/extension.js" or re.fullmatch(r"webview/assets/(app-initial|use-model-settings)-[^/]*\.js", relative) is not None


def read_archive(vendor: str, archive: zipfile.ZipFile) -> dict[str, bytes]:
    """The members of a `.vsix` this script needs. Nothing is extracted to disk and nothing in it is run."""
    files: dict[str, bytes] = {}
    for name in archive.namelist():
        relative = name.removeprefix("extension/")
        if name.startswith("extension/") and wanted_member(vendor, relative):
            if archive.getinfo(name).file_size > 64 * 1024 * 1024:
                raise FetchError(f"{relative} is larger than this script reads")
            files[relative] = archive.read(name)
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
        if vendor == "codex" and assets.is_dir():
            candidates += [f"webview/assets/{item.name}" for item in assets.iterdir() if wanted_member(vendor, f"webview/assets/{item.name}")]
        files = {relative: (path / relative).read_bytes() for relative in candidates if (path / relative).is_file()}
    else:
        with zipfile.ZipFile(path) as archive:
            files = read_archive(vendor, archive)
    return _bundle(vendor, files, source, target)


def _bundle(vendor: str, files: dict[str, bytes], source: str, target: str) -> Bundle:
    if "package.json" not in files or VENDORS[vendor].host not in files:
        raise AnchorError("bundle.files", f"{VENDORS[vendor].host} or package.json is missing")
    return Bundle(vendor, manifest_version(vendor, files), source, target, files)


def _get_json(url: str, opener: Callable[..., Any], data: bytes | None = None) -> Any:
    host = urllib.parse.urlparse(url).hostname or ""
    if urllib.parse.urlparse(url).scheme != "https" or host not in ALLOWED_HOSTS:
        raise FetchError(f"{host} is not a registry this script reads")
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json;api-version=3.0-preview.1", "Content-Type": "application/json"}
    with opener(urllib.request.Request(url, data=data, headers=headers), timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def newest_package(vendor: str, source: str, target: str, opener: Callable[..., Any] = urllib.request.urlopen) -> tuple[str, str]:
    """(version, download address) of the newest package of a vendor for one registry and platform target."""
    info = VENDORS[vendor]
    if source == "open-vsx":
        data = _get_json(f"https://open-vsx.org/api/{info.publisher}/{info.name}/{target}/latest", opener)
        address = data.get("files", {}).get("download")
        if not isinstance(data.get("version"), str) or not isinstance(address, str):
            raise FetchError("Open VSX returned no package for this target")
        return data["version"], address
    query = {"filters": [{"criteria": [{"filterType": 7, "value": f"{info.publisher}.{info.name}"}], "pageSize": 1}], "flags": 131}
    data = _get_json("https://marketplace.visualstudio.com/_apis/public/gallery/extensionquery", opener, json.dumps(query).encode("utf-8"))
    for version in data["results"][0]["extensions"][0]["versions"]:
        if version.get("targetPlatform") == target and isinstance(version.get("assetUri"), str):
            return version["version"], version["assetUri"] + "/Microsoft.VisualStudio.Services.VSIXPackage"
    raise FetchError("the Marketplace returned no package for this target")


def fetch_bundle(vendor: str, source: str, target: str, opener: Callable[..., Any] = urllib.request.urlopen, attempts: int = 3,
                 wait: Callable[[float], None] = time.sleep) -> Bundle:
    """Fetch the newest build. A failed download is retried twice, then reported as fetch-failed."""
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            _, address = newest_package(vendor, source, target, opener)
            reader = io.BufferedReader(RangeReader(address, opener), buffer_size=1 << 20)
            with zipfile.ZipFile(reader) as archive:
                return _bundle(vendor, read_archive(vendor, archive), source, target)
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
const count = (text, needle) => text.split(needle).length - 1;
const refuses = (work) => { try { work(); return false; } catch { return true; } };
for (const relative of files) {
  const original = fs.readFileSync(path.join(work, relative), "utf8");
  const apply = (text) => vendor === "claude" ? patch.patchClaude(profile, relative, text) : vendor === "codex" ? patch.patchCodex(profile, relative, text)
    : cursor.patchCursorWorkbench(text, profile, require("node:crypto").createHash("sha256").update(text).digest("hex"));
  const patched = apply(original);
  const module = vendor === "codex" && relative.startsWith("webview/");
  const copy = path.join(work, relative + (module ? ".patched.mjs" : ".patched.js"));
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
  }
  if (vendor === "cursor") {
    check("workbench: both actions are registered once, before the model action", count(patched, "nexusHubSettings.cursor.applyEffort") === 1 && count(patched, "nexusHubSettings.cursor.applyFastMode") === 1);
    const product = fs.readFileSync(path.join(work, "product.json"), "utf8");
    const digest = (text) => require("node:crypto").createHash("sha256").update(text).digest("hex");
    check("product: the integrity entry of the workbench is updated and no other", !refuses(() => cursor.cursorProductManifest(product, digest(patched), digest(original))));
  }
}
if (vendor === "codex") { check("manifest: the tab menu recipe applies", !refuses(() => patch.codexTabManifest(fs.readFileSync(path.join(work, "package.json"), "utf8")))); }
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


def verify(bundle: Bundle, candidate: Candidate) -> list[dict[str, Any]]:
    """Apply the candidate to a copy of the build, syntax-check it and run the recipe checks."""
    with tempfile.TemporaryDirectory(prefix="vendor-qualify-") as folder:
        work = Path(folder)
        for relative in [*candidate.files, "package.json", *(["product.json"] if candidate.vendor == "cursor" else [])]:
            if relative not in bundle.files:
                raise AnchorError("bundle.files", f"{relative} is missing")
            (work / relative).parent.mkdir(parents=True, exist_ok=True)
            (work / relative).write_bytes(bundle.files[relative])
        checks = list(_node_request(work, {"vendor": candidate.vendor, "profile": candidate.profile, "files": list(candidate.files)})["checks"])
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


def render_recipe(candidate: Candidate) -> str:
    files = json.dumps(candidate.files, ensure_ascii=True)
    return f"    {{ version: {json.dumps(candidate.version)}, files: {files}, {candidate.vendor}: {constant_name(candidate.vendor, candidate.version)} }},\n"


def list_entry(candidate: Candidate) -> dict[str, Any]:
    return {"vendor": candidate.vendor, "version": candidate.version, "source": candidate.source, "target": candidate.target,
            "files": candidate.files, "recipes": candidate.recipes}


def parse_candidate(data: Any) -> Candidate:
    """Validate a candidate file. It is data from an unprivileged job, so every field is checked before use."""
    if not isinstance(data, dict) or data.get("schema") != 1 or data.get("vendor") not in VENDORS:
        raise ValueError("the candidate file is not valid")
    vendor = VENDORS[data["vendor"]]
    files, recipes, profile = data.get("files"), data.get("recipes"), data.get("profile")
    texts = [data.get("version"), data.get("source"), data.get("target")]
    if not all(isinstance(item, str) and re.fullmatch(r"[\w.+-]{1,64}", item) for item in texts):
        raise ValueError("the candidate's version, source or target is not valid")
    if not isinstance(files, dict) or not files or not all(isinstance(key, str) and re.fullmatch(r"[\w./-]{1,200}", key) and ".." not in key
                                                          and isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) for key, value in files.items()):
        raise ValueError("the candidate's file hashes are not valid")
    if recipes != [vendor.exact_recipe, *vendor.extra_recipes] or not isinstance(profile, dict):
        raise ValueError("the candidate's recipes or profile are not valid")
    try:
        _check_names(profile)
    except AnchorError as error:
        raise ValueError(str(error)) from error
    return Candidate(data["vendor"], data["version"], data["source"], data["target"], profile, dict(files), list(recipes))


def apply_candidate(candidate: Candidate, patch_source: Path = PATCH_SOURCE, qualified_list: Path = QUALIFIED_LIST) -> list[str]:
    """Add the profile and the list entry. Returns what changed; an entry that is already present changes nothing."""
    changed: list[str] = []
    listed = json.loads(qualified_list.read_text(encoding="utf-8"))
    entry = list_entry(candidate)
    same_build = [item for item in listed["builds"] if item["vendor"] == candidate.vendor and item["version"] == candidate.version]
    if any(item["files"] != candidate.files for item in same_build):
        raise ValueError(f"{candidate.vendor} {candidate.version} is already listed with different files")
    source = patch_source.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in source else "\n"
    source = source.replace("\r\n", "\n")
    if f'version: {json.dumps(candidate.version)},' not in _recipe_block(source, candidate.vendor):
        profiles, recipes = "// vendor-qualify:profiles\n", f"    // vendor-qualify:{candidate.vendor}-recipes\n"
        if source.count(profiles) != 1 or source.count(recipes) != 1:
            raise ValueError("the insertion markers in vendorUiPatch.ts are missing or repeated")
        source = source.replace(profiles, render_profile(candidate) + profiles).replace(recipes, render_recipe(candidate) + recipes)
        patch_source.write_text(source.replace("\n", newline), encoding="utf-8", newline="")
        changed.append(patch_source.name)
    if not any(item.get("source") == candidate.source and item.get("target") == candidate.target for item in same_build):
        listed["builds"].append(entry)
        qualified_list.write_text(json.dumps(listed, indent=2) + "\n", encoding="utf-8", newline="\n")
        changed.append(qualified_list.name)
    return changed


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
        if known and known[0]["files"] != candidate.files:
            raise AnchorError("list.version", "this version is already qualified with different files")
        report["checks"] = verifier(bundle, candidate)
    except AnchorError as error:
        return {**report, "status": "failed", "anchor": error.anchor, "detail": error.detail}
    return {**report, "status": "already-qualified" if known else "qualified", "candidate": candidate.as_json()}


def describe(report: dict[str, Any]) -> str:
    """The report in plain lines, for a log, a pull request body or an issue."""
    head = f"{VENDORS[report['vendor']].label} {report.get('version', 'unknown version')} ({report['source']}, {report['target']})"
    if report["status"] == "fetch-failed":
        return f"{head}: fetch-failed. {report['detail']}"
    if report["status"] == "failed":
        return f"{head}: not qualified. Anchor `{report['anchor']}`: {report['detail']}. No candidate was written."
    passed = sum(1 for item in report["checks"] if item["ok"])
    state = "already qualified" if report["status"] == "already-qualified" else "candidate ready"
    return f"{head}: {state}. {passed} of {len(report['checks'])} checks passed on a patched copy."


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Propose and test an adapter profile for a new vendor build.")
    parser.add_argument("--vendor", choices=sorted(VENDORS))
    parser.add_argument("--source", choices=SOURCES, default="marketplace", help="registry to fetch from (ignored with --bundle)")
    parser.add_argument("--target", choices=TARGETS, default="win32-x64", help="platform target of the package")
    parser.add_argument("--bundle", type=Path, help="a vendor extension folder, a .vsix file, or the Cursor resources/app folder")
    parser.add_argument("--out", type=Path, help="folder for the report and, when qualified, the candidate")
    parser.add_argument("--dry-run", action="store_true", help="print the build found, the candidate and the test result; write nothing")
    parser.add_argument("--apply", type=Path, metavar="CANDIDATE", help="write a candidate file into the repository; runs no vendor code")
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
    if args.dry_run and not args.json and "candidate" in report:
        print(render_profile(parse_candidate(report["candidate"])), end="")
    return EXIT_FETCH_FAILED if report["status"] == "fetch-failed" else EXIT_FAILED if report["status"] == "failed" else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
