# Decision: Add the three closing classes to an existing one-plan run through a reviewed round

Status: proposed - `record add-class <plan>` appends `carry-gaps`, `archive-minor` and `minor-close-pr` to a live schema-1 record after one genuine captured decision.
Date: 2026-12-01
Author: Ben Dourthe
Template: Nygard

## Problem

A real standalone run (a plan of a separate project, schema-1 record with two accepted plan amendments) was created without `carry-gaps`, `archive-minor` and `minor-close-pr`. Its plan is the last of its minor, so completion needs all three. `minor_close.py carry` refuses with `approval-not-covered` because `_has_class` needs the exact class in the signed record.

No native route can add them:

- `record answer` appends only the class `answer`.
- `record amend-plan` refuses authority changes by design.
- `record add-class` and its render action require `--minor`, and the minor route accepts only `archive-member`.
- The only remaining path, `record retire` plus a new run, discards the approvals, blocker history and amendments of work that is otherwise complete.

## Contract answers

These properties are kept:

- Authority is added only by a genuine captured owner answer to a page the tool derived. An agent line is never an approval.
- The signed record is rewritten only by appending; every earlier byte of approvals, amendments and blockers stays.
- A plan edit and an authority addition are separate rounds, so a plan amendment still cannot carry authority.

## Proposal

`record render --action add-class <plan> --session ID --class X [--class Y ...]` and `record add-class <plan> --session ID --class X ...` act on a verified, live, schema-1 record of the named session that is still bound to the current plan file. Only `carry-gaps`, `archive-minor` and `minor-close-pr` are addable, each named once and not already held. `minor-close-pr` needs `archive-minor`. The page action is `add-plan-class` and binds the record nonce, the digest of the record bytes, the classes to add and the classes held. Consuming appends one class entry per class with its capture receipt and signs the record again. `carry-gaps` gets no `named` list.

## Alternatives considered

- **Hand-edit and re-seal the record.** Rejected: it forges authority and breaks the tamper guarantee.
- **Extend `amend-plan` to accept authority.** Rejected: it would let a plan edit carry authority, which the amendment page promises it cannot.
- **Retire the run and start a new one.** Rejected: it discards approvals, blocker history and accepted amendments of finished work.
- **Reuse the minor `add-class` page.** Rejected: that page and its `archive-member` check belong to schema-2 records; a separate page action keeps both surfaces strict.
- **One round per class.** Rejected: three owner pastes for one closing decision add friction without adding safety, since the page lists every class and the consumed set must equal the approved set.

## Acceptance criteria

- No capture, a line of another action or a different class set adds nothing and leaves the record bytes unchanged.
- The appended classes are exactly the approved ones and everything else in the record is byte-identical.
- Unknown, held, completed, tampered, other-session and plan-edited cases are refused.
- Minor `add-class` still accepts only `archive-member`.

## Risks

- An owner approves the classes without reading the page. The page states what each class allows and what it does not.
- A run that later turns out not to be the last plan of its minor holds an `archive-minor` it cannot use; the archive step still refuses unless the plan is the last.

## Consequences

- A stranded one-plan run can finish without losing history.
- The contract section "Standalone closing classes" and the approval-page reference describe the round.
