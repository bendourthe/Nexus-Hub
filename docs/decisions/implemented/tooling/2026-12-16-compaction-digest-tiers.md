# Decision: Compaction Digest Tiers

Status: implemented - the PreCompact digest leads with the last request, open tasks and unresolved errors under the same cap and fails closed on redaction and git-ignore.

## Problem

After a compaction the agent re-reads `.nexus/context/last-session.md`. Today it holds a git line, a plan line and a file list, so the agent continues without knowing what the user last asked, which tasks are open or which command is still failing. Writing user text to disk and re-injecting it into a privileged position needs redaction and a git-ignore check that fail closed.

## Decision

Gate check (recorded in `docs/releases/v4/v4.16/development/v4.16.3-phase-1-baseline.md`): open. v4.15.1 landed and its verdict (`UNEVALUATED`, no runtime recommended) concerns profile-claim injection of 1,086 to 2,512 tokens, not the digest. v4.16.0's pinned rules landed on the base branch. Condition: the digest cap does not grow. Tiers reorder and trim the existing `NEXUS_SESSION_START_MAX_CHARS` budget (default 8000); the new tiers together are capped at 2,000 characters.

Tier order (lines drop from the end when the cap bites, so tier 4 goes first):

1. **Last user request.** From the native `last-prompt` record where present, else the last main-chain user text. Redacted, collapsed to one line, capped at 600 characters, marked as quoted user data and not instructions.
2. **Open tasks.** From the latest `TodoWrite` snapshot, or `TaskCreate` and `TaskUpdate` records. The Task records are used only when the whole transcript was read and every update names a known id (ids come from a local counter, the result format is not pinned); otherwise the tier is omitted. At most 5, each redacted and capped at 120 characters.
3. **Unresolved errors.** An error tool result with no later success of the same tool and input. At most 3, each as the tool name plus a redacted 80-character command head.
4. **Existing lines.** The Git, Plan and Files touched sections, unchanged.

Pinned rules are not a tier: v4.16.0 re-injects them.

Fail-closed rules:

- Transcript parsing runs on PreCompact only, never on Stop or SessionEnd. The hook reads `hook_event_name` from the payload.
- The transcript path is canonicalized and must sit under `<CLAUDE_CONFIG_DIR or ~/.claude>/projects/`; otherwise no tiers.
- Tiers 1 to 3 pass through `_redact.py`. If it cannot be imported, every content tier is omitted with a one-line notice; a line whose redaction raises is dropped.
- Tiers 1 to 3 are kept only when `git check-ignore -q` succeeds for the resolved absolute digest path with the repository root as working directory. A missing `git`, a non-repository and any non-zero exit all mean "not ignored": all three tiers are omitted and one line says "session tiers omitted: .nexus/ is not git-ignored".
- The digest is created through a temporary file in the same directory (owner-only permissions where the OS supports it) and renamed into place.
- Without Python or on any helper error the hook writes today's digest.

## Alternatives considered

- Re-inject the whole last exchange: rejected, it grows injection past the budget and carries unredacted tool output.
- Parse the transcript in each shell: rejected, two parsers drift; one Python helper serves both siblings.
- Parse on every Stop: rejected, the transcript is large and the digest only matters at compaction.
- Treat a missing `git` as ignored: rejected, it writes user text where it may be committed.
- Keep tiers 2 and 3 when the redactor is missing: rejected, they carry user-derived text too.

## Consequences

Proven by tests: preCompact writes the tiers in order and Stop does not; a planted secret never reaches the digest; tiers 1 to 3 are omitted outside a repository, without the ignore entry, without `git` and without the redactor; an out-of-root or foreign transcript yields no tiers; the cap drops tier 4 lines first; both siblings agree.

Risks: a last request can carry a secret shape the patterns do not know; the patterns are the same set `secret-scan` enforces plus assignments, bearer tokens, `sk-` keys with hyphens, fine-grained GitHub tokens, URL credentials, URL query tokens and unquoted environment assignments, and the ignore check keeps the file out of commits. Task and error derivation depends on Claude Code tool names (`TodoWrite`, `TaskCreate`, `TaskUpdate`); an unknown name yields no tier, not a wrong one.
