"""Antigravity IDE editor defaults: seed-if-absent merge into User/settings.json.

Covers the JSONC-safe merge, the keep-with-hint versus repair-overwrite split,
idempotence, and the rule that the editor's own directory is never created.
No child process is launched, and every path lives under tmp_path.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from scripts.lib.integrations import get
from scripts.lib.integrations._antigravity_editor import (
    REPAIR_COMMAND,
    JsoncError,
    apply_defaults,
    user_dirs,
)
from scripts.lib.integrations.base import InstallContext
from scripts.lib.integrations.manifest import InstallManifest

REPO_ROOT = Path(__file__).resolve().parents[2]
AUTO = "antigravity.autoOpenFiles"
PREVIEW = "workbench.editor.enablePreview"


@pytest.fixture(autouse=True)
def _isolated_nexus_state(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NEXUS_HUB_HOME", str(tmp_path_factory.mktemp("nexus-home")))


def _ctx(home: Path, overwrite: bool = False) -> InstallContext:
    return InstallContext(
        repo_root=REPO_ROOT,
        target_root=home,
        scope="global",
        explicit_target=True,
        overwrite=overwrite,
        instruction_only=True,
        manifest=InstallManifest(),
        template_vars={"PROJECT_NAME": "t"},
    )


def _install(home: Path, overwrite: bool = False):
    return get("antigravity2").install(_ctx(home, overwrite))


def _user(home: Path, index: int = 0) -> Path:
    return user_dirs(home, appdata=str(home / "AppData" / "Roaming"))[index]


def _editor_notes(result) -> list[str]:
    return [n for n in result.notes if n.startswith("Antigravity editor defaults")]


def _strip(text: str) -> str:
    """Remove comments and trailing commas so json can read a JSONC sample."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return re.sub(r",(\s*[}\]])", r"\1", text)


def test_missing_settings_file_is_created_when_user_dir_exists(tmp_path: Path) -> None:
    user = _user(tmp_path)
    user.mkdir(parents=True)

    _install(tmp_path)

    raw = (user / "settings.json").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert json.loads(raw) == {AUTO: False, PREVIEW: True}


def test_editor_not_installed_creates_nothing(tmp_path: Path) -> None:
    result = _install(tmp_path)

    assert not _user(tmp_path).parent.exists()
    assert not _user(tmp_path, 1).parent.exists()
    assert _editor_notes(result) == []


def test_user_dir_missing_but_editor_dir_present_creates_nothing(tmp_path: Path) -> None:
    editor = _user(tmp_path).parent
    editor.mkdir(parents=True)

    _install(tmp_path)

    assert list(editor.iterdir()) == []


def test_legacy_directory_is_seeded_too(tmp_path: Path) -> None:
    legacy = _user(tmp_path, 1)
    legacy.mkdir(parents=True)

    _install(tmp_path)

    assert json.loads((legacy / "settings.json").read_text(encoding="utf-8")) == {AUTO: False, PREVIEW: True}
    assert not _user(tmp_path).exists()


def test_existing_file_keeps_comments_other_keys_and_style(tmp_path: Path) -> None:
    user = _user(tmp_path)
    user.mkdir(parents=True)
    original = (
        "{\r\n"
        "\t// my theme\r\n"
        '\t"workbench.colorTheme": "Solarized", /* keep */\r\n'
        '\t"editor.fontSize": 14,\r\n'
        "}\r\n"
    )
    (user / "settings.json").write_bytes(original.encode("utf-8"))

    _install(tmp_path)

    text = (user / "settings.json").read_bytes().decode("utf-8")
    assert "// my theme" in text and "/* keep */" in text
    assert '\t"workbench.colorTheme": "Solarized",' in text
    assert f'\t"{AUTO}": false' in text
    assert "\n" not in text.replace("\r\n", "")
    data = json.loads(_strip(text))
    assert data["editor.fontSize"] == 14 and data[AUTO] is False and data[PREVIEW] is True


@pytest.mark.parametrize(
    "body",
    ["{}", '{"a": 1}', '{"a": 1,}', '{\n  "a": 1\n}', "{ // only a comment\n}"],
)
def test_insertion_shapes_stay_parseable(body: str) -> None:
    new, changed, kept = apply_defaults(body, overwrite=False)

    data = json.loads(_strip(new))
    assert data[AUTO] is False and data[PREVIEW] is True
    assert sorted(changed) == sorted([AUTO, PREVIEW]) and kept == []


def test_explicit_opposite_value_is_kept_with_one_hint_each(tmp_path: Path) -> None:
    user = _user(tmp_path)
    user.mkdir(parents=True)
    original = f'{{\n    "{PREVIEW}": false,\n    "{AUTO}": true\n}}\n'
    (user / "settings.json").write_text(original, encoding="utf-8")

    result = _install(tmp_path)

    assert (user / "settings.json").read_text(encoding="utf-8") == original
    hints = _editor_notes(result)
    assert len(hints) == 2
    assert all(REPAIR_COMMAND in h for h in hints)
    assert any(PREVIEW in h for h in hints) and any(AUTO in h for h in hints)


def test_repair_overwrites_explicit_opposite_value(tmp_path: Path) -> None:
    user = _user(tmp_path)
    user.mkdir(parents=True)
    (user / "settings.json").write_text(
        f'{{\n    // keep\n    "{PREVIEW}": false, "{AUTO}": true,\n    "x": 1\n}}\n', encoding="utf-8"
    )

    result = _install(tmp_path, overwrite=True)

    text = (user / "settings.json").read_text(encoding="utf-8")
    data = json.loads(_strip(text))
    assert data[PREVIEW] is True and data[AUTO] is False and data["x"] == 1
    assert "// keep" in text
    assert not any("kept your explicit" in n for n in _editor_notes(result))


def test_second_run_is_byte_identical(tmp_path: Path) -> None:
    user = _user(tmp_path)
    user.mkdir(parents=True)
    (user / "settings.json").write_text('{\n  // c\n  "a": 1\n}\n', encoding="utf-8")

    _install(tmp_path)
    first = (user / "settings.json").read_bytes()
    result = _install(tmp_path)

    assert (user / "settings.json").read_bytes() == first
    assert _editor_notes(result) == []


def test_unparseable_file_is_left_untouched_with_hint(tmp_path: Path) -> None:
    user = _user(tmp_path)
    user.mkdir(parents=True)
    broken = '{ "a": 1 "b": 2 }'
    (user / "settings.json").write_text(broken, encoding="utf-8")

    result = _install(tmp_path)

    assert (user / "settings.json").read_text(encoding="utf-8") == broken
    assert len(_editor_notes(result)) == 1 and "left untouched" in _editor_notes(result)[0]
    with pytest.raises(JsoncError):
        apply_defaults("[1, 2]", overwrite=False)


def test_bom_input_is_rewritten_without_bom(tmp_path: Path) -> None:
    user = _user(tmp_path)
    user.mkdir(parents=True)
    (user / "settings.json").write_bytes(b"\xef\xbb\xbf" + b'{"a": 1}')

    _install(tmp_path)

    raw = (user / "settings.json").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and json.loads(raw)["a"] == 1


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    user = _user(tmp_path)
    user.mkdir(parents=True)
    ctx = _ctx(tmp_path)
    ctx.dry_run = True

    get("antigravity2").install(ctx)

    assert not (user / "settings.json").exists()


def test_workspace_scope_does_not_touch_editor_settings(tmp_path: Path) -> None:
    user = _user(tmp_path)
    user.mkdir(parents=True)
    ctx = _ctx(tmp_path)
    ctx.scope = "workspace"

    get("antigravity2").install(ctx)

    assert not (user / "settings.json").exists()


@pytest.mark.parametrize(
    ("platform", "expected"),
    [
        ("win32", ("AppData", "Roaming", "Antigravity IDE", "User")),
        ("darwin", ("Library", "Application Support", "Antigravity IDE", "User")),
        ("linux", (".config", "Antigravity IDE", "User")),
    ],
)
def test_user_dirs_per_platform(tmp_path: Path, platform: str, expected: tuple[str, ...]) -> None:
    dirs = user_dirs(tmp_path, platform=platform, appdata=str(tmp_path / "AppData" / "Roaming"))

    assert dirs[0] == tmp_path.joinpath(*expected)
    assert dirs[1] == dirs[0].parent.parent / "Antigravity" / "User"
