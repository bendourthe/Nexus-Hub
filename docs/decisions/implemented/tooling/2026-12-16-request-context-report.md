# Decision: Request Context Report

Status: implemented - the shared reader and the per-request report ship in the hook helpers, grouped by request id, with a content-free output contract.

## Problem

A developer whose Claude Code context filled up cannot tell which request or tool call consumed it. Claude Code writes one transcript record per content block and repeats the same `usage` on each, so a naive per-record sum multiplies totals. Transcripts also hold secrets, so any report over them is a leak risk. Three or four parsers of one format would drift.

## Decision

1. **Location.** A shared reader `catalog/hooks/_transcript_reader.py` and the report `catalog/hooks/_context_report.py`, beside `_usage_probe.py`. Reason: skills cannot import each other's scripts after flattened installs, `/usage` already reaches `_usage_probe.py` from the per-platform hooks directory, and the Phase 6 digest helper needs the same reader.
2. **Request grouping.** Key: `requestId` on assistant records, falling back to `message.id`. Verified on 2026-12-16 on one local transcript without copying content: 112 assistant records, 46 distinct `requestId` values (about 2.4 records per request), each group repeating one `usage`. `usage` is read once per key. Sidechain records (`isSidechain: true`) are excluded from rows and counted. Compaction: a `system` record with `subtype` `compact_boundary` is the primary signal; input shrinking by more than half between consecutive requests is the fallback.
3. **Growth.** Growth = this request's input (`input_tokens` + `cache_creation_input_tokens` + `cache_read_input_tokens`) minus the previous request's, clamped at zero. It is split across the user message and tool results added since the previous request, by character count at about 4 characters per token. The unexplained remainder prints as `~unattributed`: dropped thinking and hook-injected context both land there. The previous request's `output_tokens` is subtracted first (exact, because that output re-enters the next input as assistant content), clamped at zero, so assistant text is never blamed on a tool result.
4. **Output contract.** The report prints counts, tool names, block kinds, timestamps and per-tool ordinals only. Never prompt text, tool input, tool output, thinking, Bash descriptions or paths. MCP tool names print as `mcp:<hash8>:<tool>` with the server segment hashed. Control and ANSI characters are stripped from every printed string. Exact figures print bare, estimates carry `~`. The window size prints only with `--window N`. An uncaught exception prints only its class name. The reader returns sizes and names, never content strings, so no consumer can print content by mistake.
5. **Platforms.** Claude Code only. Any other transcript shape exits 2 with "unsupported transcript format: only Claude Code transcripts are supported". Codex and others are a known gap.
6. **Finding the current transcript.** The hooks documentation (fetched 2026-12-16 from `https://code.claude.com/docs/en/hooks`) documents `transcript_path` as a hook input field and `CLAUDE_PROJECT_DIR` as the session start directory, but does not document how the path is built. Local inspection shows `~/.claude/projects/<folder>/<session>.jsonl`, where the folder is the working directory with every non-alphanumeric character replaced by `-`. The resolver encodes `CLAUDE_PROJECT_DIR` (else the current directory), honors `CLAUDE_CONFIG_DIR`, and takes the newest `*.jsonl`. It prints the session id only, because another session in the same folder can be newer; the user can pass the path explicitly.

Unblocks: T006 to T010, T021.

## Alternatives considered

- Put the reader in the `context-compression` skill's `scripts/`, beside `prune_transcript.py`: rejected, because flattened installs break cross-skill imports and the report is a hook-side tool.
- Sum `usage` per record: rejected, it double counts (measured above).
- Blame the previous output on the new tool results: rejected, it is known exactly and is subtracted first.
- Force the unexplained remainder onto a tool result: rejected, it would blame the wrong call.
- Print redacted command previews in rows: deferred, a known gap that becomes feasible once `_redact.py` exists.

## Consequences

Proven by tests: a split-request fixture counts `usage` once; a fixture with one large tool result puts it first in the top-N; canary strings in a tool result, a user message and an MCP tool name never appear on stdout or stderr on any exit path; malformed, empty and foreign transcripts exit 2 with a named error.

Risks: claude Code can change the record shape; the foreign-shape exit and the reader contract test against `prune_transcript.py` limit silent drift. Character-based growth is an estimate and is labeled as one. The newest-file resolver can pick a sibling session.
