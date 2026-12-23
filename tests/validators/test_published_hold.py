"""The published HOLD is limited to one signed projection and its unchanged evidence."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))

import check_plan_completion as ck  # noqa: E402
import completion_minor as cm  # noqa: E402
import minor_close as mc  # noqa: E402


@pytest.fixture()
def hold(tmp_path, monkeypatch):
    rel = "docs/releases/v2/v2.17/plans/v2.17.2-adoption-november-model-wave.md"
    tasks = ["T005", "T006", "T007", "T009", "T010"]
    text = "".join(f"- [ ] {tid} item\n" for tid in tasks) + "- [x] T024 published\n"
    ctx = SimpleNamespace(root=tmp_path, rel=rel, text=text, version="v2.17.2",
                          key_repo="bendourthe/nexus-ai", tasks=[(tid, False, None) for tid in tasks],
                          notices=[], budget=None, git="git")
    rec = {"repo": "bendourthe/Nexus-AI", "scope": "member", "version": ctx.version, "plan_path": rel,
           "plan_sha256": "90f2f675b1f9481b0bec6588e5d0e65b52643758af6690ac69facdbd7b79f378"}
    sha = "c18f42b39b5839c4de5d22bf44d702de7bc04317"
    ctx.run = lambda args: (0, sha + ("\trefs/tags/v2.17.2^{}" if "ls-remote" in args else ""))
    monkeypatch.setattr(cm, "_v217_parent", lambda *args: {"verified": True})
    monkeypatch.setattr(ck, "project", lambda *args: dict(rec))
    monkeypatch.setattr(ck, "Context", lambda *args: ctx)
    monkeypatch.setattr(cm, "shipped", lambda *args: "met")
    monkeypatch.setattr(cm, "_ledger_blob", lambda c, sha, path, **kw: ("met", text if path == rel else "receipt\n"))
    for path in [rel, *cm.V217_HOLD_EVIDENCE]:
        p = tmp_path / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text if path == rel else "receipt\n", encoding="utf-8")
    return ctx, rec, tasks


def test_hold_preserves_unchecked_tasks(hold):
    ctx, rec, tasks = hold
    before = ctx.text
    assert cm.v217_hold_tasks(ck, ctx, rec) == frozenset(tasks)
    assert not mc._has_unaccepted_tasks(ctx, {"verified": True}, ctx)
    assert ctx.text == before and all(not checked for _, checked, _ in ctx.tasks)


def test_archived_hold_preserves_proof(hold):
    ctx, rec, tasks = hold
    (ctx.root / "docs/releases").rename(ctx.root / "docs/archives")
    rec["archived"] = {"from": rec["plan_path"], "original_sha256": rec["plan_sha256"], "close_commit": "a" * 40}
    ctx.rel = ctx.rel.replace("docs/releases/", "docs/archives/")
    rec.update(plan_path=ctx.rel, plan_sha256=ck.plan_hash_text(ctx.text))
    assert cm.v217_hold_tasks(ck, ctx, rec) == frozenset(tasks)
    original = rec["archived"]["original_sha256"]
    rec["archived"]["original_sha256"] = "0" * 64
    assert not cm.v217_hold_tasks(ck, ctx, rec)
    rec["archived"]["original_sha256"] = original
    (ctx.root / cm.V217_HOLD_EVIDENCE[1].replace("docs/releases/", "docs/archives/")).write_text("changed")
    assert not cm.v217_hold_tasks(ck, ctx, rec)


@pytest.mark.parametrize("fault", ["unsigned", "projection", "release", "tag", "remote", "receipt", "plan", "extra", "missing", "checked"])
def test_hold_rejects_incomplete_or_changed_proof(hold, monkeypatch, fault):
    ctx, rec, _ = hold
    if fault == "unsigned":
        monkeypatch.setattr(cm, "_v217_parent", lambda *args: None)
    elif fault == "projection":
        rec = dict(rec, nonce="other")
    elif fault == "release":
        monkeypatch.setattr(cm, "shipped", lambda *args: "cannot-verify")
    elif fault == "tag":
        ctx.run = lambda args: (0, "0" * 40)
    elif fault == "remote":
        original = ctx.run
        ctx.run = lambda args: (0, "0" * 40 + "\trefs/tags/v2.17.2^{}") if "ls-remote" in args else original(args)
    elif fault == "plan":
        ctx.text += "Changed\n"
    elif fault == "extra":
        ctx.tasks.append(("T024", False, None))
    elif fault == "checked":
        ctx.tasks[0] = ("T005", True, None)
    elif fault == "missing":
        (ctx.root / cm.V217_HOLD_EVIDENCE[0]).unlink()
    else:
        (ctx.root / cm.V217_HOLD_EVIDENCE[-1]).write_text("modified", encoding="utf-8")
    assert not cm.v217_hold_tasks(ck, ctx, rec)
