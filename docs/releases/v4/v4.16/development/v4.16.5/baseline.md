# v4.16.5 Baseline Renders

Frozen before any change to `scripts/lib/integrations/base.py`. Base commit `782aa3e8a245e27c6d3dc5906d8d8a4843e5ac7a` (`origin/develop`, 2026-12-17). Every render uses `print-config`, a dry-run readout that writes nothing, and the byte count is the rendered instruction body that `print-config` prints under `## Rendered instruction body` (the Nexus-Hub block that goes between the markers). Tokens use the repository estimator (`estimate_tokens`, stdlib regex), so they are estimates.

## Renders

| Case | Command | Bytes | Est. tokens | SHA-256 |
|---|---|---:|---:|---|
| a. Claude global | `python scripts/lib/integrations/runner.py print-config claude --scope global --project-name Global` | 84307 | 18990 | `e82f28e9665b15184ce569a843f9acf561d9121eb3150de18ed2626eb23f2f8d` |
| b. Claude project, supplied values | `python scripts/lib/integrations/runner.py print-config claude --scope workspace --target <empty dir> --project-name Demo --var PRIMARY_LANGUAGE=Python --var BUILD_CMD="make build" --var TEST_CMD=pytest --var LINT_CMD="ruff check ."` | 84278 | 18986 | `6d6548a23f00b99753257151baf8a0887f4e1f42e1744306f2b4b252cdeecf5d` |
| c. Claude project, defaults | `python scripts/lib/integrations/runner.py print-config claude --scope workspace --target <empty dir> --project-name Demo` | 84305 | 18990 | `01188233ed5292b5208b963e6144be008a42886ea24e5c12d0561eb770f551f3` |
| d. Gemini global (no native listing) | `python scripts/lib/integrations/runner.py print-config gemini --scope global --project-name Global` | 82240 | 18435 | `6e02e5d390aa999976410ecee04adc90c285a87e550ed95b8456763708caf288` |

Choosing case d: `docs/policy/platform-read-contracts.json` lists `gemini` with a single global skill path whose status is `UNVERIFIED`, so `native_skill_enumeration()` is false for it at global scope on every machine, whatever is installed. It also renders the `{{SKILL_INDEX}}` table, so it exercises the four-column path.

Cases a, b, and c: the target is a throwaway empty directory for b and c, so no skills tree exists there and `native_skill_enumeration()` is false for them. Case a depends on this machine having `~/.claude/skills` with catalog skills installed (true here), so it takes the native-listing path.

## Skill index row bytes (case a)

340 rows, 65259 B of row text including newlines, split by column (UTF-8 bytes of cell text, without the ` | ` separators):

| Column | Bytes |
|---|---:|
| Skill (name) | 6924 |
| Category | 4665 |
| Summary | 28821 |
| File (path) | 20089 |

Category plus path is 24754 B of cell text. With their ` | ` separators the two columns account for the 26,794 B of row bytes named in the comparison.

## Literal tokens and default-only sections (case a)

Four literal tokens stay unfilled: `{{AGENT_REGISTRY}}`, `{{SPENDING_CONTROLS}}`, `{{ENV_VARS_REFERENCE}}`, `{{MCP_STATUS}}`.

Sections that hold only default or empty placeholder text:

- `## Tech Stack` (labels only)
- `## Project Layout`
- `## Key Commands` (three placeholder commands)
- `## Non-Obvious Tooling`
- `##  Conventions` (heading with an empty language name)
- `## Agent Registry`
- `## Spending Controls`
- `## Environment Variables`
- `## MCP Integration`

The template also opens with a second `# Global` top heading under the user's own, followed by the default project description line.

## AGENTS.md size

`AGENTS.md`: 68960 B, 16301 estimated tokens (the figure the Phase 3 trim target is measured against).
