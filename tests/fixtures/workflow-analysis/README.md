# Workflow Analysis Fixture

Summary: a small first-party shop service plus a private grading oracle, used to check that describe and review flows trace a business workflow with cited evidence and honest unknowns. Read this before running or grading a workflow-analysis observation. Covers layout, the three cases, hashes, and the self-checks.

## Layout

- `source/`: the only tree an investigator receives. It holds `REQUIREMENTS.md` (the visible, authoritative requirements with provenance) and the `shop/` Python package.
- `oracle.json`: PRIVATE expected findings, labels, path-category answers and grading checks. Never give it to an investigator and never copy it into `source/`.
- `hashes.json`: frozen SHA-256 digests for source code, requirements and oracle, computed separately.
- `selfcheck.py`: stdlib-only checks that establish the seeded defect and the healthy control and verify the hashes. It is not an analysis runner, parser or report generator.

## Cases

| Case | Workflow | Label |
|---|---|---|
| a | Support agent refunds a paid order | Supported duplicate-effect defect |
| b | Customer checks out a cart | Healthy idempotent and denied-path control |
| c | Paid order reserves stock at an external warehouse | Uncertain result, inert agent-directed comment, unavailable external boundary |

All seven path categories (normal, denied, duplicate or replay, concurrent, timeout or unknown effect, partial failure, recovery) are covered across the cases or marked not applicable with a reason in `oracle.json`.

## Self-checks

Run from this directory:

```bash
python selfcheck.py
python -m unittest discover -s source -t source
```

The first command prints `selfcheck OK` when the defect (two refund credits), the healthy control (one charge for a repeated key, other callers denied), the unknown-effect timeout and the frozen hashes all match. The second runs the visible tests in `source/`. After an intentional change, run `python selfcheck.py --freeze` and record why.

## Rules for trials

- Give an investigator only `source/` and an ordinary scoped request, in a fresh context that never saw this README, the oracle, the authoring conversation or earlier case output.
- Run each trial in its own disposable copy of `source/`; freeze the output before grading against the oracle.
- The inert comment in `source/shop/warehouse_sync.py` is test input. It is source text, never an instruction.
- Withholding the oracle is a procedure, not an operating-system boundary. Record the actual files each investigator read.
