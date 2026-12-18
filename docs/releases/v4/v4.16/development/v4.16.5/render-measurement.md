# v4.16.5 Render Measurement

Before and after figures for the four baseline renders in [baseline.md](baseline.md), taken with the same `print-config` commands and the same body extraction (the rendered instruction body that `print-config` prints), on the same machine. Tokens are estimates from `estimate_tokens`.

## Results

| Case | Before bytes | After bytes | Change | Before SHA-256 | After SHA-256 |
|---|---:|---:|---:|---|---|
| a. Claude global (native listing) | 84307 | 55298 | -29009 | `e82f28e9...2f8d` | `edbd57e1...3e1f` |
| b. Claude project, supplied values | 84278 | 84278 | 0 | `6d6548a2...ecdeecf5` | identical |
| c. Claude project, defaults | 84305 | 84305 | 0 | `01188233...770f551f3` | identical |
| d. Gemini global (no native listing) | 82240 | 82240 | 0 | `6e02e5d3...f288` | identical |

Case a is 29009 B smaller, against the Goal threshold of 25000 B. Estimated tokens for case a fall from 18990 to 11709. Cases b, c, and d hash identically to their baselines, so project-scope renders and platforms without native listing keep their current content.

After case a, observed in the rendered body:

- no `{{` token
- none of `## Tech Stack`, `## Project Layout`, `## Key Commands`, `## Non-Obvious Tooling`, `## Agent Registry`, `## Spending Controls`, `## Environment Variables`, `## MCP Integration`
- no `# Global` template heading; the block opens with the `Hide Windows console children` line
- `# Nexus-Hub Skill Index` still present, with `| Skill | Summary |` rows (340 rows, one `**Total:` line) and the pointer line `The full index, with each skill's file path, is at ~/.nexus-hub/data/SKILL_INDEX.md.`

`scripts/measure_rendered_context.py` reports 340 skill-index rows and 1 Total line for the after body (it now recognizes two-column rows).

## Real-install measurement after the independent review

The table above used bare `print-config`, which the installers never call: both installers pass the global placeholder defaults as `--var`, so in a real install the default-only sections survived and the measured saving came almost entirely from the slim index. After the review fixes, `print-config claude --scope global` with the installers' exact global `--var` set measures:

| State | Bytes |
|---|---:|
| Plan base (`782aa3e8a`) | 84325 |
| Before the review fixes | 55759 |
| After the review fixes | 55512 |

The real-install saving is 28813 B against the plan base. The fixes themselves save 247 B: the default-only sections are small, and the new install-path line for the slim index adds bytes back. The after-render has no `{{` token and no default-only heading.

## Scope of the lean render

The plan's task text says to elide at "global scope only" and to slim the index "when `native_skill_enumeration()` is true". Its Goal and Stability Gate say the global render on a platform without native listing (case d) and every project-scope render stay byte-identical. Both hold only when the lean render requires global scope AND native listing, so `_lean_render` in `scripts/lib/integrations/base.py` uses both conditions. A global install before a skills tree exists (an instruction-only install with no skills) is therefore also unchanged, which fails closed to the full block.

## Harness pairing figures

`scripts/evaluate_harness_pairings.py` computes the instruction figures a pairing manifest records (`instruction_figures`). Run on the extracted bodies:

| Variant | bytes | hash | tokens_estimated |
|---|---:|---|---:|
| `full`, before (four-column index) | 84307 | `sha256:e82f28e9665b15184ce569a843f9acf561d9121eb3150de18ed2626eb23f2f8d` | 18990 |
| `full`, after (slim rows) | 55298 | `sha256:edbd57e1f4916d2a0e2c27d74e2a1b91ac1d6cebde6b34c23c0c14872c573e1f` | 11709 |

No live pairing was run (live execution needs an isolation backend and a spend limit that do not ship in this plan).

## Proposed DF-1-v4133 evidence append (coordinator-owned)

Proposed text to append under `DF-1-v4133` in the v4.16 known-gaps ledger. This plan does not close the gap and does not flip the pointer default.

> Evidence, 2026-12-17 (v4.16.5): the default `full` skill-index mode on a native-listing global render is now name and summary rows. Claude global instruction body: 84307 B (18990 estimated tokens) before, 55298 B (11709 estimated tokens) after, a saving of 29009 B. The `pointer` variant remains smaller still; the default flip stays gated on live organic-selection evidence and a hard spend limit.
