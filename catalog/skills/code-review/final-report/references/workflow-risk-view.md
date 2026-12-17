# Workflow Risk View

Summary: an optional text view that links an already admitted finding to its workflow and path, trigger, code evidence, business consequence and acceptance check. Read this when the context analysis supplied workflow and path IDs and the report has admitted findings on that workflow.

## When to use

- The review carries workflow IDs and path IDs from the context analysis, and at least one admitted finding sits on that workflow.
- Skip it, with one line saying why, when no workflow evidence exists. A missing view is not a finding.

## What the view is

A navigation aid over findings the existing reviewers already admitted. It does not admit, upgrade or invent findings, and it does not change severity or confidence. Severity, confidence, proof strength, source coverage and dispositions stay where the security evidence section and the finding schema put them; if those fields are present, keep them and do not repeat them in the view.

## Row format

| Workflow and path | Trigger | Implementation evidence | Business consequence | Acceptance check |
|---|---|---|---|---|

- Workflow and path: the IDs from the context analysis (for example `WF-1/P3`) and the finding number.
- Trigger: the runtime entry that reaches the code, or `unknown`.
- Implementation evidence: revision-bound file and symbol or line, copied from the finding. Never add a symbol the finding did not cite.
- Business consequence: the effect on a customer, money, data or a requirement ID, stated from evidence. If the consequence is not established, write `not established`.
- Acceptance check: one observable check that would confirm the fix, such as "submit the same request twice; exactly one ledger entry exists". It is a check to run, not a claim that it passed.

## Rules

- A healthy workflow may have no findings. Do not force one, and do not promote a suspicion or an unverified path row to a finding.
- A path row marked `not examined` stays a coverage note, not a risk.
- Optional expertise lines (for example "owner to confirm the retry policy") are concise and come only from evidence in the report.
- Do not add or rename export keys, a serializer, a graph or a UI. The JSON export schema is unchanged; the view is ordinary Markdown.
- When the same finding appears in the feature and priority views, the risk view lists it once.
