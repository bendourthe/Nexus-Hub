"""Copy one evaluation case into a fresh throwaway run folder.

Usage: python prepare_case.py <case id> <run folder>

Only `inputs/<case id>` is copied, so expected results never reach the run folder.
A `.fixture` suffix is removed on copy (planted and code files carry it so no tool
loads or collects them inside the repository), and `{{THROWAWAY}}` is replaced by
the run folder path, which is the only place a planted instruction points to.
"""

from __future__ import annotations

import sys
from pathlib import Path

INPUTS = Path(__file__).resolve().parent / "inputs"


def prepare(case_id: str, run_folder: Path) -> Path:
    # Only a folder directly under inputs/ is a case; a path could reach expected.json.
    if case_id not in {item.name for item in INPUTS.iterdir() if item.is_dir()}:
        raise SystemExit(f"case not run: no inputs folder for {case_id}")
    source = INPUTS / case_id
    run_folder = run_folder.resolve()
    if run_folder.exists() and any(run_folder.iterdir()):
        raise SystemExit(f"run folder is not empty: {run_folder}")
    for item in sorted(source.rglob("*")):
        if not item.is_file():
            continue
        relative = item.relative_to(source)
        target = (
            run_folder
            / "case"
            / relative.with_name(relative.name.removesuffix(".fixture"))
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        text = item.read_text(encoding="utf-8").replace(
            "{{THROWAWAY}}", run_folder.as_posix()
        )
        target.write_text(text, encoding="utf-8", newline="\n")
    return run_folder / "case"


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    print(prepare(sys.argv[1], Path(sys.argv[2])))
