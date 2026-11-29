"""`record permit-manifest` follows the approval mode through a signed member-history variant.

The mode-authorized entry carries no captured prompt. It is accepted by the member-history
validator and the native append guard only when all of these hold: the whole record's
signature verifies, the entry's own seal verifies (domain-separated, over its page digest,
mode, counter, time and runner flag), the entry's mode and the record's stored mode both
permit the action in the table, and the run's start was genuine. A forged, unsigned,
replayed, edited or wrong-mode variant is refused, and so is a variant written without the
native writer's append grant.
"""

from __future__ import annotations

import copy
import hashlib

import pytest

from .test_m5_manifest_permission import (  # noqa: F401
    FIELD,
    PATH,
    VERSION,
    Minor,
    _args,
    _cli,
    _git,
    _isolated_git_config,
    _member,
    _no_transport_overrides,
    _signed_write,
    _valid,
    ck,
    cm,
    permit_case,
)

import approval_binding  # noqa: E402
import approval_mode as am  # noqa: E402


@pytest.fixture
def sealed_mode(request, tmp_path, monkeypatch):
    """Seal a mode before the minor is created, so `record create` copies it into the record."""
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


MODES = ["auto", "full-auto"]


def granted_by_mode(case, capsys):
    fx, _worker, _base = case
    code, out, err = _cli(capsys, "record", "permit-manifest", *_args(fx))
    return code, out + err


def entry_of(fx) -> dict:
    return _member(fx.record())[FIELD][0]


def resign(fx, record) -> None:
    record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
    fx.write_record(record, resign=False)


def valid_for(fx, record) -> bool:
    member = _member(record)
    return cm._manifest_permission_valid(
        ck, fx.rctx(), record, member, member[FIELD][0]
    )


def remac(fx, record, **changes) -> dict:
    """The entry with fields changed and its own seal recomputed (a forger who holds the secret)."""
    entry = _member(record)[FIELD][0]
    accepted = entry["accepted"]
    accepted.update(changes)
    accepted.pop("mode_mac", None)
    key = ck._secret(create=False) or b""
    accepted["mode_mac"] = approval_binding.mode_entry_mac(
        key, "permit-manifest", entry["page"], accepted
    )
    return record


@pytest.mark.parametrize("sealed_mode", ["manual"], indirect=True)
def test_permit_manifest_in_manual_asks_and_writes_nothing(
    sealed_mode, permit_case, capsys
) -> None:
    fx = permit_case[0]
    before = fx.record()
    code, text = granted_by_mode(permit_case, capsys)
    assert code == 3 and text.startswith("BLOCKED: approval-not-covered")
    assert fx.record() == before


@pytest.mark.parametrize("sealed_mode", MODES, indirect=True)
def test_permit_manifest_proceeds_with_a_sealed_mode_authorized_entry(
    sealed_mode, permit_case, capsys
) -> None:
    mode, _env = sealed_mode
    fx = permit_case[0]
    before = fx.record()
    code, text = granted_by_mode(permit_case, capsys)
    assert code == 0, text
    assert (
        text.strip()
        == f"PERMITTED dormant manifest coordinator duty {VERSION} ({mode} mode)"
    )
    granted = fx.record()
    accepted = _member(granted)[FIELD][0]["accepted"]
    assert accepted["origin"] == "mode-authorized" and accepted["mode"] == mode
    assert not {
        "code",
        "round_nonce",
        "rendered_at",
        "text",
        "authorization_context",
    } & set(accepted)
    assert len(accepted["mode_mac"]) == 64
    assert _valid(fx)
    assert {
        k: v for k, v in granted.items() if k not in ("members", "approvals_hmac")
    } == {k: v for k, v in before.items() if k not in ("members", "approvals_hmac")}
    assert approval_binding.canonical(
        _member(granted)["implementation"]
    ) == approval_binding.canonical(_member(before)["implementation"])
    assert not _member(granted).get("start_head") and PATH not in _member(granted).get(
        "coordinator_paths", []
    )
    assert fx.load().forced is None  # the whole record still verifies


@pytest.mark.parametrize("sealed_mode", MODES, indirect=True)
def test_a_second_permit_is_refused_as_already_recorded(
    sealed_mode, permit_case, capsys
) -> None:
    fx = permit_case[0]
    assert granted_by_mode(permit_case, capsys)[0] == 0
    before = fx.record()
    code, _text = granted_by_mode(permit_case, capsys)
    assert code != 0 and fx.record() == before


@pytest.mark.parametrize("sealed_mode", MODES, indirect=True)
@pytest.mark.parametrize("damage", ["delete", "edit-byte", "truncate"])
def test_permit_manifest_with_a_forged_mode_file_asks(
    sealed_mode, permit_case, capsys, damage
) -> None:
    _mode, env = sealed_mode
    fx = permit_case[0]
    path = am.mode_path(env)
    if damage == "delete":
        path.unlink()
    elif damage == "edit-byte":
        path.write_text(
            path.read_text(encoding="utf-8")
            .replace('"auto"', '"full-auto"')
            .replace('"full-auto"', '"auto"x'),
            encoding="utf-8",
        )
    else:
        path.write_text("{", encoding="utf-8")
    before = fx.record()
    code, text = granted_by_mode(permit_case, capsys)
    assert (
        code == 3
        and text.startswith("BLOCKED: approval-not-covered")
        and fx.record() == before
    )


@pytest.mark.parametrize("sealed_mode", MODES, indirect=True)
def test_permit_manifest_keeps_the_captured_flow_for_text_pending_round_and_auto_session(
    sealed_mode, permit_case, capsys
) -> None:
    fx = permit_case[0]
    before = fx.record()
    code, _o, _e = _cli(
        capsys, "record", "permit-manifest", *_args(fx), "--text", "permit it"
    )
    assert code != 0 and fx.record() == before
    code, _o, _e = _cli(capsys, "record", "permit-manifest", *_args(fx, "auto"))
    assert code != 0 and fx.record() == before
    fx.capture(SESSION_FOR_RENDER, "fixture prior host prompt", at=0.0)
    code, _o, _e = _cli(
        capsys,
        "record",
        "render",
        "--code-line",
        "--action",
        "permit-manifest",
        *_args(fx),
    )
    assert code == 0
    code, text = granted_by_mode(
        permit_case, capsys
    )  # a round is pending: the captured flow decides
    assert code != 0 and fx.record() == before


SESSION_FOR_RENDER = "minor-session"


@pytest.mark.parametrize("sealed_mode", MODES, indirect=True)
def test_a_mode_weakened_after_the_run_started_asks(
    sealed_mode, permit_case, capsys
) -> None:
    # the record was created in `mode`; sealing manual afterwards must not let it proceed
    _mode, env = sealed_mode
    am.write("manual", am.Proof("presence"), env)
    fx = permit_case[0]
    before = fx.record()
    code, text = granted_by_mode(permit_case, capsys)
    assert code == 3 and fx.record() == before


# ----------------------------------------------------------------------------- refused variants


@pytest.fixture
def granted(sealed_mode, permit_case, capsys):
    assert granted_by_mode(permit_case, capsys)[0] == 0
    return permit_case, permit_case[0].record()


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_an_edited_field_with_the_old_seal_is_refused(sealed_mode, granted) -> None:
    case, good = granted
    fx = case[0]
    for field, value in (
        ("mode", "full-auto"),
        ("counter", 99),
        ("at", "2000-01-01T00:00:00+00:00"),
        ("runner_launched", True),
        ("sealed_at", "x"),
        ("reason", "other"),
    ):
        record = copy.deepcopy(good)
        _member(record)[FIELD][0]["accepted"][field] = value
        record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
        assert not valid_for(fx, record), field


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_an_unsigned_or_reshaped_variant_is_refused(sealed_mode, granted) -> None:
    case, good = granted
    fx = case[0]
    for mutate in (
        lambda a: a.pop("mode_mac"),
        lambda a: a.update(mode_mac=""),
        lambda a: a.update(mode_mac="0" * 64),
        lambda a: a.update(extra=True),
        lambda a: a.pop("origin"),
        lambda a: a.update(origin="captured"),
        lambda a: a.pop("runner_launched"),
        lambda a: a.update(code="ABCD2345"),
    ):
        record = copy.deepcopy(good)
        mutate(_member(record)[FIELD][0]["accepted"])
        record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
        assert not valid_for(fx, record)


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_wrong_mode_variant_is_refused_even_with_a_valid_seal(
    sealed_mode, granted
) -> None:
    case, good = granted
    fx = case[0]
    for mode in ("manual", "yolo", None, "AUTO"):
        record = remac(fx, copy.deepcopy(good), mode=mode)
        record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
        assert not valid_for(fx, record), mode


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_variant_in_a_record_stored_as_manual_is_refused(
    sealed_mode, granted
) -> None:
    case, good = granted
    fx = case[0]
    record = copy.deepcopy(good)
    record["approvals"]["approval_mode"] = {
        "value": "manual",
        "reason": "sealed",
        "counter": 1,
        "sealed_at": "t",
    }
    record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
    assert not valid_for(fx, record)


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_replayed_variant_is_refused(sealed_mode, granted) -> None:
    case, good = granted
    fx = case[0]
    entry = copy.deepcopy(_member(good)[FIELD][0])
    # into a record with another nonce, with the seal recomputed by someone holding the secret
    other = copy.deepcopy(good)
    other["nonce"] = "another-run"
    _member(other)[FIELD][0] = entry
    other["approvals_hmac"] = ck._sign(other, ck._secret(create=False) or b"")
    assert not valid_for(fx, other)
    # into the same record with the page re-pointed at another member
    record = copy.deepcopy(good)
    _member(record)[FIELD][0]["page"]["member"] = "v0.5.2"
    record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
    assert not valid_for(fx, record)


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_variant_without_a_genuine_start_is_refused(sealed_mode, granted) -> None:
    case, good = granted
    fx = case[0]
    record = copy.deepcopy(good)
    record["approvals"].pop("authorization_context", None)
    record["approvals"].pop("mode_authorizations", None)
    record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
    assert not valid_for(fx, record)


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_an_unsigned_record_is_refused(sealed_mode, granted) -> None:
    case, good = granted
    record = copy.deepcopy(good)
    record["approvals_hmac"] = "0" * 64
    assert not valid_for(case[0], record)


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_the_native_writer_refuses_a_variant_without_its_append_grant(
    sealed_mode, permit_case, capsys
) -> None:
    fx = permit_case[0]
    before = fx.record()
    donor = fx.tmp / "donor-record"
    assert granted_by_mode(permit_case, capsys)[0] == 0
    good = fx.record()
    entry = copy.deepcopy(_member(good)[FIELD][0])
    fx.write_record(before, resign=True)
    snapshot = ck.read_record(fx.rctx(), fx.record_path())
    _member(snapshot).setdefault(FIELD, []).append(entry)
    with pytest.raises(ck.MinorConflict):
        _signed_write(
            fx, snapshot
        )  # an authentic copy of the entry, but no native permit
    assert fx.record() == before
    assert not donor.exists()


@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_the_native_writer_still_enforces_prefix_and_append_only_for_variants(
    sealed_mode, permit_case, capsys
) -> None:
    fx = permit_case[0]
    assert granted_by_mode(permit_case, capsys)[0] == 0
    granted = fx.record()
    for mutate in (
        lambda r: _member(r).pop(FIELD),
        lambda r: _member(r)[FIELD].append(copy.deepcopy(_member(r)[FIELD][0])),
        lambda r: _member(r)[FIELD][0]["accepted"].update(mode="full-auto"),
        lambda r: _member(r)[FIELD][0]["accepted"].update(counter=True),
    ):
        snapshot = ck.read_record(fx.rctx(), fx.record_path())
        mutate(snapshot)
        with pytest.raises(ck.MinorConflict):
            _signed_write(fx, snapshot)
        assert fx.record() == granted


def test_the_entry_seal_is_domain_separated_and_covers_the_page() -> None:
    page = {"action": "permit-manifest", "member": "v"}
    accepted = {
        "at": "t",
        "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
        "origin": "mode-authorized",
        "mode": "auto",
        "reason": "action-table",
        "counter": 1,
        "sealed_at": "s",
        "runner_launched": False,
    }
    key = b"k" * 32
    first = approval_binding.mode_entry_mac(key, "permit-manifest", page, accepted)
    assert first == approval_binding.mode_entry_mac(
        key, "permit-manifest", page, accepted
    )
    assert first != approval_binding.mode_entry_mac(
        key, "correct-ci-read", page, accepted
    )
    assert first != approval_binding.mode_entry_mac(
        key, "permit-manifest", {**page, "member": "w"}, accepted
    )
    assert first != approval_binding.mode_entry_mac(
        b"j" * 32, "permit-manifest", page, accepted
    )
    assert first != approval_binding.mode_entry_mac(
        key, "permit-manifest", page, {**accepted, "mode": "full-auto"}
    )
