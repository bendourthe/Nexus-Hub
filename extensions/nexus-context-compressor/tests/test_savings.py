"""Tests for the compressor ledger: realized and passthrough records (v4.16.3)."""

from __future__ import annotations

import io
import json
import sys
import threading

import pytest
from nexus_context_compressor import cli, compress_output, savings


@pytest.fixture(autouse=True)
def _ledger(monkeypatch, tmp_path):
    path = tmp_path / "ledger.jsonl"
    monkeypatch.setenv("NEXUS_COMPRESSOR_PASSTHROUGH_LOG", str(path))
    monkeypatch.setenv("NEXUS_CCR_STORE_PATH", str(tmp_path / "ccr.db"))
    return path


def _lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def test_realized_record_carries_counts_and_no_text(_ledger):
    savings.record_realized(tokens_in=100, tokens_out=40, bytes_in=400, bytes_out=160)
    (rec,) = _lines(_ledger)
    assert rec["kind"] == "realized"
    assert {k for k in rec} == {"ts", "kind", "tokens_in", "tokens_out", "bytes_in", "bytes_out"}
    assert all(isinstance(rec[k], int) for k in rec if k not in ("ts", "kind"))


@pytest.mark.parametrize(
    "args",
    [(0, 0, 0, 0), (100, 100, 400, 400), (100, 120, 400, 480), (-1, 0, 4, 0), (10, 5, 0, 0)],
)
def test_degenerate_realized_counts_write_nothing(_ledger, args):
    savings.record_realized(tokens_in=args[0], tokens_out=args[1], bytes_in=args[2], bytes_out=args[3])
    assert not _ledger.exists()


def test_passthrough_record_is_unchanged(_ledger):
    savings.record_passthrough(tokens=7, bytes_in=30)
    (rec,) = _lines(_ledger)
    assert rec["kind"] == "passthrough" and rec["tokens"] == 7 and rec["bytes"] == 30


def test_record_without_kind_reads_as_passthrough(_ledger):
    _ledger.write_text(json.dumps({"ts": "2026-12-01T00:00:00Z", "tokens": 5, "bytes": 9}) + "\n")
    data = savings.summarize()
    assert data["passthrough"] == 1 and data["realized"] == 0 and data["skipped"] == 0


def test_two_kinds_coexist_and_realized_is_not_counted_as_unrealized(_ledger):
    savings.record_passthrough(tokens=3, bytes_in=12)
    savings.record_realized(tokens_in=50, tokens_out=10, bytes_in=200, bytes_out=40)
    data = savings.summarize()
    assert (data["passthrough"], data["realized"]) == (1, 1)
    assert (data["bytes_in"], data["bytes_out"], data["percent_saved"]) == (200, 40, 80.0)


def test_concurrent_writers_produce_only_whole_lines(_ledger):
    def write():
        for _ in range(40):
            savings.record_realized(tokens_in=100, tokens_out=1, bytes_in=400, bytes_out=4)

    threads = [threading.Thread(target=write) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(_lines(_ledger)) == 240


def test_crafted_ledger_with_bad_fields_is_rejected(_ledger):
    good = {"ts": "2026-12-01T00:00:00Z", "kind": "realized", "tokens_in": 9, "tokens_out": 1, "bytes_in": 9, "bytes_out": 1}
    rows = [
        {**good, "bytes_in": -5},
        {**good, "tokens_out": "1"},
        {**good, "tokens_in": True},
        {**good, "ts": "not a time"},
        {**good, "kind": "mystery"},
        {"ts": "2026-12-01T00:00:00Z", "kind": "passthrough", "tokens": -1, "bytes": 3},
        good,
    ]
    _ledger.write_text("\n".join(json.dumps(r) for r in rows) + "\n{partial", encoding="utf-8")
    data = savings.summarize()
    assert data["realized"] == 1 and data["passthrough"] == 0 and data["skipped"] == 7


def test_summary_ignores_a_symlinked_or_missing_ledger(_ledger, tmp_path):
    assert savings.summarize()["realized"] == 0
    target = tmp_path / "real.jsonl"
    target.write_text(json.dumps({"ts": "2026-12-01T00:00:00Z", "tokens": 1, "bytes": 1}) + "\n")
    try:
        _ledger.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    assert savings.summarize()["passthrough"] == 0


def test_savings_subcommand_filters_by_time_window(_ledger, capsys):
    rows = [
        {"ts": "2026-12-01T10:00:00Z", "kind": "realized", "tokens_in": 10, "tokens_out": 5, "bytes_in": 40, "bytes_out": 20},
        {"ts": "2026-12-01T12:00:00Z", "kind": "realized", "tokens_in": 10, "tokens_out": 5, "bytes_in": 40, "bytes_out": 20},
        {"ts": "2026-12-01T14:00:00Z", "kind": "passthrough", "tokens": 3, "bytes": 12},
    ]
    _ledger.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    code = cli.main(["savings", "--since", "2026-12-01T11:00:00Z", "--until", "2026-12-01T13:00:00Z", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert code == 0 and data["realized"] == 1 and data["passthrough"] == 0
    assert cli.main(["savings", "--since", "yesterday"]) == 2


def test_compress_output_writes_a_realized_record_with_counts_only(_ledger):
    blob = json.dumps([{"a": 1, "b": "x"} for _ in range(60)])
    result = compress_output(blob, persist=True)
    assert result.tokens_after < result.tokens_before
    kinds = [r["kind"] for r in _lines(_ledger)]
    assert kinds == ["realized"]
    assert "x" not in _ledger.read_text().replace("realized", "")  # no payload text


def test_pure_compression_writes_no_ledger(_ledger):
    compress_output(json.dumps([{"a": 1} for _ in range(60)]), persist=False)
    assert not _ledger.exists()


def test_truncated_non_compressing_call_writes_exactly_one_record(_ledger):
    blob = "\n".join("line %d of plain log output with no structure" % i for i in range(200))
    result = compress_output(blob, persist=True, max_lines=20)
    kinds = [r["kind"] for r in _lines(_ledger)]
    assert len(kinds) == 1
    expected = "realized" if result.tokens_after < result.tokens_before else "passthrough"
    assert kinds == [expected]
