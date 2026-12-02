"""`record withdraw-implementation` follows the approval mode through a signed member-history variant.

Withdrawing an unstarted member's claims only releases reservations, the safe direction like
`pause`. The mode-authorized entry carries no captured prompt; the entry validator and the
native withdrawal guard accept it only with a valid record signature, a valid entry seal, a
table row that proceeds for the entry mode and the stored mode, and a genuine run start.
"""

from __future__ import annotations

import copy

import pytest

from .test_permit_member_paths import (  # noqa: F401
    SHARED,
    admit,
    branch_head,
    ck,
    claims,
    cm,
    member,
    parallel,
    wd_run,
    worker,
)

import approval_binding  # noqa: E402
import approval_mode as am  # noqa: E402

FIELD = "implementation_withdrawals"
VERSION = "v0.5.10"
MODES = ["auto", "full-auto"]


@pytest.fixture
def sealed_mode(request, tmp_path, monkeypatch):
    mode = getattr(request, "param", "auto")
    monkeypatch.setenv("NEXUS_HUB_HOME", str(tmp_path / "hub"))
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.delenv("NEXUS_RUNNER_LAUNCH", raising=False)
    env = {
        "NEXUS_HUB_HOME": str(tmp_path / "hub"),
        "NEXUS_HUB_RUNS_DIR": str(tmp_path / "runs"),
    }
    am.write(mode, am.Proof("presence"), env)
    return mode, env


@pytest.fixture
def walk(sealed_mode, parallel):
    omega = worker(parallel, VERSION)
    assert (
        admit(
            parallel,
            VERSION,
            omega,
            claims(parallel, VERSION, reads=(SHARED, "docs/guide.md")),
        ).returncode
        == 0
    )
    mode = sealed_mode[0]
    record = parallel.record()
    record["approvals"]["approval_mode"] = {"value": mode, "reason": "sealed", "counter": 1, "sealed_at": "t"}
    record["approvals"]["mode_authorizations"] = [{
        "action": "create", "origin": "mode-authorized", "mode": mode, "runner_launched": False,
        "at": "2026-01-01T00:00:00+00:00"}]
    parallel.write_record(record, resign=True)  # disposable fixture authority: a genuine, mode-approved start
    return parallel


def sign(record) -> dict:
    record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
    return record


def mem(record) -> dict:
    return next(m for m in record["members"] if m["version"] == VERSION)


def valid(record) -> bool:
    m = mem(record)
    return cm._withdraw_entry_valid(ck, record, m, m[FIELD][0])


def forge(record, **changes) -> dict:
    entry = mem(record)[FIELD][0]
    accepted = entry["accepted"]
    accepted.update(changes)
    accepted.pop("mode_mac", None)
    accepted["mode_mac"] = approval_binding.mode_entry_mac(
        ck._secret(create=False) or b"",
        "withdraw-implementation",
        entry["page"],
        accepted,
    )
    return record


def grant(repo):
    return wd_run(repo, VERSION)


@pytest.mark.parametrize("sealed_mode", ["manual"], indirect=True)
def test_withdraw_in_manual_asks_and_writes_nothing(sealed_mode, walk) -> None:
    before = walk.record()
    result = grant(walk)
    assert result.returncode == 3 and "approval-not-covered" in result.stdout
    assert walk.record() == before


@pytest.mark.parametrize("sealed_mode", MODES, indirect=True)
def test_withdraw_proceeds_with_a_sealed_mode_authorized_entry(
    sealed_mode, walk
) -> None:
    mode, _env = sealed_mode
    raw = copy.deepcopy(member(walk, VERSION)["implementation"])
    head = branch_head(walk, VERSION)
    result = grant(walk)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith(
        f"WITHDREW {VERSION} implementation claims"
    ) and result.stdout.rstrip().endswith(f"({mode} mode)")
    record = walk.record()
    entry = mem(record)[FIELD][0]
    accepted = entry["accepted"]
    assert accepted["origin"] == "mode-authorized" and accepted["mode"] == mode
    assert not {
        "code",
        "round_nonce",
        "rendered_at",
        "text",
        "authorization_context",
    } & set(accepted)
    assert "implementation" not in mem(record) and entry["implementation"] == raw
    assert valid(record) and walk.load().forced is None
    assert (
        branch_head(walk, VERSION) == head
    )  # branch, worktree and commits are untouched


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_second_withdrawal_changes_nothing(sealed_mode, walk) -> None:
    assert grant(walk).returncode == 0
    before = walk.record()
    assert grant(walk).returncode != 0
    assert walk.record() == before


@pytest.mark.parametrize("sealed_mode", MODES, indirect=True)
@pytest.mark.parametrize("damage", ["delete", "truncate"])
def test_withdraw_with_a_forged_mode_file_asks(sealed_mode, walk, damage) -> None:
    _mode, env = sealed_mode
    path = am.mode_path(env)
    path.unlink() if damage == "delete" else path.write_text("{", encoding="utf-8")
    before = walk.record()
    result = grant(walk)
    assert (
        result.returncode == 3
        and "approval-not-covered" in result.stdout
        and walk.record() == before
    )


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_text_an_auto_session_and_a_weakened_mode_keep_the_captured_flow(
    sealed_mode, walk
) -> None:
    before = walk.record()
    assert wd_run(walk, VERSION, "--text", "yes").returncode != 0
    assert wd_run(walk, VERSION, session="auto").returncode != 0
    assert walk.record() == before
    am.write("manual", am.Proof("presence"), sealed_mode[1])
    result = grant(walk)
    assert result.returncode == 3 and walk.record() == before


@pytest.fixture
def granted(sealed_mode, walk):
    assert grant(walk).returncode == 0
    return walk, walk.record()


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_an_edited_unsigned_or_reshaped_variant_is_refused(
    sealed_mode, granted
) -> None:
    _repo, good = granted
    for field, value in (
        ("mode", "full-auto"),
        ("counter", 99),
        ("at", "2000-01-01T00:00:00+00:00"),
        ("runner_launched", True),
        ("sealed_at", "x"),
        ("reason", "other"),
    ):
        record = copy.deepcopy(good)
        mem(record)[FIELD][0]["accepted"][field] = value
        assert not valid(sign(record)), field
    for mutate in (
        lambda a: a.pop("mode_mac"),
        lambda a: a.update(mode_mac="0" * 64),
        lambda a: a.update(extra=True),
        lambda a: a.pop("origin"),
        lambda a: a.update(origin="captured"),
        lambda a: a.update(code="ABCD2345"),
    ):
        record = copy.deepcopy(good)
        mutate(mem(record)[FIELD][0]["accepted"])
        assert not valid(sign(record))


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_wrong_mode_stored_manual_or_start_less_variant_is_refused(
    sealed_mode, granted
) -> None:
    _repo, good = granted
    for mode in ("manual", "yolo", None, "AUTO"):
        assert not valid(sign(forge(copy.deepcopy(good), mode=mode))), mode
    record = copy.deepcopy(good)
    record["approvals"]["approval_mode"] = {
        "value": "manual",
        "reason": "sealed",
        "counter": 1,
        "sealed_at": "t",
    }
    assert not valid(sign(record))
    record = copy.deepcopy(good)
    record["approvals"].pop("mode_authorizations", None)
    record["approvals"].pop("authorization_context", None)
    assert not valid(sign(record))


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_replayed_variant_is_refused(sealed_mode, granted) -> None:
    _repo, good = granted
    other = copy.deepcopy(good)
    other["nonce"] = "another-run"
    assert not valid(sign(other))
    record = copy.deepcopy(good)
    mem(record)[FIELD][0]["page"]["member"] = "v0.5.2"
    assert not valid(sign(record))
    record = copy.deepcopy(good)
    mem(record)[FIELD][0]["implementation"]["read_paths"] = []
    assert not valid(sign(record))


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_an_unsigned_record_is_refused_on_load(sealed_mode, granted) -> None:
    repo, good = granted
    record = copy.deepcopy(good)
    record["approvals_hmac"] = "0" * 64
    repo.write_record(record, resign=False)
    assert repo.load().forced is not None


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_the_native_writer_refuses_a_variant_without_its_grant(
    sealed_mode, walk
) -> None:
    before = walk.record()
    assert grant(walk).returncode == 0
    entry = copy.deepcopy(mem(walk.record())[FIELD][0])
    walk.write_record(before, resign=True)
    snapshot = ck.read_record(walk.rctx(), walk.record_path())
    target = mem(snapshot)
    target.setdefault(FIELD, []).append(entry)
    del target["implementation"]
    sign(snapshot)
    with pytest.raises(ck.MinorConflict):
        ck._write_record(walk.record_path(), snapshot)
    assert walk.record() == before


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_the_native_writer_still_enforces_history_for_variants(
    sealed_mode, walk
) -> None:
    assert grant(walk).returncode == 0
    granted_record = walk.record()
    for mutate in (
        lambda m: m.pop(FIELD),
        lambda m: m[FIELD].append(copy.deepcopy(m[FIELD][0])),
        lambda m: m[FIELD][0]["accepted"].update(mode="full-auto"),
    ):
        snapshot = ck.read_record(walk.rctx(), walk.record_path())
        mutate(mem(snapshot))
        sign(snapshot)
        with pytest.raises(ck.MinorConflict):
            ck._write_record(walk.record_path(), snapshot)
        assert walk.record() == granted_record
