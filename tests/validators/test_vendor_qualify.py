"""Tests for scripts/vendor_qualify.py, the vendor adapter profile generator.

The excerpts below carry the anchors of the builds the extension qualifies
today (Claude Code 2.1.332 and 2.1.318, Codex 26.1120.50957, Cursor 3.29.9);
everything between the anchors is a stand-in. No test reads a real vendor
install, reaches a registry, or starts a process: the Node check that applies a
candidate to a copy is replaced by a stub here and runs in the extension's own
profile, where the extension is compiled.
"""

from __future__ import annotations

import io
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any, Self

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import vendor_qualify as vq

# --------------------------------------------------------------------------- #
#  Recorded excerpts
# --------------------------------------------------------------------------- #


def claude_files(comms: str, call: str, after: str, config: str, applied: str, following: str, version: str) -> dict[str, bytes]:
    host = (
        "class Hub{allComms=new Set;restartSessionsWhenIdle(e){}writeUserSettingsAndPush(a,b,c){}shutdownAll(){}}"
        f"var {comms};async function act(e){{let n=1,r=2;try{{go(e,n)}}catch(s){{if(r)log(e,n,r,{{error:s}});throw s}}{call}"
        f"{after}{{try{{e.error(`Activation failed: ${{t}}`)}}catch{{}}}}async function off(){{await {comms}.shutdownAll()}}"
    )
    web = (
        "class Model{adoptAppliedEffort(e){}get fastModeState(){return 1}get claudeChannelId(){return 2}run(){"
        f"let {config}=this.connection.value?.config.value,{applied}={config}?.claudeSettings?.applied,{following}={applied}!==void 0;}}}}"
    )
    manifest = json.dumps({"publisher": "Anthropic", "name": "claude-code", "version": version})
    return {"package.json": manifest.encode(), "extension.js": host.encode(), "webview/index.js": web.encode()}


CLAUDE_CURRENT = claude_files("YF", "if(r)YQ(e,n,r)", "}function j6n(e,t)", "i", "s", "a", "2.1.332")
CLAUDE_PREVIOUS = claude_files("zre", "if(n)nre(e,t,n)", "}function Xbr(e,t)", "r", "s", "a", "2.1.318")

CODEX_PANEL = ('async createNewPanel(){let t=Rq("/extension/panel/new"),r=yt.window.activeTextEditor?.viewColumn??yt.ViewColumn.Active;'
               'await yt.commands.executeCommand("vscode.openWith",t,e.customEditorViewType,{viewColumn:r,preserveFocus:!1,preview:!1})}')
CODEX_TAIL = 'Ye().warning("Desktop bridge init failed",{safe:{},sensitive:{error:J}})}})()}'
CODEX_HTML = "await $$(this.extensionUri,t,this.webviewMetaTags(t))"
CODEX_HOST = (
    'var Bdt=require("node:crypto");var Ir=K(require("vscode"));function id(){return(0,Bdt.randomUUID)()}'
    "class P{startCodexProcess(){return{success:!0}}"
    "async initializeWebview(t,r,n,o){let i=0;let s=new K2;this.workerBusMessageHandler.registerWebview(t);"
    'let a=t.onDidReceiveMessage(l=>{if(s.markMessageReceived(),l.type==="ready")o?.()});'
    f"this.subscriptions.push(a,n(()=>{{s.dispose(),this.chunkedMessageSender.dispose(t)}})),t.html={CODEX_HTML},s.start()}}"
    f"{CODEX_PANEL}}}"
    "function activate(e){let m=new P,H=new V;m.startCodexProcess();H.triggerNewChatViaWebview();"
    f'process.platform==="darwin"&&(async()=>{{try{{}}catch(J){{{CODEX_TAIL}function next(){{}}'
)
CODEX_ANCHOR = "let re;return n[33]!==z||n[34]!==te||n[35]!==_||n[36]!==ne?"
CODEX_BRIDGE = "function mg(){return(mg=e((()=>{pg=acquireVsCodeApi()})))()}"
CODEX_WEB = (
    "function eU(e){let t=(0,Lor.c)(2),{catalog:n,isEnabled:r}=Mor(e);return za(tU,n)}"
    f"{CODEX_BRIDGE}"
    "function ycr(e,t){let n=(0,mU.c)(38),r=e===void 0?null:e,u=(0,hU.use)(Hor),d=(0,hU.use)(vxe);"
    "let{draftSettings:m,isNewThreadDraft:h,updateDraftSettings:g}=A$n(p),_=gcr(r,h),"
    "{modelSettings:S,hostId:C,setModelAndReasoningEffort:T,setModelAndReasoningEffortForNextTurn:E}=_,z=S,te=T,ne=E;"
    f"{CODEX_ANCHOR}(re={{..._,modelSettings:z,setModelAndReasoningEffortForNextTurn:ne,setModelAndReasoningEffort:te}},n[37]=re):re=n[37],re}}"
    "\n//# sourceMappingURL=app-initial.js.map"
)
CODEX_ASSET = "webview/assets/app-initial-31f2b6f9e90d.js"


def codex_files(web: str = CODEX_WEB, host: str = CODEX_HOST) -> dict[str, bytes]:
    manifest = json.dumps({"publisher": "openai", "name": "chatgpt", "version": "26.1120.50957"})
    return {"package.json": manifest.encode(), "out/extension.js": host.encode(), CODEX_ASSET: web.encode(),
            "webview/assets/app-initial-other.js": b"export const unrelated=1;"}


CURSOR_WORKBENCH = (
    'var zb,to;zb=_i("modelConfigService");to=nu("composerDataService");'
    "function g3i(e,t,i){return J$t([e],e.name,t,{maxMode:i})?.variant}"
    "class M{getAvailableDefaultModels(){return[]}resolveModelParametersForSubmission(e,t,i){}setModelConfigForComposer(a,b){}}"
    "class D{get selectedComposerIds(){return[]}}"
    'ut(class extends It{constructor(){super({id:"cursorai.action.switchToModelSlug",f1:!1})}async run(e,t){e.get(zb)}});'
)
CURSOR_FILES = {"package.json": json.dumps({"name": "Cursor", "version": "3.29.9"}).encode(), "product.json": b"{}",
                vq.CURSOR_WORKBENCH: CURSOR_WORKBENCH.encode()}


def bundle(vendor: str, files: dict[str, bytes], source: str = "marketplace", target: str = "win32-x64") -> vq.Bundle:
    return vq.Bundle(vendor, vq.manifest_version(vendor, files), source, target, dict(files))


def passing(_bundle: vq.Bundle, _candidate: vq.Candidate) -> list[dict[str, Any]]:
    return [{"name": "stub", "ok": True}]


def no_recipes() -> dict[str, list[dict[str, Any]]]:
    return {"claude": [], "codex": [], "cursor": []}


# --------------------------------------------------------------------------- #
#  Derivation
# --------------------------------------------------------------------------- #


def test_claude_current_build_yields_the_profile_the_extension_ships() -> None:
    candidate = vq.derive(bundle("claude", CLAUDE_CURRENT))

    assert candidate.profile == {
        "comms": "YF", "recovery": {"comms": "YF"},
        "host": {"before": "if(r)YQ(e,n,r)", "after": "}function j6n(e,t)"},
        "webview": {"config": "i", "applied": "s", "next": "a"},
    }
    assert candidate.version == "2.1.332"
    assert candidate.recipes == ["claude-ui-exact"]
    assert set(candidate.files) == {"extension.js", "webview/index.js"}


def test_claude_previous_build_yields_its_own_names() -> None:
    profile = vq.derive(bundle("claude", CLAUDE_PREVIOUS)).profile

    assert profile["comms"] == "zre"
    assert profile["host"] == {"before": "if(n)nre(e,t,n)", "after": "}function Xbr(e,t)"}
    assert profile["webview"] == {"config": "r", "applied": "s", "next": "a"}


def test_claude_activation_call_with_extra_arguments_is_still_one_anchor() -> None:
    call = "if(r)nue(e,n,r,void 0,{take:(...s)=>iS?.takeHostEvent(...s)??!1,hold:(s)=>void(Z=s)})"
    files = claude_files("iS", call, "}function Ibr(e,t)", "i", "s", "l", "2.1.336")

    assert vq.derive(bundle("claude", files)).profile["host"]["before"] == call


def test_codex_current_build_yields_the_profile_the_extension_ships() -> None:
    candidate = vq.derive(bundle("codex", codex_files()))
    profile = candidate.profile

    assert (profile["host"], profile["conn"], profile["tail"]) == ("H", "m", CODEX_TAIL)
    assert profile["panel"] == {
        "original": CODEX_PANEL,
        "unique": CODEX_PANEL.replace('Rq("/extension/panel/new")', 'Rq("/extension/panel/new?nexus="+(0,Bdt.randomUUID)())'),
    }
    assert profile["webviewNames"] == {"webview": "t", "role": "r", "dispose": "n", "ready": "o", "local": "i", "message": "l",
                                       "watchdog": "s", "subscription": "a", "html": CODEX_HTML}
    assert profile["webview"] == {
        "anchor": CODEX_ANCHOR,
        "calls": "nexusUseEffortBridge(z,te,C,r);nexusUseDefaultsBridge(z,te,C,r,ne,h);",
        "hook": {"react": "hU", "query": "eU"},
        "tracker": {"react": "hU", "init": "mg()", "vscode": "pg"},
        "prelude": "",
    }
    assert candidate.recipes == ["codex-ui-exact", "codex-tab-menu"]
    assert set(candidate.files) == {"out/extension.js", CODEX_ASSET}


def test_codex_previous_layout_with_the_bridge_in_another_module_yields_no_candidate() -> None:
    """26.1021 imported the vscode bridge from another file; the generator names that anchor and writes nothing."""
    report = vq.qualify(bundle("codex", codex_files(web=CODEX_WEB.replace(CODEX_BRIDGE, ""))), passing, no_recipes)

    assert report["status"] == "failed"
    assert report["anchor"] == "codex.webview.vscode-bridge"
    assert "candidate" not in report


def test_cursor_workbench_yields_the_names_the_adapter_uses() -> None:
    candidate = vq.derive(bundle("cursor", CURSOR_FILES, source="cursor-app"))

    assert candidate.profile == {"register": "ut", "base": "It", "modelService": "zb", "dataService": "to", "variant": "g3i"}
    assert candidate.recipes == ["cursor-workbench-exact"]
    assert list(candidate.files) == [vq.CURSOR_WORKBENCH]


@pytest.mark.parametrize(
    ("vendor", "files", "relative", "old", "new", "anchor", "detail"),
    [
        ("claude", CLAUDE_CURRENT, "extension.js", "`Activation failed", "`Start failed", "claude.host.activation-end", "not found"),
        ("claude", CLAUDE_CURRENT, "extension.js", "YF.shutdownAll()", "YF.shutdownAll(),ZZ.shutdownAll()", "claude.host.connections", "ambiguous (YF, ZZ)"),
        ("claude", CLAUDE_CURRENT, "extension.js", "writeUserSettingsAndPush(", "writeSettings(", "claude.host.session-api", "is not in this build"),
        ("claude", CLAUDE_CURRENT, "webview/index.js", "?.claudeSettings?.applied", "?.settings?.applied", "claude.webview.settings", "not found"),
        ("claude", CLAUDE_CURRENT, "webview/index.js", "adoptAppliedEffort(", "adopt(", "claude.webview.signals", "is not in this build"),
        ("codex", codex_files(), "out/extension.js", "Desktop bridge init failed", "Bridge failed", "codex.host.activation-end", "not found"),
        ("codex", codex_files(), "out/extension.js", "H.triggerNewChatViaWebview()", "H.triggerNewChatViaWebview(),Q.triggerNewChatViaWebview()", "codex.host.webview-provider", "ambiguous"),
        ("codex", codex_files(), "out/extension.js", "(0,Bdt.randomUUID)", "(0,Bdt.randomBytes)", "codex.host.crypto", "no node:crypto alias"),
        ("codex", codex_files(), "out/extension.js", "async initializeWebview(t,r,n,o)", "async initializeWebview(t,r,n)", "codex.host.initialize-webview", "not found"),
        ("codex", codex_files(), CODEX_ASSET, "isNewThreadDraft:h", "isDraft:h", "codex.webview.model-settings-names", "was not found"),
        ("codex", codex_files(), CODEX_ASSET, "{catalog:n,isEnabled:r}", "{models:n}", "codex.webview.model-catalog", "not found"),
        ("cursor", CURSOR_FILES, vq.CURSOR_WORKBENCH, '"modelConfigService"', '"modelService"', "cursor.workbench.model-service", "not found"),
        ("cursor", CURSOR_FILES, vq.CURSOR_WORKBENCH, "?.variant}", "?.kind}", "cursor.workbench.variant-resolver", "not found"),
    ],
)
def test_an_anchor_that_does_not_resolve_is_named_and_no_candidate_is_written(
    vendor: str, files: dict[str, bytes], relative: str, old: str, new: str, anchor: str, detail: str
) -> None:
    changed = {**files, relative: files[relative].decode().replace(old, new).encode()}
    assert changed[relative] != files[relative]

    report = vq.qualify(bundle(vendor, changed), passing, no_recipes)

    assert report["status"] == "failed"
    assert report["anchor"] == anchor
    assert detail in report["detail"]
    assert "candidate" not in report
    assert f"Anchor `{anchor}`" in vq.describe(report)
    assert vq.describe(report).endswith("No candidate was written.")


def test_a_repeated_anchor_is_ambiguous_not_guessed() -> None:
    files = {**CLAUDE_CURRENT, "webview/index.js": CLAUDE_CURRENT["webview/index.js"] * 2}

    with pytest.raises(vq.AnchorError) as raised:
        vq.derive(bundle("claude", files))

    assert raised.value.anchor == "claude.webview.settings"
    assert raised.value.detail == "ambiguous (2 matches)"


def test_the_hook_asset_must_be_exactly_one_file() -> None:
    files = {**codex_files(), "webview/assets/use-model-settings-1.js": CODEX_WEB.encode()}

    with pytest.raises(vq.AnchorError) as raised:
        vq.derive(bundle("codex", files))

    assert (raised.value.anchor, raised.value.detail) == ("codex.webview.asset", "ambiguous (2 files)")


def test_a_package_from_another_publisher_is_refused() -> None:
    files = {**CLAUDE_CURRENT, "package.json": json.dumps({"publisher": "someone", "name": "claude-code", "version": "1.0.0"}).encode()}

    with pytest.raises(vq.AnchorError) as raised:
        vq.manifest_version("claude", files)

    assert raised.value.anchor == "manifest.identity"


# --------------------------------------------------------------------------- #
#  Qualification report
# --------------------------------------------------------------------------- #


def test_a_build_that_passes_is_reported_with_its_candidate() -> None:
    report = vq.qualify(bundle("claude", CLAUDE_CURRENT, "open-vsx", "darwin-arm64"), passing, no_recipes)

    assert report["status"] == "qualified"
    assert (report["version"], report["source"], report["target"]) == ("2.1.332", "open-vsx", "darwin-arm64")
    assert report["candidate"]["profile"]["comms"] == "YF"
    assert vq.describe(report) == "Claude Code 2.1.332 (open-vsx, darwin-arm64): candidate ready. 1 of 1 checks passed on a patched copy."


def test_a_build_the_extension_already_has_is_reported_as_already_qualified() -> None:
    files = vq.derive(bundle("claude", CLAUDE_CURRENT)).files

    report = vq.qualify(bundle("claude", CLAUDE_CURRENT), passing, lambda: {"claude": [{"version": "2.1.332", "files": files}]})

    assert report["status"] == "already-qualified"


def test_a_known_version_with_other_file_hashes_is_refused() -> None:
    other = {"extension.js": "0" * 64, "webview/index.js": "1" * 64}

    report = vq.qualify(bundle("claude", CLAUDE_CURRENT), passing, lambda: {"claude": [{"version": "2.1.332", "files": other}]})

    assert (report["status"], report["anchor"]) == ("failed", "list.version")


def test_a_failed_check_on_the_patched_copy_yields_no_candidate() -> None:
    def failing(_bundle: vq.Bundle, _candidate: vq.Candidate) -> list[dict[str, Any]]:
        raise vq.AnchorError("verify.recipe-test", "extension.js: patched file passes the syntax check")

    report = vq.qualify(bundle("claude", CLAUDE_CURRENT), failing, no_recipes)

    assert (report["status"], report["anchor"]) == ("failed", "verify.recipe-test")
    assert "candidate" not in report


def test_the_node_check_runs_without_a_shell_or_a_console_window(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_run(argv: list[str], **options: Any) -> Any:
        seen.update(argv=argv, options=options)
        raise FileNotFoundError("node")

    monkeypatch.setattr(vq.subprocess, "run", fake_run)

    with pytest.raises(FileNotFoundError):
        vq._run_node(["--version"])

    assert seen["argv"] == ["node", "--version"]
    assert seen["options"].get("shell") in (None, False)
    assert "creationflags" in seen["options"]
    assert seen["options"]["timeout"] > 0


# --------------------------------------------------------------------------- #
#  Writing a candidate into the repository
# --------------------------------------------------------------------------- #

MINI_PATCH = """const CLAUDE_2_1_332: ClaudeProfile = {};
// vendor-qualify:profiles

export const UI_RECIPES = {
  cursor: [
    // vendor-qualify:cursor-recipes
  ],
  claude: [
    { version: "2.1.332", files: {}, claude: CLAUDE_2_1_332 },
    // vendor-qualify:claude-recipes
  ],
  codex: [
    // vendor-qualify:codex-recipes
  ],
};
"""


def repo_copy(tmp_path: Path) -> tuple[Path, Path]:
    patch, listed = tmp_path / "vendorUiPatch.ts", tmp_path / "qualified-builds.json"
    patch.write_text(MINI_PATCH, encoding="utf-8", newline="")
    listed.write_text(json.dumps({"schema": 1, "builds": []}) + "\n", encoding="utf-8")
    return patch, listed


def new_claude_candidate() -> vq.Candidate:
    files = claude_files("B_", "if(r)Fpe(e,n,r)", "}function JTr(e,t)", "i", "s", "l", "2.1.336")
    return vq.derive(bundle("claude", files, "open-vsx", "linux-x64"))


def test_apply_adds_the_profile_the_recipe_and_the_list_entry_once(tmp_path: Path) -> None:
    patch, listed = repo_copy(tmp_path)
    candidate = new_claude_candidate()

    assert vq.apply_candidate(candidate, patch, listed) == ["vendorUiPatch.ts", "qualified-builds.json"]

    source = patch.read_text(encoding="utf-8")
    assert "const CLAUDE_2_1_336: ClaudeProfile = {" in source
    assert source.index("const CLAUDE_2_1_336") < source.index("// vendor-qualify:profiles") < source.index("export const UI_RECIPES")
    recipe = f'    {{ version: "2.1.336", files: {json.dumps(candidate.files)}, claude: CLAUDE_2_1_336 }},\n    // vendor-qualify:claude-recipes'
    assert recipe in source
    assert json.loads(listed.read_text(encoding="utf-8"))["builds"] == [
        {"vendor": "claude", "version": "2.1.336", "source": "open-vsx", "target": "linux-x64", "files": candidate.files, "recipes": ["claude-ui-exact"]}
    ]
    # The same candidate again changes nothing.
    before = (source, listed.read_text(encoding="utf-8"))
    assert vq.apply_candidate(candidate, patch, listed) == []
    assert (patch.read_text(encoding="utf-8"), listed.read_text(encoding="utf-8")) == before


def test_apply_adds_only_a_list_entry_for_the_same_build_from_another_registry(tmp_path: Path) -> None:
    patch, listed = repo_copy(tmp_path)
    candidate = new_claude_candidate()
    vq.apply_candidate(candidate, patch, listed)
    profile_source = patch.read_text(encoding="utf-8")
    other = vq.Candidate(candidate.vendor, candidate.version, "marketplace", "win32-x64", candidate.profile, candidate.files, candidate.recipes)

    assert vq.apply_candidate(other, patch, listed) == ["qualified-builds.json"]

    assert patch.read_text(encoding="utf-8") == profile_source
    assert [(item["source"], item["target"]) for item in json.loads(listed.read_text(encoding="utf-8"))["builds"]] == [
        ("open-vsx", "linux-x64"), ("marketplace", "win32-x64")]


def test_apply_refuses_the_same_version_with_different_files(tmp_path: Path) -> None:
    patch, listed = repo_copy(tmp_path)
    candidate = new_claude_candidate()
    vq.apply_candidate(candidate, patch, listed)
    other = vq.Candidate(candidate.vendor, candidate.version, "marketplace", "win32-x64", candidate.profile,
                         {**candidate.files, "extension.js": "f" * 64}, candidate.recipes)

    with pytest.raises(ValueError, match="already listed with different files"):
        vq.apply_candidate(other, patch, listed)


def test_apply_keeps_line_endings_and_refuses_a_file_without_markers(tmp_path: Path) -> None:
    patch, listed = repo_copy(tmp_path)
    patch.write_text(MINI_PATCH.replace("\n", "\r\n"), encoding="utf-8", newline="")
    vq.apply_candidate(new_claude_candidate(), patch, listed)
    assert "\r\n" in patch.read_bytes().decode("utf-8")
    assert "\n" not in patch.read_bytes().decode("utf-8").replace("\r\n", "")

    (tmp_path / "second").mkdir()
    bare, unchanged = repo_copy(tmp_path / "second")
    bare.write_text(MINI_PATCH.replace("// vendor-qualify:profiles\n", ""), encoding="utf-8", newline="")
    with pytest.raises(ValueError, match="insertion markers"):
        vq.apply_candidate(new_claude_candidate(), bare, unchanged)
    assert json.loads(unchanged.read_text(encoding="utf-8"))["builds"] == []


def test_the_real_source_has_every_marker_and_accepts_a_candidate(tmp_path: Path) -> None:
    source = vq.PATCH_SOURCE.read_text(encoding="utf-8")
    for marker in ("// vendor-qualify:profiles", "// vendor-qualify:claude-recipes", "// vendor-qualify:codex-recipes", "// vendor-qualify:cursor-recipes"):
        assert source.count(marker) == 1, marker
    patch, listed = tmp_path / "vendorUiPatch.ts", tmp_path / "qualified-builds.json"
    patch.write_bytes(vq.PATCH_SOURCE.read_bytes())
    listed.write_bytes(vq.QUALIFIED_LIST.read_bytes())
    before = len(json.loads(listed.read_text(encoding="utf-8"))["builds"])

    assert vq.apply_candidate(new_claude_candidate(), patch, listed) == ["vendorUiPatch.ts", "qualified-builds.json"]

    assert len(json.loads(listed.read_text(encoding="utf-8"))["builds"]) == before + 1
    assert "claude: CLAUDE_2_1_336 }," in patch.read_text(encoding="utf-8")
    # A build the extension already ships is recognized in the real source and adds nothing there.
    shipped = vq.Candidate("claude", "2.1.332", "marketplace", "win32-x64", {"comms": "YF"},
                           next(item["files"] for item in json.loads(listed.read_text(encoding="utf-8"))["builds"] if item["version"] == "2.1.332"),
                           ["claude-ui-exact"])
    assert vq.apply_candidate(shipped, patch, listed) == []


def test_the_shipped_list_is_data_only_with_registry_and_target() -> None:
    listed = json.loads(vq.QUALIFIED_LIST.read_text(encoding="utf-8"))

    assert listed["schema"] == 1
    for entry in listed["builds"]:
        assert sorted(entry) == ["files", "recipes", "source", "target", "vendor", "version"]
        assert entry["source"] in ("marketplace", "open-vsx", "cursor-app")
        assert all(re.fullmatch(r"[a-f0-9]{64}", value) for value in entry["files"].values())


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"schema": 2}, "not valid"),
        ({"vendor": "other"}, "not valid"),
        ({"version": "1.0.0; rm -rf"}, "version, source or target"),
        ({"files": {"../../outside.js": "a" * 64}}, "file hashes"),
        ({"files": {"extension.js": "nothex"}}, "file hashes"),
        ({"files": {}}, "file hashes"),
        ({"recipes": ["claude-ui-exact", "native-recovery-anchor"]}, "recipes or profile"),
        ({"profile": {"comms": "x;process.exit()"}}, "not a plain identifier"),
        ({"profile": {"webview": {"config": "a b"}}}, "not a plain identifier"),
    ],
)
def test_a_candidate_file_is_validated_before_it_is_used(change: dict[str, Any], message: str) -> None:
    data = {**new_claude_candidate().as_json(), **change}

    with pytest.raises(ValueError, match=message):
        vq.parse_candidate(data)


def test_a_valid_candidate_file_round_trips() -> None:
    candidate = new_claude_candidate()

    assert vq.parse_candidate(json.loads(json.dumps(candidate.as_json()))) == candidate


def test_rendered_profile_holds_vendor_text_only_as_string_literals() -> None:
    candidate = vq.derive(bundle("codex", codex_files()))
    candidate.profile["webviewNames"]["html"] = 'await x("</script>`${y}`")'

    rendered = vq.render_profile(candidate)

    assert rendered.startswith("// Proposed by scripts/vendor_qualify.py from the marketplace package for win32-x64; reviewed before merge.\n")
    assert "const CODEX_26_1120_50957: CodexProfile = {" in rendered
    body = rendered[rendered.index("{"):rendered.rindex("}") + 1]
    assert json.loads(body) == candidate.profile


# --------------------------------------------------------------------------- #
#  Reading a build
# --------------------------------------------------------------------------- #


def vsix(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("extension.vsixmanifest", "<x/>")
        archive.writestr("extension/bin/linux-x86_64/codex", b"\0" * 2048)
        for name, data in files.items():
            archive.writestr("extension/" + name, data)
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, body: bytes, headers: dict[str, str] | None = None) -> None:
        self.body, self.headers = body, headers or {}

    def read(self) -> bytes:
        return self.body

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        return None


class Registry:
    """A stand-in for Open VSX and the Marketplace that serves one package with range requests."""

    def __init__(self, package: bytes, ranges: bool = True, fail_first: int = 0) -> None:
        self.package, self.ranges, self.fail_first, self.requests = package, ranges, fail_first, []  # type: ignore[var-annotated]

    def __call__(self, request: Any, timeout: int = 0) -> FakeResponse:
        url, headers = request.full_url, {key.lower(): value for key, value in request.header_items()}
        self.requests.append((url, headers.get("range")))
        assert timeout > 0
        if self.fail_first > 0:
            self.fail_first -= 1
            raise OSError("connection reset")
        if url.startswith("https://open-vsx.org/api/"):
            return FakeResponse(json.dumps({"version": "26.1120.50957", "files": {"download": "https://open-vsx.org/files/codex.vsix"}}).encode())
        if "extensionquery" in url:
            versions = [{"version": "9.9.9", "targetPlatform": "linux-arm64", "assetUri": "https://cdn.example/other"},
                        {"version": "26.1120.50957", "targetPlatform": "win32-x64", "assetUri": "https://cdn.example/asset"}]
            return FakeResponse(json.dumps({"results": [{"extensions": [{"versions": versions}]}]}).encode())
        if not self.ranges:
            return FakeResponse(self.package)
        start, end = (int(part) for part in headers["range"].removeprefix("bytes=").split("-"))
        return FakeResponse(self.package[start:end + 1], {"Content-Range": f"bytes {start}-{end}/{len(self.package)}"})


def test_fetch_reads_only_the_needed_members_through_range_requests() -> None:
    registry = Registry(vsix(codex_files()))

    fetched = vq.fetch_bundle("codex", "open-vsx", "linux-x64", opener=registry, wait=lambda _seconds: None)

    assert (fetched.version, fetched.source, fetched.target) == ("26.1120.50957", "open-vsx", "linux-x64")
    assert sorted(fetched.files) == sorted(codex_files())
    assert fetched.files["out/extension.js"] == CODEX_HOST.encode()
    assert registry.requests[0] == ("https://open-vsx.org/api/openai/chatgpt/linux-x64/latest", None)
    assert all(header is not None for _, header in registry.requests[1:])
    assert vq.derive(fetched).profile["host"] == "H"


def test_fetch_finds_the_marketplace_package_for_the_target() -> None:
    registry = Registry(vsix(codex_files()))

    assert vq.newest_package("codex", "marketplace", "win32-x64", registry) == (
        "26.1120.50957", "https://cdn.example/asset/Microsoft.VisualStudio.Services.VSIXPackage")
    with pytest.raises(vq.FetchError, match="no package for this target"):
        vq.newest_package("codex", "marketplace", "darwin-arm64", registry)


def test_a_failed_download_is_retried_twice_then_reported_as_fetch_failed() -> None:
    waits: list[float] = []
    recovering = Registry(vsix(codex_files()), fail_first=2)
    assert vq.fetch_bundle("codex", "open-vsx", "win32-x64", opener=recovering, wait=waits.append).version == "26.1120.50957"
    assert len(waits) == 2

    waits.clear()
    with pytest.raises(vq.FetchError, match="connection reset"):
        vq.fetch_bundle("codex", "open-vsx", "win32-x64", opener=Registry(b"", fail_first=99), wait=waits.append)
    assert len(waits) == 2


def test_a_server_without_range_support_is_a_fetch_failure_not_a_full_download() -> None:
    with pytest.raises(vq.FetchError, match="range requests"):
        vq.fetch_bundle("codex", "open-vsx", "win32-x64", opener=Registry(vsix(codex_files()), ranges=False), wait=lambda _seconds: None)


def test_only_the_two_registries_are_ever_queried() -> None:
    with pytest.raises(vq.FetchError, match="not a registry"):
        vq._get_json("https://example.com/api", Registry(b""))
    with pytest.raises(vq.FetchError, match="not a registry"):
        vq._get_json("http://open-vsx.org/api", Registry(b""))


def test_a_folder_and_a_vsix_file_read_the_same_build(tmp_path: Path) -> None:
    folder = tmp_path / "openai.chatgpt-26.1120.50957"
    for relative, data in codex_files().items():
        (folder / relative).parent.mkdir(parents=True, exist_ok=True)
        (folder / relative).write_bytes(data)
    package = tmp_path / "codex.vsix"
    package.write_bytes(vsix(codex_files()))

    from_folder = vq.load_bundle("codex", folder, "marketplace", "win32-x64")
    from_package = vq.load_bundle("codex", package, "marketplace", "win32-x64")

    assert from_folder.files == from_package.files
    assert from_folder.version == "26.1120.50957"
    with pytest.raises(vq.AnchorError, match="bundle.files"):
        vq.load_bundle("codex", tmp_path, "marketplace", "win32-x64")


# --------------------------------------------------------------------------- #
#  Command line
# --------------------------------------------------------------------------- #


def write_tree(root: Path, files: dict[str, bytes]) -> Path:
    for relative, data in files.items():
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_bytes(data)
    return root


def test_main_writes_a_report_and_a_candidate_for_a_build_that_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(vq, "verify", passing)
    monkeypatch.setattr(vq, "recipe_inventory", no_recipes)
    monkeypatch.setattr(vq, "qualify", lambda read: vq.qualify.__wrapped__(read) if hasattr(vq.qualify, "__wrapped__") else _qualify(read))
    out = tmp_path / "out"

    code = vq.main(["--vendor", "cursor", "--bundle", str(write_tree(tmp_path / "app", CURSOR_FILES)), "--out", str(out)])

    assert code == vq.EXIT_OK
    assert capsys.readouterr().out.strip() == "Cursor 3.29.9 (cursor-app, win32-x64): candidate ready. 1 of 1 checks passed on a patched copy."
    candidate = json.loads((out / "cursor-cursor-app-win32-x64.json").read_text(encoding="utf-8"))
    assert candidate["profile"]["variant"] == "g3i"
    report = json.loads((out / "cursor-cursor-app-win32-x64.report.json").read_text(encoding="utf-8"))
    assert report["status"] == "qualified" and "candidate" not in report


def _qualify(read: vq.Bundle) -> dict[str, Any]:
    return _REAL_QUALIFY(read, passing, no_recipes)


_REAL_QUALIFY = vq.qualify


def test_main_dry_run_prints_the_build_the_candidate_and_the_result_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(vq, "qualify", _qualify)
    out = tmp_path / "out"

    code = vq.main(["--vendor", "claude", "--bundle", str(write_tree(tmp_path / "claude", CLAUDE_CURRENT)), "--out", str(out), "--dry-run"])

    printed = capsys.readouterr().out
    assert code == vq.EXIT_OK
    assert printed.startswith("Claude Code 2.1.332 (marketplace, win32-x64): candidate ready.")
    assert "const CLAUDE_2_1_332: ClaudeProfile = {" in printed
    assert not out.exists()


def test_main_reports_a_failed_build_with_its_anchor_and_writes_no_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(vq, "qualify", _qualify)
    files = {**CLAUDE_CURRENT, "extension.js": b"changed build"}
    out = tmp_path / "out"

    code = vq.main(["--vendor", "claude", "--bundle", str(write_tree(tmp_path / "claude", files)), "--out", str(out)])

    assert code == vq.EXIT_FAILED
    assert "Anchor `claude.host.activation-end`: not found." in capsys.readouterr().out
    assert sorted(item.name for item in out.iterdir()) == ["claude-marketplace-win32-x64.report.json"]


def test_main_reports_fetch_failed_with_its_own_exit_code(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def unreachable(*_: object, **__: object) -> vq.Bundle:
        raise vq.FetchError("connection reset")

    monkeypatch.setattr(vq, "fetch_bundle", unreachable)

    assert vq.main(["--vendor", "codex", "--source", "open-vsx", "--target", "linux-x64"]) == vq.EXIT_FETCH_FAILED
    assert capsys.readouterr().out.strip() == "Codex unknown version (open-vsx, linux-x64): fetch-failed. connection reset"


def test_main_needs_a_folder_for_cursor_and_a_vendor_for_everything_else(capsys: pytest.CaptureFixture[str]) -> None:
    assert vq.main(["--vendor", "cursor"]) == vq.EXIT_FAILED
    assert "pass --bundle with its resources/app folder" in capsys.readouterr().out
    assert vq.main([]) == vq.EXIT_USAGE


def test_main_apply_writes_a_candidate_and_rejects_a_bad_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    patch, listed = repo_copy(tmp_path)
    monkeypatch.setattr(vq, "PATCH_SOURCE", patch)
    monkeypatch.setattr(vq, "QUALIFIED_LIST", listed)
    monkeypatch.setattr(vq.apply_candidate, "__defaults__", (patch, listed))
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    good.write_text(json.dumps(new_claude_candidate().as_json()), encoding="utf-8")
    bad.write_text(json.dumps({**new_claude_candidate().as_json(), "vendor": "other"}), encoding="utf-8")

    assert vq.main(["--apply", str(good)]) == vq.EXIT_OK
    assert "Claude Code 2.1.336: updated vendorUiPatch.ts, qualified-builds.json" in capsys.readouterr().out
    assert vq.main(["--apply", str(good)]) == vq.EXIT_OK
    assert "already present; nothing changed" in capsys.readouterr().out
    assert vq.main(["--apply", str(bad)]) == vq.EXIT_FAILED
    assert "not valid" in capsys.readouterr().err


# --------------------------------------------------------------------------- #
#  The daily workflow
# --------------------------------------------------------------------------- #

WORKFLOW = ROOT / ".github" / "workflows" / "vendor-canary.yml"


def workflow() -> dict[Any, Any]:
    yaml = pytest.importorskip("yaml")
    return dict(yaml.safe_load(WORKFLOW.read_text(encoding="utf-8")))


def steps_text(job: dict[str, Any]) -> str:
    return "\n".join(str(step.get("run", "")) + " " + str(step.get("uses", "")) for step in job["steps"])


def test_the_workflow_runs_daily_and_on_demand_and_grants_nothing_by_default() -> None:
    data = workflow()
    triggers = data[True] if True in data else data["on"]

    assert set(triggers) == {"schedule", "workflow_dispatch"}
    assert len(triggers["schedule"]) == 1 and re.fullmatch(r"\d+ \d+ \* \* \*", triggers["schedule"][0]["cron"])
    assert data["permissions"] == {"contents": "read"}
    assert data["concurrency"]["cancel-in-progress"] is True
    assert list(data["jobs"]) == ["qualify", "propose"]


def test_the_job_that_reads_vendor_packages_cannot_write_and_holds_no_credential() -> None:
    job = workflow()["jobs"]["qualify"]
    text = steps_text(job)

    assert job["permissions"] == {"contents": "read"}
    checkout = next(step for step in job["steps"] if str(step.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["persist-credentials"] is False
    assert "secrets." not in WORKFLOW.read_text(encoding="utf-8").split("  propose:")[0]
    assert all("GH_TOKEN" not in (step.get("env") or {}) for step in job["steps"])
    assert "npm ci --ignore-scripts" in text
    assert "scripts/vendor_qualify.py --vendor" in text
    for value in ("codex claude", "marketplace open-vsx", "win32-x64 darwin-arm64 darwin-x64 linux-x64"):
        assert f"in {value}; do" in text


def test_the_job_that_writes_never_installs_or_runs_vendor_code() -> None:
    job = workflow()["jobs"]["propose"]
    text = steps_text(job)

    assert job["needs"] == "qualify"
    assert job["permissions"] == {"contents": "write", "pull-requests": "write", "issues": "write"}
    for forbidden in ("npm ", "setup-node", "node ", "--vendor", "curl", "wget", "unzip", "pip install"):
        assert forbidden not in text, forbidden
    assert "scripts/vendor_qualify.py --apply" in text
    assert "gh pr create" in text and "gh issue create" in text
    assert "download-artifact@" in text


def test_every_action_is_pinned_to_a_commit_and_every_job_is_bounded() -> None:
    data = workflow()

    for job in data["jobs"].values():
        assert job["runs-on"] == "ubuntu-latest"
        assert 0 < job["timeout-minutes"] <= 60
        for step in job["steps"]:
            if "uses" in step:
                assert re.fullmatch(r"actions/[\w-]+@[a-f0-9]{40}", step["uses"]), step["uses"]


def test_the_workflow_produces_no_required_check() -> None:
    required = json.loads((ROOT / "docs" / "policy" / "required-checks.json").read_text(encoding="utf-8"))
    contexts = {context for branch in required["branches"].values() for context in branch["contexts"]}
    data = workflow()
    names = set(data["jobs"]) | {str(job.get("name", "")) for job in data["jobs"].values()}

    assert not contexts & names
