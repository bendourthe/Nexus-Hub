# Deep Audit Profile

A profile of `security-review` for the changes where a missed finding costs most. It reuses that skill's parts and outcomes and adds three things: hunter waves, a failing proof test for every confirmed finding, and a clear end point.

## When to Run

Run it when either is true:

- the user asks for a full or deep security audit
- the change modifies executable code in a security area, as listed in the **security** row of [persona selection](../../multi-agent-code-review/references/persona-selection.md), which owns that list

A change to prose, documentation, or catalog content does not trigger it. With no trigger, run the standard review.

## Parts Reused

Follow these where `security-review` defines them. This file does not restate them.

| Part | Owner |
|---|---|
| Coverage denominator | [SKILL.md](../SKILL.md), Step 0 |
| Traversal ledger | [SKILL.md](../SKILL.md), Step 3A |
| Rejection Gate | `[[adversarial-verifier]]`, through [SKILL.md](../SKILL.md), Step 4 |
| `needs-live-validation` | `[[pentest-reporting]]` |
| Closure gate and outcomes | [SKILL.md](../SKILL.md), Step 5 |

## Hunter Waves

Split the ledger units among hunters. Run one wave, with at most four hunters; a host without subagents walks the units itself, one at a time. A second wave needs a named gap the first one left.

Each hunter returns candidates, and each candidate names:

- the lower-trust actor
- the input that is accepted
- the control that should reject it
- the path from the entry point to the sink
- a fix at the source

A candidate missing one of these goes back to the hunter. Every candidate then passes through the Rejection Gate.

## Proof Tests

A finding is `confirmed` only with a **failing proof test**: an automated test that asserts the secure behavior, so it fails on the current code and passes once the defect is fixed. A demonstration script that prints what it got is not one. Write it with `[[bug-reproduction-test-generator]]`.

Run a proof test only under the safety floor, all four parts:

1. **No credentials:** start the test process with a minimal environment, with credentials and tokens removed and the home folder pointed at an empty folder inside the throwaway parent.
2. **Throwaway copy:** the working folder is inside a disposable copy of the project.
3. **No network:** the test opens no connection; say so when the host cannot enforce it.
4. **Sentinel targets:** the test creates its own marker files or records inside the throwaway parent and targets those, never a real path, account, or service.

The floor limits accidents; it does not contain hostile code, which can still reach files the account can read. When the code under test comes from outside the team, prefer a container.

Beside each confirmed finding, record the test file, its failing result, and either `host, floor applied` or the container used.

## End Point

The audit ends at confirmed with a failing proof. It changes no product code, and its test files stay in the throwaway copy, so it also fits a read-only `/review`. The fix and the rerun belong to the caller (`[[security-patch-advisor]]`, or the final phase of `/implement`), and a separate read-only verifier signs the result before and after the fix.

## When Something Is Missing

- **No trigger:** do not run the profile.
- **No container, and the safety floor cannot be applied:** the finding stays pending through `needs-live-validation`, with the blocker named and no severity.
- **A hunter and the Rejection Gate disagree:** the gate's cited evidence decides. A disagreement that stays open leaves the finding pending, never confirmed.
