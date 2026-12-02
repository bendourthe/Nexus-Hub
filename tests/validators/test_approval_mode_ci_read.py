"""`record correct-ci-read` follows the approval mode through a signed member-history variant.

The mode-authorized entry carries no captured prompt. The shared capture validator and the
native append guard accept it only when the record's signature verifies, the entry's own
seal verifies, the entry's mode and the record's stored mode both permit the action, and the
run's start was genuine. A forged, unsigned, replayed, edited or wrong-mode variant is
refused, and so is a variant written without the native writer's append grant.
"""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import pytest

from .test_m5_manifest_permission import (  # noqa: F401
    SESSION,
    V415_READ_FIELD,
    _v415_ci_args,
    ck,
    v415_ci_case,
    v415_outputs_case,
)

import approval_binding  # noqa: E402
import approval_mode as am  # noqa: E402

MODES = ["auto", "full-auto"]
PATH = "scripts/ci/profiles.py"
MEMBER = "v4.15.4"


@pytest.fixture
def sealed_mode(request, tmp_path, monkeypatch):
    """Seal a mode before the fixture repository and its record exist."""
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


def _sign(record) -> None:
    record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")


@pytest.fixture
def ci_mode_case(sealed_mode, v415_ci_case):
    """The ci-read fixture with approval_mode.py installed beside its helpers and a genuine start."""
    mode, env = sealed_mode
    case, run, probe = v415_ci_case
    fx, _worker, _base, _version, path = case
    source = Path(__file__).resolve().parents[2] / "scripts"
    shutil.copy2(
        source / "approval_mode.py",
        fx.tmp / "ci-installed-scripts" / "approval_mode.py",
    )
    record = json.loads(path.read_text(encoding="utf-8"))
    record["approvals"]["approval_mode"] = {
        "value": mode,
        "reason": "sealed",
        "counter": 1,
        "sealed_at": "t",
    }
    record["approvals"]["mode_authorizations"] = [
        {
            "action": "create",
            "origin": "mode-authorized",
            "mode": mode,
            "runner_launched": False,
            "at": "2026-01-01T00:00:00+00:00",
        }
    ]
    _sign(record)
    path.write_text(
        json.dumps(record), encoding="utf-8"
    )  # disposable fixture authority only
    return mode, env, case, run, probe


def _grant(ci):
    _mode, _env, case, run, _probe = ci
    return run("record", "correct-ci-read", *_v415_ci_args(case))


def _record(case) -> dict:
    return json.loads(case[4].read_text(encoding="utf-8"))


def _entry(record) -> dict:
    member = next(m for m in record["members"] if m["version"] == MEMBER)
    return member[V415_READ_FIELD][0]


def _check(ci, record) -> list[bool]:
    """[record signature verifies, member-history entry is valid] for a record written to disk."""
    _mode, _env, case, _run, probe = ci
    case[4].write_text(json.dumps(record), encoding="utf-8")
    result = probe(
        "m=next(x for x in record['members'] if x['version']=='v4.15.4'); "
        "e=m['v415_ci_read_corrections'][0]; "
        "print(json.dumps([bool(cm._verified(ck,rctx,'v4.15',record)), "
        "bool(cm._v415_ci_read_valid(ck,rctx,record,m,e))]))"
    )
    if result.returncode != 0 and "record-tampered" in result.stderr:
        return [False, False]  # an unsigned record is refused before any entry is read
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def _forge(record, **changes) -> dict:
    """The entry with fields changed and its own seal recomputed (a forger who holds the secret)."""
    entry = _entry(record)
    accepted = entry["accepted"]
    accepted.update(changes)
    accepted.pop("mode_mac", None)
    accepted["mode_mac"] = approval_binding.mode_entry_mac(
        ck._secret(create=False) or b"", "correct-ci-read", entry["page"], accepted
    )
    return record


@pytest.mark.parametrize("v415_outputs_case", [MEMBER], indirect=True)
@pytest.mark.parametrize("sealed_mode", ["manual"], indirect=True)
def test_correct_ci_read_in_manual_asks_and_writes_nothing(ci_mode_case) -> None:
    _mode, _env, case, _run, _probe = ci_mode_case
    before = case[4].read_bytes()
    result = _grant(ci_mode_case)
    assert result.returncode == 3 and "BLOCKED: approval-not-covered" in result.stdout
    assert case[4].read_bytes() == before


@pytest.mark.parametrize("v415_outputs_case", [MEMBER], indirect=True)
@pytest.mark.parametrize("sealed_mode", MODES, indirect=True)
def test_correct_ci_read_proceeds_with_a_sealed_mode_authorized_entry(
    ci_mode_case,
) -> None:
    mode, _env, case, _run, probe = ci_mode_case
    before = _record(case)
    original = copy.deepcopy(
        next(m for m in before["members"] if m["version"] == MEMBER)["implementation"]
    )
    result = _grant(ci_mode_case)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (
        result.stdout.strip()
        == f"CORRECTED dormant CI read reservation {MEMBER} ({mode} mode)"
    )
    granted = _record(case)
    accepted = _entry(granted)["accepted"]
    assert accepted["origin"] == "mode-authorized" and accepted["mode"] == mode
    assert not {
        "code",
        "round_nonce",
        "rendered_at",
        "text",
        "authorization_context",
    } & set(accepted)
    assert len(accepted["mode_mac"]) == 64
    assert _check(ci_mode_case, copy.deepcopy(granted)) == [True, True]
    member = next(m for m in granted["members"] if m["version"] == MEMBER)
    assert member["implementation"] == original and not member.get("start_head")
    reads = probe(
        "print(json.dumps(cm.effective_read_paths(ck,rctx,record,member,member)))"
    )
    assert reads.returncode == 0 and json.loads(reads.stdout) == ["src/input.txt"]


@pytest.mark.parametrize("v415_outputs_case", [MEMBER], indirect=True)
@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_second_correction_is_refused(ci_mode_case) -> None:
    _mode, _env, case, _run, _probe = ci_mode_case
    assert _grant(ci_mode_case).returncode == 0
    before = case[4].read_bytes()
    assert _grant(ci_mode_case).returncode != 0
    assert case[4].read_bytes() == before


@pytest.mark.parametrize("v415_outputs_case", [MEMBER], indirect=True)
@pytest.mark.parametrize("sealed_mode", MODES, indirect=True)
@pytest.mark.parametrize("damage", ["delete", "truncate"])
def test_correct_ci_read_with_a_forged_mode_file_asks(ci_mode_case, damage) -> None:
    _mode, env, case, _run, _probe = ci_mode_case
    path = am.mode_path(env)
    if damage == "delete":
        path.unlink()
    else:
        path.write_text("{", encoding="utf-8")
    before = case[4].read_bytes()
    result = _grant(ci_mode_case)
    assert result.returncode == 3 and "BLOCKED: approval-not-covered" in result.stdout
    assert case[4].read_bytes() == before


@pytest.mark.parametrize("v415_outputs_case", [MEMBER], indirect=True)
@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_correct_ci_read_keeps_the_captured_flow_for_an_auto_session(
    ci_mode_case,
) -> None:
    _mode, _env, case, run, _probe = ci_mode_case
    before = case[4].read_bytes()
    result = run("record", "correct-ci-read", *_v415_ci_args(case, session="auto"))
    assert result.returncode != 0 and case[4].read_bytes() == before


@pytest.mark.parametrize("v415_outputs_case", [MEMBER], indirect=True)
@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_mode_weakened_after_the_run_started_asks(ci_mode_case) -> None:
    _mode, env, case, _run, _probe = ci_mode_case
    am.write("manual", am.Proof("presence"), env)
    before = case[4].read_bytes()
    result = _grant(ci_mode_case)
    assert result.returncode == 3 and case[4].read_bytes() == before


# ----------------------------------------------------------------------------- refused variants


@pytest.fixture
def granted(ci_mode_case):
    assert _grant(ci_mode_case).returncode == 0
    return ci_mode_case, _record(ci_mode_case[2])


@pytest.mark.parametrize("v415_outputs_case", [MEMBER], indirect=True)
@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_an_edited_field_with_the_old_seal_is_refused(granted) -> None:
    ci, good = granted
    for field, value in (
        ("mode", "full-auto"),
        ("counter", 99),
        ("at", "2000-01-01T00:00:00+00:00"),
        ("runner_launched", True),
        ("sealed_at", "x"),
        ("reason", "other"),
    ):
        record = copy.deepcopy(good)
        _entry(record)["accepted"][field] = value
        _sign(record)
        assert _check(ci, record) == [True, False], field


@pytest.mark.parametrize("v415_outputs_case", [MEMBER], indirect=True)
@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_an_unsigned_or_reshaped_variant_is_refused(granted) -> None:
    ci, good = granted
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
        mutate(_entry(record)["accepted"])
        _sign(record)
        assert _check(ci, record)[1] is False
    record = copy.deepcopy(good)
    record["approvals_hmac"] = "0" * 64
    assert _check(ci, record)[0] is False


@pytest.mark.parametrize("v415_outputs_case", [MEMBER], indirect=True)
@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_wrong_mode_variant_is_refused_even_with_a_valid_seal(granted) -> None:
    ci, good = granted
    for mode in ("manual", "yolo", None, "AUTO"):
        record = _forge(copy.deepcopy(good), mode=mode)
        _sign(record)
        assert _check(ci, record) == [True, False], mode


@pytest.mark.parametrize("v415_outputs_case", [MEMBER], indirect=True)
@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_variant_in_a_record_stored_as_manual_is_refused(granted) -> None:
    ci, good = granted
    record = copy.deepcopy(good)
    record["approvals"]["approval_mode"] = {
        "value": "manual",
        "reason": "sealed",
        "counter": 1,
        "sealed_at": "t",
    }
    _sign(record)
    assert _check(ci, record) == [True, False]


@pytest.mark.parametrize("v415_outputs_case", [MEMBER], indirect=True)
@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_replayed_variant_is_refused(granted) -> None:
    ci, good = granted
    other = copy.deepcopy(good)
    other["nonce"] = "another-run"
    _sign(other)
    assert _check(ci, other) == [True, False]
    record = copy.deepcopy(good)
    _entry(record)["page"]["member"] = "v4.15.2"
    _sign(record)
    assert _check(ci, record) == [True, False]
    record = copy.deepcopy(good)
    _entry(record)["page"]["checkpoint"] = "0" * 40
    _sign(record)
    assert _check(ci, record) == [True, False]


@pytest.mark.parametrize("v415_outputs_case", [MEMBER], indirect=True)
@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_a_variant_without_a_genuine_start_is_refused(granted) -> None:
    ci, good = granted
    record = copy.deepcopy(good)
    record["approvals"].pop("mode_authorizations", None)
    _sign(record)
    assert _check(ci, record) == [True, False]
    record = copy.deepcopy(good)
    record["approvals"]["mode_authorizations"][0]["runner_launched"] = True
    _sign(record)
    assert _check(ci, record) == [True, False]


def _writer(ci, body: str):
    _mode, _env, case, _run, probe = ci
    return probe(
        "\n@cm.minor_writer\ndef mutate(ck,args):\n"
        f"{body}"
        "    record['approvals_hmac']=ck._sign(record,ck._secret(create=False) or b'')\n"
        "    ck._write_record(cm.record_file(ck,rctx,'v4.15'),record)\n"
        f"mutate(ck,argparse.Namespace(repo={str(case[0].work)!r},minor='v4.15',session={SESSION!r}))\n"
    )


@pytest.mark.parametrize("v415_outputs_case", [MEMBER], indirect=True)
@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_the_native_writer_refuses_a_variant_without_its_append_grant(
    ci_mode_case,
) -> None:
    _mode, _env, case, _run, _probe = ci_mode_case
    before = case[4].read_bytes()
    assert _grant(ci_mode_case).returncode == 0
    entry = _entry(_record(case))
    case[4].write_bytes(before)
    result = _writer(
        ci_mode_case,
        f"    member['v415_ci_read_corrections']=[json.loads({json.dumps(entry)!r})]\n",
    )
    assert (
        result.returncode != 0 and "v415-ci-read-append-not-captured" in result.stderr
    ), (result.stdout + result.stderr)
    assert case[4].read_bytes() == before


@pytest.mark.parametrize("v415_outputs_case", [MEMBER], indirect=True)
@pytest.mark.parametrize("sealed_mode", ["auto"], indirect=True)
def test_the_native_writer_still_enforces_history_for_variants(ci_mode_case) -> None:
    _mode, _env, case, _run, _probe = ci_mode_case
    assert _grant(ci_mode_case).returncode == 0
    granted = case[4].read_bytes()
    for mutation in (
        "member.pop(cm.V415_CI_READ_CORRECTION)",
        "member[cm.V415_CI_READ_CORRECTION].append(member[cm.V415_CI_READ_CORRECTION][0])",
        "member[cm.V415_CI_READ_CORRECTION][0]['accepted']['mode']='full-auto'",
        "member[cm.V415_CI_READ_CORRECTION][0]['accepted']['counter']=True",
    ):
        result = _writer(ci_mode_case, f"    {mutation}\n")
        assert result.returncode != 0 and "v415-ci-read-" in result.stderr, (
            result.stdout + result.stderr
        )
        assert case[4].read_bytes() == granted
