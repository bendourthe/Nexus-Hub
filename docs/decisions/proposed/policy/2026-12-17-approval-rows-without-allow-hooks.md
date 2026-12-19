# Decision: Approval rows stay on documented settings, with no hook that answers allow

Status: proposed - approvals stay on documented vendor settings; no hook answers a vendor permission request with allow, no patch sets a vendor picker, and a Claude Code tightening lever is not built until its own approval and security review exist

Superseded in part by [2026-12-18-live-relay-for-fast-and-approvals.md](2026-12-18-live-relay-for-fast-and-approvals.md): an open conversation no longer keeps its mode where the relay controls it, and the held tightening lever (option A, DF-205) is replaced by the relay route. The rejection of hooks that answer allow and of a patch of the vendor picker stands. The history below is unchanged.

Summary: why Nexus Hub will not answer a host's permission request with "allow", what each host follows instead, and why the optional "ask in open sessions too" lever for Claude Code is held back. Read it before proposing a hook that decides a permission request, a patch of a vendor permission picker, or a settings write that touches Claude Code permission rules.

## Problem

Each host takes its approval mode from a different place. Claude Code reads `claudeCode.initialPermissionMode` and `permissions.defaultMode` when a conversation starts. Codex reads `approval_policy` and `sandbox_mode` from `config.toml` only while its permissions control is set to Custom (config.toml). Cursor and the Antigravity IDE take the mode from their own interface. A person who sets the Nexus mode expects every host to follow it at once, so two ways to close the gap were considered: a hook that answers a vendor permission request on the user's behalf, and a patch of the vendor's permission picker. A third question remained for Claude Code: rules reload in a running session, so a rule that only adds prompts could reach open conversations.

## Proposal

1. Reject a hook that answers a vendor permission request with allow.
2. Reject a patch that sets the vendor's permission picker.
3. Show one approval row per installed host that says what Nexus Hub wrote, when it applies and the exact step left to the user (`extensions/nexus-hub-settings`, `approvalRows`).
4. On the tightening question, choose option B for now: offer nothing, and state in the Claude Code row that an open conversation keeps its mode. Option A (an explicit "ask in open sessions too" action that writes Nexus-owned `ask` rules through the engine) stays unbuilt until a recorded approval and an independent security review name it. Sub-task 3.3 of the v4.16.7 plan records the same hold.

## Alternatives considered

- **Hook that answers a vendor permission request with allow.** Rejected, for these reasons:
  - The mode file's seal does not prove who wrote the file (`docs/policy/approval-modes.md`: an agent runs as the user and can read the run secret, and the readable-seal gap is recorded as DF-19). A forged mode would become live permissions.
  - The approval guard is registered for Claude Code only (`guarded_hosts` in `docs/policy/approval-modes.json`), so on every other host nothing protects the mode file the hook would trust.
  - No mode may raise a fixed limit, and the stored confirmation for a mode never covered hook authority; the person confirmed a setting, not a standing decision-maker.
  - On a host that is already permissive the hook does nothing, and on a stricter host it would weaken the host's own setting, which is the one outcome the approval modes forbid.
- **Patch that sets the vendor's permission picker.** Rejected: it edits vendor code for a value the vendor already stores, it breaks on the next vendor build, and the vendor documents Custom (config.toml) as the supported route to a file-driven mode (https://learn.chatgpt.com/docs/permission-modes, fetched 2026-12-18). The qualified-build adapters stay limited to effort and Fast.
- **Option A for Claude Code: an explicit action that writes Nexus-owned `ask` rules.** Not built now. The vendor documents that permission rules reload in a running session and that an `ask` rule prompts (https://code.claude.com/docs/en/settings, fetched 2026-12-18), so the lever would only add prompts and a reset could remove exactly the rules Nexus wrote. Two things are unproven: the effect in a session already in bypass mode, and the ownership of rules inside a file the user also edits. It also writes the Claude Code permission rules key, which the plan names as a consequential action that needs its own recorded approval and a security review before any code.
- **Reasons found by the security review for holding option A.** The approval guard does not protect `~/.claude/settings.json`, so an agent can delete the `ask` rules and the lever is a convenience, not a security control. An `ask` rule also beats the user's own `allow` rules in Claude Code, so it can add prompts the person never asked for.
- **Option B: offer nothing.** Chosen for now. The row states that an open conversation keeps its mode, so the gap is visible and not silent.

## Acceptance criteria

- No hook added by this plan, and no hook that derives its answer from the Nexus mode file or the approval mode, answers allow for a vendor permission request. Existing hooks that answer allow for their own reasons are listed under Risks and are not changed here.
- Each installed host has one approval row; the Codex row names "Custom (config.toml)" and says Nexus Hub cannot select it; a host whose manual step is unknown reads "set it in the host".
- "Observed" appears only for a host with a dated observation recorded by a person in the proof matrix.
- The Claude Code row says an open conversation keeps its mode.

## Risks

- A person who does not read the Codex row keeps a preset in the Codex permissions control and believes the Nexus mode applies. The row states the step, and the Phase 4 human check settles when Codex reads the file.
- Holding option B leaves open Claude Code conversations at their old mode until they restart. New conversations follow the file. When the person chooses a stricter mode, an open conversation keeps the looser one, so the Claude Code row tells the person to restart open conversations after tightening.
- A hook that answers allow adds a second risk: it runs on every tool call, so a defect in it lets calls through instead of stopping them.
- Existing hooks that answer allow, found by the security review on 2026-12-18: `catalog/hooks/compress-output.sh` returns `permissionDecision: "allow"` for every Bash command once `NEXUS_CONTEXT_COMPRESS=1` is set, whatever the approval mode, and `format-bash-description.py` and `format-powershell-description.py` return allow when every segment matches the user's own allow patterns. They are opt-in or follow the user's own rules, they do not read the Nexus mode file, and they are not changed by this plan. The compress-output answer is proposed to the coordinator as a known gap.
- Security review: an independent read-only review of this record and of the Fast rules in the guard ran on 2026-12-18; its findings and their disposition are in `docs/releases/v4/v4.16/development/v4.16.7/phase-3-evidence.md`. A second review that names option A is still owed before option A is built.
