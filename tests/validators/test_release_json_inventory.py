"""Archive scans must inspect the entire bounded historical release record."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import minor_close as mc  # noqa: E402

SOURCE = "docs/releases/v2/v2.17"
MOVES = [(SOURCE, "docs/archives/v2/v2.17")]
MIB = 1024 * 1024


def write_record(root: Path, name: str, size: int) -> bytes:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    tail = b'","ref":"docs/releases/v2/v2.17/plans/sample.md"}'
    data = b'{"pad":"' + b"x" * (size - len(tail) - 8) + tail
    assert len(data) == size
    path.write_bytes(data)
    return data


def test_full_historical_record(tmp_path: Path) -> None:
    name = SOURCE + "/development/snapshot.json"
    data = write_record(tmp_path, name, 4 * MIB)
    result = mc.reference_inventory(tmp_path, [name], MOVES)
    assert not result["incomplete"] and result["blocking"] == 0
    assert result["scanned"] == result["total_findings"] == 1
    assert result["findings"][0]["category"] == "historical"
    assert (tmp_path / name).read_bytes() == data


@pytest.mark.parametrize(("name", "size"), [
    (SOURCE + "/development/snapshot.json", 4 * MIB + 1),
    ("docs/releases/v2/v2.16/development/receipt.json", 2 * MIB + 1),
    (SOURCE + "0/development/receipt.json", 2 * MIB + 1),
    (SOURCE + "/settings.json", 2 * MIB + 1),
    (SOURCE + "/development/script.py", 2 * MIB + 1),
    ("evidence/live.json", 2 * MIB + 1),
])
def test_limit_remains_enforced(tmp_path: Path, name: str, size: int) -> None:
    write_record(tmp_path, name, size)
    result = mc.reference_inventory(tmp_path, [name], MOVES)
    assert result["incomplete"] and result["omitted"] == 1
