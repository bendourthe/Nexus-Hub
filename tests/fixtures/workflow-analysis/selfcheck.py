"""Self-checks for the workflow-analysis fixture (stdlib only).

Run: python selfcheck.py [--freeze]

Establishes the seeded defect and the healthy control by calling the fixture
source in-process, and verifies the frozen hashes. --freeze rewrites hashes.json.
Not an analysis runner, parser, or report generator.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "source"


def tree_hash(root: Path, only: set[str] | None = None, skip: set[str] | None = None) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        rel = path.relative_to(root).as_posix()
        if only is not None and rel not in only:
            continue
        if skip is not None and rel in skip:
            continue
        digest.update(rel.encode("utf-8") + b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def compute_hashes() -> dict[str, str]:
    return {
        "source_code": tree_hash(SOURCE, skip={"REQUIREMENTS.md"}),
        "requirements": tree_hash(SOURCE, only={"REQUIREMENTS.md"}),
        "oracle": tree_hash(HERE, only={"oracle.json"}),
    }


def check_behavior() -> list[str]:
    sys.path.insert(0, str(SOURCE))
    from shop import auth, checkout, refunds, store, warehouse_sync

    problems: list[str] = []
    me = {"role": "customer", "id": "c1"}
    support = {"role": "support", "id": "s1"}

    store.reset()
    checkout.checkout(me, "c1", "o1", 500, "k1")
    checkout.checkout(me, "c1", "o1", 500, "k1")
    if len(store.CHARGES) != 1:
        problems.append("healthy control: repeated key charged more than once")
    try:
        checkout.checkout({"role": "customer", "id": "c2"}, "c1", "o2", 500, "k2")
        problems.append("healthy control: other caller was not denied")
    except auth.Denied:
        pass

    refunds.refund_order(support, "o1")
    refunds.refund_order(support, "o1")
    if len(store.LEDGER) != 2:
        problems.append("seeded defect not present: duplicate refund should credit twice")
    try:
        refunds.refund_order(me, "o1")
        problems.append("refund by a non-support caller was not denied")
    except auth.Denied:
        pass

    class Slow:
        def reserve(self, order_id: str, amount: int) -> None:
            raise warehouse_sync.WarehouseTimeout()

    if warehouse_sync.reserve_stock("o1", Slow()) != "unknown":
        problems.append("timeout case should leave the reservation unknown")
    return problems


def main() -> int:
    hashes = compute_hashes()
    frozen_path = HERE / "hashes.json"
    if "--freeze" in sys.argv:
        frozen_path.write_text(json.dumps(hashes, indent=2) + "\n", encoding="utf-8")
        print("frozen", json.dumps(hashes))
        return 0
    problems = check_behavior()
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
    for key, value in hashes.items():
        if frozen.get(key) != value:
            problems.append(f"hash mismatch: {key}")
    for item in problems:
        print("FAIL", item)
    print("selfcheck", "FAILED" if problems else "OK")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
