"""`record correct-read` follows the approval mode through a signed member-history variant.

Releasing one recorded read file only frees a reservation, the same direction as
`correct-ci-read`. The mode-authorized entry carries no captured prompt; the entry validator
and the native append guard accept it only with a valid record signature, a valid entry seal,
a table row that proceeds for the entry mode and the stored mode, and a genuine run start.
"""

from __future__ import annotations

import copy

import pytest

from .test_permit_member_paths import (  # noqa: F401
    LEDGER,
    SESSION,
    Walk,
    ck,
    cm,
    effective,
    member,
    parallel,
    read_correct,
    real_case,
)

import approval_binding  # noqa: E402
import approval_mode as am  # noqa: E402

FIELD = "member_read_corrections"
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
    real_case(parallel)
    mode = sealed_mode[0]
    record = parallel.record()
    record["approvals"]["approval_mode"] = {"value": mode, "reason": "sealed", "counter": 1, "sealed_at": "t"}
    record["approvals"]["mode_authorizations"] = [{
        "action": "create", "origin": "mode-authorized", "mode": mode, "runner_launched": False,
        "at": "2026-01-01T00:00:00+00:00"}]
    parallel.write_record(record, resign=True)  # disposable fixture authority: a genuine, mode-approved start
    return parallel


def sign(repo, record) -> dict:
    record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
    return record


def entry_of(record) -> dict:
    return next(m for m in record["members"] if m["version"] == VERSION)[FIELD][0]


def valid(repo, record) -> bool:
    m = next(x for x in record["members"] if x["version"] == VERSION)
    return cm._read_correction_entry_valid(ck, record, m, m[FIELD][0])


def forge(record, **changes) -> dict:
    entry = entry_of(record)
    accepted = entry["accepted"]
    accepted.update(changes)
    accepted.pop("mode_mac", None)
    accepted["mode_mac"] = approval_binding.mode_entry_mac(
        ck._secret(create=False) or b"", "correct-read", entry["page"], accepted
    )
    return record


def grant(repo):
    return read_correct(repo, VERSION, LEDGER)


@pytest.mark.parametrize("sealed_mode", ["manual"], indirect=True)
def test_correct_read_in_manual_asks_and_writes_nothing(sealed_mode, walk) -> None:
    before = walk.record()
    result = grant(walk)
    assert result.returncode == 3 and "approval-not-covered" in result.stdout
    assert walk.record() == before


@pytest.mark.parametrize("sealed_mode", MODES, indirect=True)
def test_correct_read_proceeds_with_a_sealed_mode_authorized_entry(
    sealed_mode, walk
) -> None:
    mode, _env = sealed_mode
    raw = copy.deepcopy(member(walk, VERSION)["implementation"])
    assert LEDGER in effective(walk, VERSION)
    result = grant(walk)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith(
        f"CORRECTED {VERSION} read reservation"
    ) and result.stdout.rstrip().endswith(f"({mode} mode)")
    record = walk.record()
    accepted = entry_of(record)["accepted"]
    assert accepted["origin"] == "mode-authorized" and accepted["mode"] == mode
    assert not {
        "code",
        "round_nonce",
        "rendered_at",
        "text",
        "authorization_context",
    } & set(accepted)
    assert valid(walk, record) and walk.load().forced is None
    assert member(walk, VERSION)["implementation"] == raw
    assert LEDGER not in effective(walk, VERSION) and "docs/guide.md" in effective(
        walk, VERSION
    )


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_second_correction_changes_nothing(sealed_mode, walk) -> None:
    assert grant(walk).returncode == 0
    before = walk.record()
    grant(walk)
    assert walk.record() == before


@pytest.mark.parametrize("sealed_mode", MODES, indirect=True)
@pytest.mark.parametrize("damage", ["delete", "truncate"])
def test_correct_read_with_a_forged_mode_file_asks(sealed_mode, walk, damage) -> None:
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
def test_a_mode_weakened_after_the_run_started_asks_and_text_or_auto_session_keep_the_captured_flow(
    sealed_mode, walk
) -> None:
    before = walk.record()
    assert read_correct(walk, VERSION, LEDGER, "--text", "yes").returncode != 0
    assert read_correct(walk, VERSION, LEDGER, session="auto").returncode != 0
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
    repo, good = granted
    for field, value in (
        ("mode", "full-auto"),
        ("counter", 99),
        ("at", "2000-01-01T00:00:00+00:00"),
        ("runner_launched", True),
        ("sealed_at", "x"),
        ("reason", "other"),
    ):
        record = copy.deepcopy(good)
        entry_of(record)["accepted"][field] = value
        assert not valid(repo, sign(repo, record)), field
    for mutate in (
        lambda a: a.pop("mode_mac"),
        lambda a: a.update(mode_mac="0" * 64),
        lambda a: a.update(extra=True),
        lambda a: a.pop("origin"),
        lambda a: a.update(origin="captured"),
        lambda a: a.update(code="ABCD2345"),
    ):
        record = copy.deepcopy(good)
        mutate(entry_of(record)["accepted"])
        assert not valid(repo, sign(repo, record))


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_wrong_mode_stored_manual_or_start_less_variant_is_refused(
    sealed_mode, granted
) -> None:
    repo, good = granted
    for mode in ("manual", "yolo", None, "AUTO"):
        assert not valid(repo, sign(repo, forge(copy.deepcopy(good), mode=mode))), mode
    record = copy.deepcopy(good)
    record["approvals"]["approval_mode"] = {
        "value": "manual",
        "reason": "sealed",
        "counter": 1,
        "sealed_at": "t",
    }
    assert not valid(repo, sign(repo, record))
    record = copy.deepcopy(good)
    record["approvals"].pop("mode_authorizations", None)
    record["approvals"].pop("authorization_context", None)
    assert not valid(repo, sign(repo, record))


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_replayed_variant_is_refused(sealed_mode, granted) -> None:
    repo, good = granted
    other = copy.deepcopy(good)
    other["nonce"] = "another-run"
    assert not valid(repo, sign(repo, other))
    record = copy.deepcopy(good)
    entry_of(record)["page"]["member"] = "v0.5.2"
    assert not valid(repo, sign(repo, record))
    record = copy.deepcopy(good)
    entry_of(record)["page"]["path"] = "docs/guide.md"
    assert not valid(repo, sign(repo, record))


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_an_unsigned_record_is_refused_on_load(sealed_mode, granted) -> None:
    repo, good = granted
    record = copy.deepcopy(good)
    record["approvals_hmac"] = "0" * 64
    repo.write_record(record, resign=False)
    assert repo.load().forced is not None


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_the_native_writer_refuses_a_variant_without_its_append_grant(
    sealed_mode, walk
) -> None:
    before = walk.record()
    assert grant(walk).returncode == 0
    entry = copy.deepcopy(entry_of(walk.record()))
    walk.write_record(before, resign=True)
    snapshot = ck.read_record(walk.rctx(), walk.record_path())
    next(m for m in snapshot["members"] if m["version"] == VERSION).setdefault(
        FIELD, []
    ).append(entry)
    sign(walk, snapshot)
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
        mutate(next(m for m in snapshot["members"] if m["version"] == VERSION))
        sign(walk, snapshot)
        with pytest.raises(ck.MinorConflict):
            ck._write_record(walk.record_path(), snapshot)
        assert walk.record() == granted_record
