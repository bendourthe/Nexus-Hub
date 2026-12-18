"""Tests for the Codex 26.1201+ forms in scripts/vendor_qualify.py.

From 26.1201 Codex ends activation on the nux-reset command, passes `initializeWebview` the panel object, and ships
its webview as an rspack build of numbered chunks. The excerpts carry the anchors of 26.1204.51411; everything
between them is a stand-in. No test reads a real vendor install or reaches a registry.
"""

from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import vendor_qualify as vq

HTML = "await iH(this.extensionUri,r,this.webviewMetaTags(r))"
TAIL = '.registerCommand("chatgpt.resetNuxState",async()=>{await u.reset(),await a.resetNuxState()}))}'
PANEL = ('async createNewPanel(){let t=Rq("/extension/panel/new"),r=pt.window.activeTextEditor?.viewColumn??pt.ViewColumn.Active;'
         'await pt.commands.executeCommand("vscode.openWith",t,e.customEditorViewType,{viewColumn:r,preserveFocus:!1,preview:!1})}')
HOST = (
    'var Bdt=require("node:crypto");class P{startCodexProcess(){return{success:!0}}'
    'async initializeWebview(t){let{webview:r,onDidDispose:n}=t,o="onDidChangeVisibility"in t,i=0;let s=new sH;'
    'let a=r.onDidReceiveMessage(l=>{if(s.markMessageReceived(),l.type==="ready")o||this.onPanelReady(t)});'
    f"this.subscriptions.push(a,n(()=>{{s.dispose(),this.chunkedMessageSender.dispose(r)}})),r.html={HTML},s.start()}}"
    f"{PANEL}f(){{return(0,Bdt.randomUUID)()}}}}"
    "async function hwr(e){let G=new P,m=new P;G.triggerNewChatViaWebview();m.startCodexProcess();"
    f"t.push(vr.commands{TAIL}function gwr(e){{}}"
)
CHUNK = (
    'export const __webpack_modules__={a1B2(e,t,n){var r=n("x")},'
    'qNMI(e,t,n){var r=n("QosV"),d=n("zd8w"),F=n("j44z"),j=n("v9ZH"),J=n("an0a"),R=n("e85W");'
    "function ea(e){let s={};let{data:eb,isLoading:ex}=(0,F.Ym)(s);return eb}"
    "n.d(t,{},{aU:function(e,t){let n,ey=(0,r.c)(125),eC=void 0===e?null:e;"
    "let o={enabled:!0};let{draftSettings:eL,isNewThreadDraft:eM,updateDraftSettings:eT}=(0,R.iW)(o),eA=(0,d.use)(J.Kc),eF=(0,J.K5)(eC),eU=eF.hostId;"
    "let th=j.settings,tm=e=>e,eI=j.store,tC=j.setDefault,ty=j.write,t_=j.set,ef;"
    "return ey[117]!==tm||ey[118]!==eC?(ef={modelSettings:th,setDefaultModelAndReasoningEffort:tC,async setModelAndReasoningEffortForNextTurn(e,t)"
    "{let n=tm(e);(0,j.OS)(eI,eC,n),await ty({model:n,reasoningEffort:t})},setModelAndReasoningEffort:t_},ey[117]=tm,ey[118]=eC,ey[124]=ef):ef=ey[124],ef}})}};"
)
API = 'export const __webpack_modules__={WFY2(e,a,c){c.d(a,{},{v:1})},QxyQ(e,a,c){let d=acquireVsCodeApi();c.d(a,{},{F:d})}};'
CONSUMER = 'export const __webpack_modules__={zz9(e,t,n){let{modelSettings:p,setModelAndReasoningEffortForNextTurn:h}=(0,f.aU)(d)}};'
HOOK_FILE = "webview/assets/async/273440.26237b1fdd.js"
API_FILE = "webview/assets/348410.975e5ff797.js"


def files(**chunks: str) -> dict[str, bytes]:
    manifest = json.dumps({"publisher": "openai", "name": "chatgpt", "version": "26.1204.51411"})
    base = {"package.json": manifest.encode(), "out/extension.js": HOST.encode()}
    return base | {name: text.encode() for name, text in (chunks or {HOOK_FILE: CHUNK, API_FILE: API}).items()}


def test_the_host_of_a_panel_object_build_derives_its_names() -> None:
    profile = vq._codex_host(HOST)
    assert profile["tail"] == TAIL
    assert vq._codex_webview_names(HOST) == {"webview": "r", "panel": "t", "sidebar": "o", "dispose": "n", "local": "i", "message": "l",
                                             "watchdog": "s", "subscription": "a", "html": HTML}


def test_a_host_with_both_activation_ends_is_ambiguous() -> None:
    old = 'Ye().warning("Desktop bridge init failed",{safe:{},sensitive:{error:J}})}})()}'
    with pytest.raises(vq.AnchorError, match="activation-end: ambiguous"):
        vq._codex_tail(HOST + old)


def test_the_rspack_hook_derives_the_profile_the_extension_test_uses() -> None:
    web = vq._codex_webview_rspack(CHUNK, API)
    assert web["head"] == "qNMI(e,t,n){"
    assert web["prelude"] == 'let nexusVscode;function nexusInitVscode(){nexusVscode??=n("QxyQ").F}function nexusUseModelCatalog(options){return(0,F.Ym)(options)}'
    assert web["calls"].startswith("nexusUseEffortBridge(th,t_,eU,eC);nexusUseDefaultsBridge(th,t_,eU,eC,async(") and web["calls"].endswith(",eM);")
    assert web["hook"] == {"react": "d", "query": "nexusUseModelCatalog"}
    assert web["tracker"] == {"react": "d", "init": "nexusInitVscode()", "vscode": "nexusVscode"}
    vq._check_rspack_webview(web)


def test_a_whole_rspack_build_yields_a_candidate_with_the_hook_chunk() -> None:
    candidate = vq.derive(vq._bundle("codex", files(), "marketplace", "win32-x64"))
    assert set(candidate.files) == {"out/extension.js", HOOK_FILE}
    vq._check_code_fields("codex", candidate.profile)
    assert vq._recipe_files("codex", set(candidate.files), candidate.recipes)


def test_a_consumer_of_the_hook_is_not_its_holder() -> None:
    bundle = vq._bundle("codex", files(**{HOOK_FILE: CHUNK, API_FILE: API, "webview/assets/async/9.0123456789.js": CONSUMER}), "marketplace", "win32-x64")
    assert vq.codex_webview_asset(bundle) == HOOK_FILE


def test_a_hook_copied_into_two_chunks_is_refused() -> None:
    bundle = vq._bundle("codex", files(**{HOOK_FILE: CHUNK, API_FILE: API, "webview/assets/codex/7.0123456789.js": CHUNK}), "marketplace", "win32-x64")
    with pytest.raises(vq.AnchorError, match="codex.webview.asset: ambiguous"):
        vq.codex_webview_asset(bundle)


def test_a_build_without_the_vscode_bridge_is_refused() -> None:
    with pytest.raises(vq.AnchorError, match="codex.webview.vscode-bridge"):
        vq.derive(vq._bundle("codex", files(**{HOOK_FILE: CHUNK}), "marketplace", "win32-x64"))


@pytest.mark.parametrize("field, value", [
    ("calls", "nexusUseEffortBridge(th,t_,eU,eC);alert(1);"),
    ("prelude", 'let nexusVscode;function nexusInitVscode(){nexusVscode??=fetch("QxyQ").F}function nexusUseModelCatalog(options){return(0,F.Ym)(options)}'),
    ("head", "qNMI(e,t,n){alert(1);"),
    ("anchor", "return 1"),
])
def test_a_tampered_rspack_field_is_refused(field: str, value: str) -> None:
    web = vq._codex_webview_rspack(CHUNK, API) | {field: value}
    with pytest.raises(ValueError):
        vq._check_rspack_webview(web)


def test_both_setup_forms_and_both_webview_forms_have_a_shape() -> None:
    profile = vq.derive(vq._bundle("codex", files(), "marketplace", "win32-x64")).profile
    profile["webviewNames"]["role"] = "r"
    with pytest.raises(ValueError, match="expected fields"):
        vq._check_code_fields("codex", profile)


@pytest.mark.parametrize("name, ok", [
    ("webview/assets/async/273440.26237b1fdd.js", True),
    ("webview/assets/348410.975e5ff797.js", True),
    ("webview/assets/a/b/1.0123456789.js", False),
    ("webview/assets/../1.0123456789.js", False),
    ("webview/assets/async/1.0123456789.js.map", False),
    ("webview/assets/Async/1.0123456789.js", False),
])
def test_rspack_chunk_names_are_plain(name: str, ok: bool) -> None:
    assert bool(vq.RSPACK_CHUNK.fullmatch(name)) is ok


def vsix(members: dict[str, bytes]) -> zipfile.ZipFile:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(f"extension/{name}", data)
    return zipfile.ZipFile(io.BytesIO(buffer.getvalue()))


def test_reading_a_package_keeps_only_chunks_that_can_hold_an_anchor() -> None:
    other = {f"webview/assets/async/{index}.0123456789.js": b"export const x=1;" for index in range(40)}
    archive = vsix(files() | other)
    asked: list[list[tuple[int, int]]] = []
    kept = vq.read_archive("codex", archive, asked.append)
    assert set(kept) == {"package.json", "out/extension.js", HOOK_FILE, API_FILE}
    assert len(asked) == 1 and len(asked[0]) == 1


def test_reading_stops_at_the_scan_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vq, "MAX_SCAN_BYTES", 100)
    with pytest.raises(vq.FetchError, match="larger than this script reads"):
        vq.read_archive("codex", vsix(files()))


def test_a_folder_build_is_read_the_same_way(tmp_path: Path) -> None:
    for name, data in (files() | {"webview/assets/async/5.0123456789.js": b"export const y=2;"}).items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(data)
    bundle = vq.load_bundle("codex", tmp_path, "marketplace", "win32-x64")
    assert set(bundle.files) == {"package.json", "out/extension.js", HOOK_FILE, API_FILE}


def test_prefetched_ranges_serve_reads_without_a_request() -> None:
    data = bytes(range(256)) * 8
    requests: list[str] = []

    class Reply(io.BytesIO):
        def __init__(self, body: bytes, status: int, headers: dict[str, str]) -> None:
            super().__init__(body)
            self.status, self.headers = status, headers

    def opener(request: object, timeout: float) -> Reply:
        start, end = (int(part) for part in request.headers["Range"].removeprefix("bytes=").split("-"))  # type: ignore[attr-defined]
        requests.append(f"{start}-{end}")
        return Reply(data[start:end + 1], 206, {"Content-Range": f"bytes {start}-{end}/{len(data)}"})

    reader = vq.RangeReader("https://open-vsx.org/x.vsix", opener)
    reader.prefetch([(100, 600)])
    buffer = bytearray(50)
    reader.seek(200)
    assert reader.readinto(buffer) == 50 and bytes(buffer) == data[200:250]
    assert requests == ["0-0", "100-599"]


def test_the_hook_module_is_found_when_it_opens_with_its_exports() -> None:
    # 26.1209: the hook's module defines its exports before its imports, and an earlier module opens with `var`.
    exports_first = CHUNK.replace('qNMI(e,t,n){var r=n("QosV"),', 'qNMI(e,t,n){n.d(t,{aU:()=>X});var r=n("QosV"),')
    web = vq._codex_webview_rspack(exports_first, API)
    assert web["head"] == "qNMI(e,t,n){"


@pytest.mark.parametrize("body, closes", [
    ('{a("}");b(`${"}"}`);c(/}/g);/* } */d()}', True),
    ("{return /[}]/.test(x)}", True),
    ("{x=a/b;if(y){z()}}", True),
    ('{s="\\"}"}', True),
    ("{open(", False),
])
def test_the_block_scanner_skips_braces_in_strings_templates_regexes_and_comments(body: str, closes: bool) -> None:
    end = vq._block_end(body, 0)
    assert (end == len(body)) if closes else end == -1
