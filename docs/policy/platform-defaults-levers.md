# Platform Defaults Levers (living)

This is the durable, sourced record of whether each supported platform documents a settable install-time **behavioral default** that Nexus-Hub could legitimately seed, and the evidence for that answer. It is the companion to `configs/platform-defaults.json`: a platform may appear in that file ONLY if it carries a VERIFIED row here.

**Last verified**: 2026-08-30 for v4.1.2. All sixteen registered integrations were checked in this full correction pass.

## Scope boundary

This document covers **behavioral defaults only**: a reasoning-effort or thinking-budget setting, a default-model pin, an approval or autonomy policy, or an equivalent runtime behavior lever.

File-discovery paths and platform capabilities (where a platform reads skills, commands, rules, and hooks) belong to `docs/policy/platform-read-contracts.md` and its sibling `.json`. Neither document should grow into the other. A platform can have a fully-mapped read contract and still be UNVERIFIED here, and that is a normal, expected state rather than an inconsistency.

## The do-not-invent rule

A lever is recorded as VERIFIED only when a **specific official vendor document**, fetched and read, names the setting. Never a blog post, a forum thread, an aggregator, an issue tracker, or an analogy to another platform that happens to look similar.

This rule exists because Nexus-Hub has already made the mistake it prevents. The `.kimi/agent.yaml` companion file was **fabricated** rather than found in Kimi's documentation, shipped, and had to be dropped in v3.15.0 along with the whole legacy `~/.kimi/` layout. A plausible-sounding lever that a platform does not support is worse than no lever: it ships a broken default to every user of that platform, and it looks authoritative while doing so.

Two corollaries applied throughout this pass:

- **"No lever documented" is a valid and expected result.** UNVERIFIED is a finding, not a failure to search hard enough. Three of the sixteen platforms landed there and belong there.
- **A secondary source is a reason to go read the first-party page, not a finding.** The `platform-read-contracts.md` correction of 2026-08-04 records the same lesson from the Cursor global-skills claim. During this pass, every search for OpenAI Codex returned only blogs, an issue tracker, and aggregators; the recorded row comes instead from OpenAI's own configuration reference, reached by following the documented redirect chain.

## Summary table

Classification is about whether a documented lever EXISTS. Whether Nexus-Hub can actually write it is a separate question, captured in the Surface alignment column and decided in Phase 3.

| Platform (registry id) | Class | Lever keys | Config file | Surface alignment | Source | Verified |
|---|---|---|---|---|---|---|
| `aider` | VERIFIED | `model`, `reasoning-effort`, `thinking-tokens`, `yes-always`, `auto-commits`, `attribute-author`, `attribute-committer`, `attribute-co-authored-by`, `attribute-commit-message-author`, `attribute-commit-message-committer`, `git-commit-verify`, `read` | `.aider.conf.yml` | Exact | [aider.chat](https://aider.chat/docs/config/aider_conf.html) | 2026-09-14 |
| `antigravity` | UNVERIFIED | - | - | - | [antigravity.google](https://antigravity.google/docs/settings?tab=ide) | 2026-10-20 |
| `antigravity2` | VERIFIED | `agentMode` | `~/.gemini/antigravity-cli/settings.json` | Near | [antigravity.google](https://www.antigravity.google/docs/cli/modes/) | 2026-11-04 |
| `claude` | VERIFIED | `effortLevel`, `model`, `env.CLAUDE_CODE_EFFORT_LEVEL`, `env.CLAUDE_CODE_SUBAGENT_MODEL` (plus per-model `modelSettings`, now seeded), `attribution.commit`, `attribution.pr` | `~/.claude/settings.json`, `.claude/settings.json` | Exact | [configuration](https://code.claude.com/docs/en/configuration), [model-config](https://code.claude.com/docs/en/model-config), [settings-reference](https://code.claude.com/docs/en/settings-reference), [subagents](https://code.claude.com/docs/en/sub-agents) | 2026-12-22 |
| `codex` | VERIFIED | `model`, `model_reasoning_effort`, `approval_policy`, `sandbox_mode` | `~/.codex/config.toml` | Exact | [learn.chatgpt.com](https://learn.chatgpt.com/docs/config-file/config-reference) | 2026-10-01 |
| `copilot` | VERIFIED | `model`, `permissions.disableBypassPermissionsMode`, `sandbox.enabled`, `sandbox.allowBypass` | `~/.copilot/settings.json` | Exact | [docs.github.com](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference) | 2026-08-30 |
| `cursor` | VERIFIED | `approvalMode`, `sandbox.mode`, `sandbox.networkAccess` | `~/.cursor/cli-config.json` | Near | [cursor.com](https://cursor.com/docs/cli/reference/configuration) | 2026-08-30 |
| `gemini` | VERIFIED | `geminicodeassist.agentYoloMode` | VS Code user settings JSON | **Mismatch** | [docs.cloud.google.com](https://docs.cloud.google.com/gemini/docs/codeassist/use-agentic-chat-pair-programmer) | 2026-08-30 |
| `gemini-cli` | VERIFIED | `model.name`, `general.defaultApprovalMode` | `~/.gemini/settings.json`, `.gemini/settings.json` | Exact | [geminicli.com](https://geminicli.com/docs/cli/settings/) | 2026-08-30 |
| `hermes` | VERIFIED | `model.default`, `model.provider`, `agent.reasoning_effort`, `skills.write_approval`, `memory.write_approval` | `~/.hermes/config.yaml` | Exact | [hermes-agent.nousresearch.com](https://hermes-agent.nousresearch.com/docs/user-guide/configuration/) | 2026-08-30 |
| `kimi` | VERIFIED | `default_model`, `thinking.effort`, `default_permission_mode`, `permission.rules` | `~/.kimi-code/config.toml` | Exact | [kimi.com](https://www.kimi.com/code/docs/en/kimi-code-cli/configuration/config-files.html) | 2026-08-30 |
| `nexus-ai` | UNVERIFIED | - | - | - | see detail | 2026-08-30 |
| `openclaw` | VERIFIED | `agents.defaults.model.primary`, `agents.defaults.model.fallbacks` | `~/.openclaw/openclaw.json` | Exact | [docs.openclaw.ai](https://docs.openclaw.ai/gateway/configuration/common-tasks) | 2026-10-15 |
| `opencode` | VERIFIED | `model`, `permissions`, `default_agent` | `~/.config/opencode/opencode.json`, `opencode.json` | Exact | [opencode.ai](https://opencode.ai/docs/config/) | 2026-11-14 |
| `qwen` | VERIFIED | `model.name`, `model.reasoningEffort`, `tools.approvalMode` | `~/.qwen/settings.json`, `.qwen/settings.json` | Exact | [qwenlm.github.io](https://qwenlm.github.io/qwen-code-docs/en/users/configuration/settings/) | 2026-08-30 |
| `windsurf` | UNVERIFIED | - | - | - | [docs.devin.ai](https://docs.devin.ai/desktop/cascade/modes) | 2026-08-30 |
| `pi` | VERIFIED | `defaultProvider`, `defaultModel`, `defaultThinkingLevel` | `~/.pi/agent/settings.json`, `.pi/settings.json` | Exact | [github.com/earendil-works/pi](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/settings.md) | 2026-08-25 |

**Counts**: 14 VERIFIED, 3 UNVERIFIED, 17 total (matching the registry exactly).

**Surface alignment** answers "does the documented config file sit where Nexus-Hub already installs for this platform?"

- **Exact** - the lever's file lives in the same home directory the integration already targets.
- **Near** - same vendor home, different subdirectory or a sibling CLI config within the platform's known surface.
- **Mismatch** - the lever belongs to a different product surface than the one Nexus-Hub integrates. Phase 3 must not write it without a deliberate decision.

## Per-platform detail

### aider - VERIFIED

`.aider.conf.yml` documents `model` ("Specify the model to use for the main chat"), `reasoning-effort` ("Set the reasoning_effort API parameter"), `thinking-tokens` ("Set the thinking token budget for models that support it"), plus automation gates `yes-always`, `auto-commits`, `auto-accept-architect`, `auto-lint`, and `auto-test`. The file is searched in the home directory, then the git repo root, then the current directory, with later files taking priority.

The attribution keys and `read` were re-verified on 2026-09-14; model and automation findings retain their 2026-08-30 evidence. v4.12 seeds both home and workspace `.aider.conf.yml` through the Aider adapter: all five `attribute-*` flags are false, `git-commit-verify` is true, and `read` includes the installed shared policy (plus project `CONVENTIONS.md` for workspace scope). Existing keys and read lists are preserved; conflicting attribution settings or a missing policy path produce a NEEDS SETUP note. Later configuration files and CLI arguments can override these defaults. Shared user YAML is retained on uninstall.

### antigravity (Antigravity 1.0) - UNVERIFIED

Antigravity's IDE settings documentation describes only in-app configuration: it covers how the agent "interacts with your environment, executes commands, and secures your workspace" through toggles such as "Enable Terminal Sandboxing", and names **no configuration file path**, no default-model setting, and no reasoning-effort setting.

**Reason UNVERIFIED**: the vendor documents these as in-app settings-panel controls, not as a disk file a third party could seed. This is a genuine "no lever documented" result, not an incomplete search. Note that the separately-registered `antigravity2` DOES have a documented CLI settings file; the two must not be conflated.

### antigravity2 (Antigravity 2.0 + CLI) - VERIFIED

`~/.gemini/antigravity-cli/settings.json` is documented as a plain JSON settings file. The current modes reference documents `agentMode` with `"auto"` as the default where available, and `"accept-edits"`, `"plan"`, or `""` to select a mode, where `""` selects default mode. Default mode pauses for interactive diff review before modifying or creating files, `accept-edits` automatically approves file edits and creations, and `plan` prepends the `/plan` instruction prefix to analyze and outline steps before writing code (re-fetched 2026-11-04; the literal `default` value is no longer listed, v4.15 DF-39). Nexus-Hub seeds `{"agentMode": ""}` only when the key is absent, which keeps the diff review instead of the `auto` mode an absent key would start in. An existing value, including the `"default"` that earlier releases seeded, is never rewritten, because a seeded value cannot be told apart from one the user chose.

**Important limitation, recorded explicitly**: the page documents **no default-model key and no reasoning-effort key**. The verified lever here is an autonomy policy only. The separate settings reference names `toolPermission`, `artifactReviewPolicy`, `enableTerminalSandbox`, and `allowNonWorkspaceAccess`, but does not provide a stable, safe value domain for automatic seeding, so those keys are deliberately omitted.

**Editor defaults (verified 2026-11-30, seeded outside `configs/platform-defaults.json`)**: when an Antigravity IDE profile already exists, a global install merges two keys into its `User/settings.json` so agent-edited files do not pile up in the tab bar. Evidence: the vendor extension manifest `resources/app/extensions/agy/package.json` of the installed IDE (extension `google-antigravity` 1.12.0) declares `antigravity.autoOpenFiles` as a boolean with default `false` and the description "Automatically open files in the editor when the agent proposes edits."; `workbench.editor.enablePreview` is a standard VS Code setting, documented in the [preview mode section](https://code.visualstudio.com/docs/getstarted/userinterface#_preview-mode) (fetched 2026-11-30). Both seeded values equal the vendor defaults, so on a clean profile the seed pins them; it matters for a user who set `enablePreview` to `false` or `autoOpenFiles` to `true`.

- **Targets**: `%APPDATA%\Antigravity IDE\User\settings.json` and the legacy `%APPDATA%\Antigravity\User\settings.json` on Windows; `~/Library/Application Support/<same names>/User/settings.json` on macOS; `~/.config/<same names>/User/settings.json` on Linux. Only an existing `User` directory is used. The editor's own directory is never created, and `settings.json` is created only when `User` exists without it.
- **Merge**: seed-if-absent. The file is edited as JSONC text, so comments, other keys, indentation and line endings survive; it is written as UTF-8 without a BOM through an atomic replace. A file that cannot be scanned safely is left untouched and the install report says so. The file is not recorded in the install manifest, so uninstall never removes it.
- **Opt out**: set either key to the opposite value yourself. A normal install keeps your value and prints one hint line naming the key and the command that applies the default (`nexus-hub install --scope global --integrations antigravity2 --overwrite`). Only that overwrite run, which `repair` also uses, replaces an explicit value.
- **Code**: `scripts/lib/integrations/_antigravity_editor.py`, called from `Antigravity20Integration.install_global`. Neither installer script changed, because the Python adapter runs under both.

Surface alignment is **Near**: the integration's `global_dir` is `~/.gemini/config`, while the lever file is `~/.gemini/antigravity-cli/settings.json`. Both sit inside the `~/.gemini` home the read contract already records for this platform.

### claude - VERIFIED

Targeted effort verification on 2026-10-16 supersedes the earlier env-seeding policy. Claude Code saves effort under `modelSettings.<canonical-model>.effortLevel`; that entry wins over the top-level fallback within one file, and normal settings-scope precedence still applies. A user-file `effortLevel` does not establish the default for Opus 5.5 and later models. The effort environment variable overrides saved choices, so Nexus-Hub stops seeding it and declares High per canonical model ID instead. Only a matching installer ownership record allows a prior seed to change; an unrecorded or user-changed value stays untouched. A read-only doctor note explains an unowned override. The fetched [settings reference](https://code.claude.com/docs/en/settings-reference#modelsettings), [model configuration](https://code.claude.com/docs/en/model-config#adjust-effort-level), [environment reference](https://code.claude.com/docs/en/env-vars), and [models overview](https://platform.claude.com/docs/en/models/overview) support this pass. Settings accept low, medium, high, and xhigh; max is not a seeded default. Earlier attribution and non-Claude verification dates are unchanged.

**Current-model effort evidence (2026-12-22)**: the [model configuration](https://code.claude.com/docs/en/model-config#adjust-effort-level) page states that from Claude Code v2.1.354 `opus` resolves to Opus 5.6 and `sonnet` to Sonnet 5.6, and that "In your user settings file, Claude Code ignores a top-level `effortLevel` key for Opus 5.5, Sonnet 5.5, Haiku 5.5, Fable 5.2, and newer models." Their documented default is `medium`. An alias can therefore move to a model with no declared effort while every local file stays unchanged. Nexus-Hub now declares High for `claude-opus-5-6`, `claude-sonnet-5-6`, `claude-haiku-5-5`, and `claude-fable-5-2`, and keeps the earlier `claude-opus-5-5`, `claude-sonnet-5-5`, and `claude-fable-5-1` entries. Both installers add none of these entries when the user saved a different effort level, either generally or for a single model. A user whose different level is general, such as `xhigh`, gets the vendor default on these models until they run `/effort`, because Claude Code ignores the general key there.

**Subagent-model evidence (2026-10-16)**: `CLAUDE_CODE_SUBAGENT_MODEL` accepts aliases or model IDs. [Resolution](https://code.claude.com/docs/en/sub-agents#choose-a-model) is invocation, definition `model` (including `inherit`), environment default, then session model. Environment `inherit` means unset. Explore/Plan require `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1`, which overrides definition pins and is deliberately not seeded. [Configured fallback chains](https://code.claude.com/docs/en/model-config#fallback-model-chains) cover some unavailable-model failures; silent session-model inheritance is not promised.

**Subagent-effort evidence (2026-11-21)**: the [sub-agents frontmatter table](https://code.claude.com/docs/en/sub-agents#choose-an-effort-level) lists `effort` with options `low`, `medium`, `high`, `xhigh`, `max` ("available levels depend on the model"). A subagent on the main conversation's model with no level set runs at the session level; on another model that level does not apply. Precedence: `CLAUDE_CODE_EFFORT_LEVEL`, then a per-invocation `effort` parameter (Claude Code v2.1.292 or later), then the frontmatter field. Effort is model-gated per the [model configuration](https://code.claude.com/docs/en/model-config#adjust-effort-level) table; Haiku 5.5 is listed. Nexus-Hub declares `effort: high` in every opus-pinned catalog agent (decision D1 of the v4.15.9 plan; membership in `docs/reference/agent-classification.md`) and still does not seed `CLAUDE_CODE_EFFORT_LEVEL`.

**`instructionFiles` evidence (2026-11-15)**: VERIFIED as a documented lever and deliberately NOT seeded. The ["Project instructions" setting](https://code.claude.com/docs/en/memory#choose-which-instruction-files-load) is stored as `instructionFiles` under `pluginConfigs` in the built-in plugin entry `cc-plugin-agents-md@builtin` (the entry was `agents-md@builtin` before Claude Code v2.1.285, which reads either), with the values `claude-md-or-agents-md` (the default), `claude-md-and-agents-md`, `claude-md`, and `managed-only`. Claude Code reads the entry from `~/.claude/settings.json`, a `--settings` file, or managed settings, and ignores it in project and local settings files, which is why `nexus-hub init` writes it nowhere. The vendor default already matches the behavior Nexus-Hub wants (read `AGENTS.md` when no `CLAUDE.md` exists), so seeding would add a user-owned value for no gain. The capability decision that consumes this lever is recorded in `docs/policy/platform-read-contracts.md` under the 2026-11-15 entry.

**Provenance note worth keeping**: the obvious URL (`docs.claude.com/en/docs/claude-code/settings`) returns a 301 to a different host. The canonical location is `code.claude.com/docs/en/settings`. Recording the redirecting URL would have baked provenance rot into the file on its first day, which is the concrete argument for fetching every URL rather than citing one from memory.

### codex - VERIFIED

`~/.codex/config.toml` (user-level) or `.codex/config.toml` (project-scoped) documents `model`, `model_reasoning_effort` (a string: the effort the selected model advertises, "such as low, medium, high, xhigh, max, or ultra", with levels depending on the model and client), `approval_policy` (`on-request | never`, or a granular object; `untrusted` is unsupported and `on-failure` deprecated), and `sandbox_mode` (`read-only | workspace-write | danger-full-access`). Re-verified 2026-10-01; the recorded enum of 2026-08-30 had drifted.

**Project scope (corrected 2026-10-01)**: the 2026-08-30 reading recorded that `approval_policy` and `sandbox_mode` cannot be overridden from a project-scoped config. The current reference no longer says so: project-scoped `.codex/config.toml` loads only for trusted projects and cannot override provider, auth, notification, profile-selection, or telemetry keys. Nexus-Hub still seeds these keys at user level, which is unaffected.

This row is the pass's clearest illustration of the do-not-invent rule in action. Every search result for these keys was a blog, a cheat sheet, an aggregator, or a GitHub issue. The values above come from OpenAI's own configuration reference, reached by following two documented 308 redirects from `developers.openai.com/codex/config-reference`.

**Memories levers (checked 2026-10-29, none seeded)**: the [configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference) and the [Memories page](https://learn.chatgpt.com/docs/customization/memories) document five keys that tune Codex Memories, and Nexus-Hub declares none of them under `settings`. Each sits in the Codex `omitted` map of `configs/platform-defaults.json`, and `tests/validators/test_sync_platform_defaults.py` fails if one is ever declared there. The Memories page says "Local Codex memories are off by default" and "Treat these files as generated state"; secrets are redacted best-effort ("Don't store secrets in memories").

- `features.memories` (documented default: off). Not seeded: turning it on makes Codex summarize and persist the user's threads, a privacy choice the user owns, and the vendor redaction of secrets is not a guarantee.
- `memories.extract_model` and `memories.consolidation_model` (optional overrides, no documented default). Not seeded: neither page documents which plans or sign-in modes can reach which model ids, so a pinned id can name a model the account cannot use, the failure the do-not-invent rule exists to prevent.
- `memories.disable_on_external_context` (documented default: `false`; legacy alias `memories.no_memories_if_mcp_or_web_search`, which is omitted with it because declaring the alias would seed the same setting; desktop control "Allow memories from tool-assisted chats"). It keeps threads that used external context "such as MCP tool calls, web search, or tool search" out of memory generation. Not seeded, per [the decision record](../decisions/implemented/policy/2026-10-15-codex-memory-external-context-not-seeded.md); `prompt-injection-defense` recommends it and states its limit.
- `memories.min_rate_limit_remaining_percent` (documented default: `25`, clamped to 0-100). Not seeded: the vendor default already holds memory generation back when the rate-limit window is low.

The reference also documents `memories.use_memories`, `memories.generate_memories`, and five numeric limits; they are neither recorded as levers nor declared. The reference text read documents no profile-scoped `memories` override, but its tail was returned truncated, so that is an observation and not a proof of absence.

### copilot - VERIFIED

The GitHub Copilot **CLI** configuration directory reference documents `~/.copilot/settings.json` (or `$COPILOT_HOME/settings.json`) with a `model` key ("AI model to use. Set to 'auto' to let Copilot pick the best available model automatically"), plus `permissions.disableBypassPermissionsMode`, `sandbox.enabled`, and `sandbox.allowBypass`.

Surface alignment is **Exact** after the 2026-08-30 contract correction. The Copilot integration now owns native personal instructions, agents, and hooks under `~/.copilot`, while the defaults writer seed-merges `~/.copilot/settings.json`. Existing user keys remain authoritative.

### cursor - VERIFIED

The Cursor CLI configuration reference documents a JSON schema whose keys include `approvalMode` (`"allowlist" | "auto-review" | "unrestricted"`), `sandbox.mode`, `sandbox.networkAccess`, `editor.vimMode`, `permissions.allow`, and `permissions.deny`. Paths: `~/.cursor/cli-config.json` globally (`$env:USERPROFILE\.cursor\cli-config.json` on Windows) and `<project>/.cursor/cli.json` for **permissions only**.

**Two limitations recorded deliberately.** First, the documentation states there is **no default-model mechanism in the config file**; a `model` field exists as "Selected model configuration" but model selection happens through the `/model` slash command at runtime. Do not seed a Cursor default model on the strength of that field name alone. Second, only permissions are configurable at project level, so any behavioral default Nexus-Hub seeds for Cursor must go to the global file.

### gemini - VERIFIED (with a surface mismatch)

Gemini Code Assist now documents `geminicodeassist.agentYoloMode` in the VS Code user settings JSON. Setting it to `true` enables automatic approval for agent actions in trusted workspaces. This is a real persistent lever for the legacy IDE surface and replaces the prior UNVERIFIED finding.

**Surface alignment is Mismatch.** The key belongs to VS Code's OS-specific user-settings file, not `~/.gemini/settings.json` and not a documented project `.vscode/settings.json` contract. Nexus-Hub's `gemini` integration owns the shared `~/.gemini` content surface, not the editor's user profile. `configs/platform-defaults.json` therefore records the lever as verified but `not-writable`.

**Collision warning for Phase 3**: because both integrations resolve to the same `~/.gemini` home, a `~/.gemini/settings.json` default written on behalf of `gemini-cli` **will also be read by anything else using that home**. Phase 3 must treat the `~/.gemini/settings.json` write as belonging to exactly one platform id to avoid two integrations racing to own one file.

### gemini-cli - VERIFIED

Google's own configuration reference documents `model.name` ("The Gemini model to use for conversations", default `undefined`) and `general.defaultApprovalMode` (enum `"default" | "auto_edit" | "plan"`, default `"default"`; the docs note YOLO mode is command-line only). A thinking budget exists but is nested per model alias at `modelConfigs.aliases[*].modelConfig.generateContentConfig.thinkingConfig.thinkingBudget` rather than as a top-level setting, so it is **not** a clean top-level lever and is recorded but not recommended for seeding. Paths: `~/.gemini/settings.json` (user), `.gemini/settings.json` (project), plus documented system-wide paths per OS.

Note that this platform is **enterprise-only** in Nexus-Hub post-2026-06-18 and installs only under the `--enterprise` flag. The lever is real; its audience is narrow.

### hermes - VERIFIED

`~/.hermes/config.yaml` is documented as the primary config file, with resolution order CLI arguments, then `config.yaml`, then `.env`, then built-in defaults. Documented keys include `model.default`, `model.provider`, `agent.reasoning_effort` (`none | minimal | low | medium | high | xhigh | max | ultra`), and the approval gates `skills.write_approval`, `skills.guard_agent_created`, and `memory.write_approval`.

**Drift corrected in v3.17.0.** The 2026-08-08 record and seeded default used top-level `reasoning_effort`. The current first-party page nests the global default under `agent.reasoning_effort` and states that `/reasoning <level> --global` persists to that path. The source manifest and regression test now enforce the nested shape.

Surface alignment is **Exact**: `~/.hermes` is precisely the home Nexus-Hub already detection-gates this integration on.

### kimi - VERIFIED

`~/.kimi-code/config.toml` (or `$KIMI_CODE_HOME/config.toml`) documents `default_model` ("Default model alias; must be defined in models"), a `[thinking]` table with `effort` ("Thinking effort level (for example low, medium, high, xhigh, max)") plus `enabled` and `keep`, `default_permission_mode` (`manual | yolo | auto`), and `[[permission.rules]]` array tables with required `decision` and `pattern` fields.

**This row is the redemption of the precedent that motivates this whole document.** The fabricated `.kimi/agent.yaml` was dropped in v3.15.0; the real, documented Kimi lever is a TOML config at `~/.kimi-code/`, which is exactly the path v3.15.0 migrated the integration to. The lesson holds in both directions: the invented file was wrong, and the correct one was findable by reading the vendor's documentation.

### nexus-ai - UNVERIFIED

**Reason UNVERIFIED**: the project's repository (`github.com/bendourthe/Nexus-AI`) is now public, and neither it nor any first-party page documents a user-facing behavioral-default configuration surface (re-checked 2026-10-15). An earlier authenticated inspection, made while the repository was private, of the repository found no user-facing behavioral-default configuration surface: the `configs/` directory contains build tooling only (dependency-cruiser, stryker, vitest), a code search for documentation of a `.nexus-ai` home config returned zero results, and no VS Code `contributes.configuration` block was found.

This is recorded as UNVERIFIED rather than "not applicable" so a future reader can tell that it **was** checked. Should Nexus-AI later document a settings surface, this row becomes verifiable; note that a private-repo citation is auditable only by the maintainer, which is a legitimate but weaker form of evidence than a public vendor page.

### openclaw - VERIFIED

`~/.openclaw/openclaw.json` (JSON5, so comments and trailing commas are permitted) documents `agents.defaults.model.primary` and `agents.defaults.model.fallbacks`, with `agents.defaults` described as holding agent-loop behavior.

Surface alignment is **Exact**: the adapter reads `~/.openclaw/openclaw.json` to resolve `agents.defaults.workspace`, then installs `AGENTS.md`, `SOUL.md`, `IDENTITY.md`, and native skills at that configured workspace. It falls back to `~/.openclaw/workspace` only when no environment or config override exists.

**Source-selection note**: searches for this platform surfaced several community documentation mirrors (`clawdocs.org`, `getopenclaw.ai`, `open-claw.bot`). Only `docs.openclaw.ai` was used, and only it should be used in future re-verification.

### opencode - VERIFIED

`opencode.json` documents `model` (a `provider/model` string, primary model selection), `permissions` (plural: an ordered array of rule objects with `action`, `resource`, and `effect` keys, where `effect` is `allow`, `deny`, or `ask`; it can also appear inside `agents.<name>`), `default_agent` ("the primary agent used when a session does not select one explicitly"), and `subagent_depth` (default `1`). The singular `permission` key and `small_model` are NOT mentioned on the page fetched 2026-11-14 (corrected from the 2026-08-30 row; v4.15 WN-31). The page documents no reasoning-effort setting and no approval-policy setting beyond the per-rule `ask` effect, so no flat behavioral-default lever Nexus-Hub could seed exists: **no behavioral-default lever is documented**, and nothing is seeded for OpenCode. Global path `~/.config/opencode/opencode.json(c)`, project path `opencode.json(c)` in the project directory or `.opencode/opencode.json(c)`; configurations **merge** rather than replace (farthest directory to closest, `.opencode` configs over direct configs, `/etc/opencode` over all), so non-conflicting settings are kept. Source: https://opencode.ai/docs/config/, fetched 2026-11-14.

Surface alignment is **Exact**: `~/.config/opencode` is precisely the integration's `global_dir`. The documented merge semantics are also the friendliest of any platform in this table for a non-clobbering write.

### pi - VERIFIED

Added to the registry on 2026-08-25 and classified in the same change, so it carries no status from the v3.19.0 pass above.

`~/.pi/agent/settings.json` (global) and `.pi/settings.json` (project) are documented as JSON settings files where "project settings override global settings". The Model & Thinking table documents `defaultProvider` ("Default provider (e.g., `\"anthropic\"`, `\"openai\"`)"), `defaultModel` ("Default model ID"), and `defaultThinkingLevel` with the enumerated values `off | minimal | low | medium | high | xhigh | max`. Also documented: `thinkingBudgets` (per-level token budgets) and `hideThinkingBlock`.

`defaultThinkingLevel` is the closest analog in the table to Claude's `effortLevel` and Qwen's `model.reasoningEffort`: a first-class top-level effort scalar, in a JSON file at a path the integration already targets, with `medium` among its documented values. Surface alignment is Exact.

Two keys are deliberately NOT seeded. `defaultModel` is a bare model ID with no documented default and no vendor-documented safe self-selecting value, and `defaultProvider` scopes it; pinning either would hand a fresh install a provider and model the user's credentials may not reach. That is precisely the failure the do-not-invent rule exists to prevent, so both are recorded under `omitted` rather than guessed.

One caveat belongs on the record because it changes when a seeded value takes effect: pi gates project-local `.pi` resources behind its own project-trust prompt, and non-interactive runs fall back to the global `defaultProjectTrust`. A value seeded into the GLOBAL settings file is unaffected; a project-scoped one is inert until the user trusts the folder. Nexus-Hub seeds the global file only and never pre-trusts a folder on the user's behalf.

### qwen - VERIFIED

`~/.qwen/settings.json` (user) and `.qwen/settings.json` (project) document `model.name` ("The Qwen model to use for conversations"), `model.reasoningEffort` ("How hard reasoning-capable models think, applied across all providers", values `low | medium | high | xhigh | max`), and `tools.approvalMode` (`plan | default | auto-edit | auto | yolo`, documented default `"auto"`). Also documented: `model.maxToolCalls`, `model.maxWallTimeSeconds`, and `fastModel`.

Qwen is the closest structural analog to Claude in this table: a first-class, top-level reasoning-effort scalar plus a model pin, both in a JSON settings file at a path Nexus-Hub already targets.

### windsurf - UNVERIFIED

**Reason UNVERIFIED**: mode, model, and approval behavior are documented as in-app controls only. The current documentation states modes are switched "using the mode selector below the input box, or by using the keyboard shortcut", names no configuration file path, and points to a permissions page rather than a disk-based setting. Administrator-set default models are described as a team-admin dashboard control, not a file a third-party installer could write.

**Rebrand finding, recorded because it is load-bearing**: `docs.windsurf.com` now issues a **307 redirect to `docs.devin.ai/desktop/...`**. This is first-hand confirmation of the Cognition rebrand that `AGENTS.md` flags as reported-but-unconfirmed in its dated 2026-07-08 roster-verification note. The integration is already marked deprecated-but-served and detection-gated; this finding does not change that posture, but the AGENTS.md note can now cite a first-party observation rather than third-party reporting.

## Approval-mode levers (v4.15.10)

The `approvals` setting maps each Nexus mode to the host tool's own mode through the settings catalog, not through `configs/platform-defaults.json`: these are user-chosen values for new sessions, written with the user's confirmation, never install-time seeds. Each row below was fetched on 2026-11-29 and is admitted on the vendor documentation alone (`admission_basis: "vendor-documented"`); a live check stays a maintainer step. Scope boundary: this section owns the mapping sources, `settings-control-contract.md` owns the engine rules.

| Tool surface | Key written | Manual | Auto | Full-auto | Source |
|---|---|---|---|---|---|
| Claude Code CLI | `permissions.defaultMode` in `~/.claude/settings.json` | `default` | `auto` | `bypassPermissions` | [permission-modes](https://code.claude.com/docs/en/permission-modes), [permissions](https://code.claude.com/docs/en/permissions), [settings](https://code.claude.com/docs/en/settings), [managed-settings](https://code.claude.com/docs/en/managed-settings) |
| Claude Code in VS Code and Cursor | `claudeCode.initialPermissionMode` in the editor user settings | `default` | key removed | `bypassPermissions` | [vs-code](https://code.claude.com/docs/en/vs-code) |
| Codex CLI | `approval_policy`, `sandbox_mode`, `approvals_reviewer` in `~/.codex/config.toml` | `on-request`, `workspace-write`, `user` | `on-request`, `workspace-write`, `auto_review` | `never`, `danger-full-access`, `user` | [permission-modes](https://learn.chatgpt.com/docs/permission-modes), [managed configuration](https://learn.chatgpt.com/docs/enterprise/managed-configuration) |
| Cursor CLI | `approvalMode` in `~/.cursor/cli-config.json` | `allowlist` | `auto-review` | `unrestricted` | [configuration](https://cursor.com/docs/cli/reference/configuration), [run modes](https://cursor.com/docs/agent/security/run-modes) |
| Antigravity CLI | `agentMode`, `toolPermission` in `~/.gemini/antigravity-cli/settings.json` | `""`, `request-review` | `auto`, `request-review` | `""`, `always-proceed` | [modes](https://antigravity.google/docs/cli/modes), [settings](https://www.antigravity.google/docs/settings?tab=cli) |

Not settable, with no documented file key: Cursor IDE run modes (DF-110), Antigravity IDE presets (DF-111), the Codex IDE access picker (DF-109). Recheck all three at each release through `platform-contract-verification`.

## What this means for the defaults file

Phase 3 declares the VERIFIED levers in `configs/platform-defaults.json`. Three constraints from this pass carry into that work:

1. **A VERIFIED classification is permission to consider a platform, not permission to write a file.** The Surface alignment column remains the gate. Copilot became Exact only after the integration deliberately adopted native `~/.copilot` surfaces.
2. **Do not seed a key the vendor does not document just because a sibling platform has one.** `antigravity2` documents `agentMode` but no model or effort key, and `cursor` has no config-file default-model mechanism. Both are VERIFIED only for the levers their current sources name.
3. **`~/.gemini/settings.json` must be owned by exactly one platform id.** `gemini` and `gemini-cli` share a home; two integrations writing one file is a collision, not a convenience.

## Re-verification log

Lever re-verification rides along with the existing `platform-contract-verification` remit (wired in Phase 4). The read-contract's `meta.verified_for_version` marker **hard-gates** a release; this document's freshness does **not**, and that asymmetry is deliberate: a vendor renaming a setting should surface promptly, but it should not wedge an unrelated release.

| Date | Version | Scope | Outcome |
|---|---|---|---|
| 2026-10-29 | v4.14.5 | Targeted re-fetch of the Codex configuration reference and the Memories page (T006, T007) | Five memory keys recorded as checked and not seeded (`features.memories`, `memories.extract_model`, `memories.consolidation_model`, `memories.disable_on_external_context`, `memories.min_rate_limit_remaining_percent`); defaults as documented: off, none, none, `false`, `25`. Neither page documents which plans can reach which model ids. No installer default changed. SCOPE LIMIT: only the Codex memory keys were re-read; the rest of the Codex row and the other thirteen integrations were NOT re-fetched and carry no status claim from this cycle. |
| 2026-10-01 | v4.13.9 | Targeted re-fetch of the Codex configuration reference (T408); `developers.openai.com/codex/config-reference` redirected to `learn.chatgpt.com` as already recorded | DRIFT recorded. `model_reasoning_effort` is now documented as a model-advertised string (low, medium, high, xhigh, max, or ultra) instead of the `minimal | low | medium | high | xhigh` enum; `approval_policy` drops `untrusted`; the project-scope restriction no longer names `approval_policy` or `sandbox_mode`. The seeded values (`medium`, `on-request`, `workspace-write`) remain documented values, so no installer default changed. SCOPE LIMIT: only the Codex row was re-fetched. |
| 2026-09-01 | v4.4.0 | Ride-along on the FULL read-contract re-verification (claude, cursor, codex, copilot, antigravity, gemini-cli, opencode, openclaw, qwen, kimi, windsurf re-fetched) | No lever drift signal on any vendor page visited: no key rename, no config-path move, and one already-recorded redirect (OpenAI Codex 308 to `learn.chatgpt.com`). SCOPE LIMIT, stated plainly: this pass targeted READ-PATHS. Lever rows were re-checked only incidentally while those pages were open, so the remaining integrations were NOT re-fetched and carry no status claim from this cycle; their rows are carried forward from the 2026-08-30 full correction pass. ONE INSTALLER DEFAULT DID CHANGE THIS RELEASE, and it is the only entry in this log's history to say so: Claude Code's `effortLevel` and `env.CLAUDE_CODE_EFFORT_LEVEL` were raised from `medium` to `high` in `configs/platform-defaults.json`. That was a deliberate Nexus-Hub product decision, NOT vendor drift -- both key names and the `~/.claude/settings.json` write path are unchanged and re-confirmed. `sync_platform_defaults.py --check` reports 13 platforms with all derived artifacts in sync. |
| 2026-08-30 | v4.1.2 | All sixteen registered integrations, full correction pass | 13 VERIFIED, 3 UNVERIFIED. Antigravity CLI now seeds the documented `agentMode: default` value. Copilot alignment is Exact after adopting native `~/.copilot` surfaces. OpenClaw alignment is Exact because the adapter reads `openclaw.json` to resolve the configured workspace. Nexus-AI remains UNVERIFIED. |
| 2026-08-28 | v4.1.2 | Ride-along on the read-contract targeted re-fetch (claude, cursor, codex) | No lever drift signal on the pages visited for read-paths: no key rename, no config-path move, no new cross-host redirect. SCOPE LIMIT: the other thirteen integrations were NOT re-fetched and carry no status claim from this cycle. No installer default changed. |
| 2026-08-28 | v4.1.1 | Ride-along on the read-contract targeted re-fetch (claude, cursor, codex) | No lever drift signal on the pages visited for read-paths: no key rename, no config-path move, no new cross-host redirect. SCOPE LIMIT: the other thirteen integrations were NOT re-fetched and carry no status claim from this cycle. No installer default changed. |
| 2026-08-28 | v4.1.0 | All sixteen registered integrations, full pass | 13 VERIFIED, 3 UNVERIFIED. All thirteen public first-party sources retained their documented key names and config paths, with no new cross-host redirect. Antigravity IDE and Windsurf/Devin still expose UI-only behavior without a seedable file; Nexus-AI remains privately auditable only. No installer default changed. |
| 2026-08-23 | v3.19.2 | Ride-along on the read-contract re-fetch (claude, codex, cursor, antigravity, gemini-cli, opencode, qwen, kimi) | No lever drift signal on the pages visited for read-paths: no key rename, no config-path move, no new cross-host redirect. SCOPE LIMIT: the other eight integrations were NOT re-fetched and carry no status claim from this cycle. No installer default changed. |
| 2026-08-22 | v3.19.0 | All sixteen registered integrations, full pass | 13 VERIFIED, 3 UNVERIFIED. All public first-party sources retained their documented key names and config paths. Antigravity IDE and Windsurf/Devin still document only UI behavior without a seedable file; Nexus-AI remains privately auditable only. No installer default changed. |
| 2026-08-17 | v3.17.4 | All sixteen registered integrations, full pass | 13 VERIFIED, 3 UNVERIFIED. Every public first-party source returned HTTP 200 and retained the expected key or documented UI-only posture. OpenClaw still documents `agents.defaults`, model fallbacks, and `openclaw.json`; Nexus-AI remains privately auditable only. No installer default changed. |
| 2026-08-16 | v3.17.3 | All sixteen registered integrations, full pass | 13 VERIFIED, 3 UNVERIFIED. All documented keys and config paths remain valid. Cursor still documents `approvalMode` and sandbox controls separately from hook responses; Antigravity IDE and Windsurf still expose UI behavior without a seedable config file, and Nexus-AI remains privately auditable only. No installer default changed. |
| 2026-08-15 | v3.17.2 | All sixteen registered integrations, full pass | 13 VERIFIED, 3 UNVERIFIED. Existing seeded keys and write paths remain valid. Additive documentation drift clarifies Codex granular approvals, Cursor `approvalMode`, Antigravity CLI `toolPermission` and `artifactReviewPolicy`, Hermes `approvals.mode`, and Copilot's separate editable-settings and saved-approvals files. No installer default changed, and the retired autonomy controller is not replaced. |
| 2026-08-15 | v3.17.0 | All sixteen registered integrations, full pass | 13 VERIFIED, 3 UNVERIFIED. Gemini Code Assist moved from UNVERIFIED to VERIFIED with a surface mismatch after its docs added `geminicodeassist.agentYoloMode`. Hermes remained VERIFIED but its reasoning key drifted from top-level `reasoning_effort` to `agent.reasoning_effort`; the source manifest and test were corrected. All other key names, paths, and source hosts remained aligned. |
| 2026-08-08 | v3.16.0 | All sixteen registered integrations, first pass | 12 VERIFIED, 4 UNVERIFIED. Two doc-host redirects discovered and followed (Claude 301 to `code.claude.com`; OpenAI Codex 308 chain to `learn.chatgpt.com`). One rebrand confirmed first-hand (`docs.windsurf.com` 307 to `docs.devin.ai`). |
| 2026-08-12 | v3.16.6 | Targeted ride-along on the read-contract pass (claude, codex only) | No drift signal observed on either vendor's docs during the read-contract fetches: no key rename, no config-path move, no new redirect. The other fourteen integrations were not re-fetched (targeted patch pass); the full lever re-verification rides with the full read-contract pass owed at v3.17.0. |

| 2026-08-14 | v3.16.8 | Targeted ride-along on the read-contract pass (claude, codex only) | No drift signal on either vendor's docs during the read-contract fetches: no key rename, no config-path move, and both source URLs resolved directly with no cross-host redirect. The other fourteen integrations were NOT re-fetched (targeted patch pass) and carry no status claim from this cycle. The full lever re-verification still rides with the full read-contract pass owed at v3.17.0. |

| 2026-08-21 | v3.18.0 | Ride-along on the FULL read-contract pass (claude, codex, cursor, antigravity, gemini-cli, opencode, qwen, kimi) | No lever drift signal on any vendor page visited: no key rename, no config-path move, and one already-recorded redirect (OpenAI Codex 308 to `learn.chatgpt.com`). SCOPE LIMIT, stated plainly: lever rows were re-checked only incidentally while those pages were open for read-path verification, and the eight remaining integrations were NOT re-fetched, so they carry no status claim from this cycle. Two vendor doc URLs on record returned 404 (qwen skills, kimi skills) and their current pages were located by search; both documented the same paths. No installer default changed. |

| 2026-08-22 | v3.18.1 | Ride-along on the FULL read-contract pass (claude, codex, cursor, antigravity, gemini-cli, opencode, qwen, kimi) | No lever drift signal on any vendor page visited: no key rename, no config-path move, and no new cross-host redirect. SCOPE LIMIT, stated plainly: this release's pass targeted READ-PATHS. Lever rows were re-checked only incidentally while those pages were open, and the eight remaining integrations were NOT re-fetched, so they carry no status claim from this cycle. One positive documentation finding, recorded here because it affects a Cursor row's evidence base rather than its keys: `cursor.com/docs/skills` now documents the user-global `~/.cursor/skills/` and `~/.agents/skills/` paths outright, where the rules page previously documented no user-global filesystem path at all. No installer default changed. |
| 2026-08-22 | v3.18.3 | Ride-along on the DELTA read-contract pass (claude, opencode, kimi re-fetched) | No BEHAVIORAL-lever drift signal on the three vendor pages visited: no key rename, no config-path move, no new cross-host redirect. SCOPE LIMIT, stated plainly: this pass targeted read-paths for three platforms, so the other thirteen integrations were NOT re-fetched and carry no status claim from this cycle - their rows are carried forward from the 2026-08-21 full pass. Separately and NOT to be confused with this table: four platforms (opencode, kimi, hermes, nexus-ai) were surveyed this cycle for INVOCATION-POLICY levers, a different contract living in skill-invocation-policy-levers.md, closing v3.17 DF-1. That survey says nothing about the behavioral defaults this table tracks. No installer default changed. |
| 2026-09-04 | v4.4.5 | Ride-along on the FULL read-contract pass (13 platforms enumerated, 12 re-fetched); Claude lever pages fetched directly (settings, settings-reference, model-config) | DRIFT on claude: `effortLevel` now documents `max` and the definition moved to `settings-reference` / `model-config`; `CLAUDE_CODE_EFFORT_LEVEL` does NOT accept `max`; new `modelSettings` per-model key. Seeded `high` values remain valid on both keys, so `configs/platform-defaults.json` changes only its `doc_statement`, `source_url`, and `verified` date. No other vendor page visited showed a key rename, config-path move, or host redirect. |
| 2026-09-05 | v4.7.0 | Targeted re-fetch of the Claude Code model-config and settings pages for the effort-level contract (Phase 1 sub-task 1.1); other platforms not re-fetched this pass | CORRECTED a recorded-statement inversion: the settings keys (`effortLevel`, `modelSettings`) accept `low`, `medium`, `high`, `xhigh` and reject `max`; `CLAUDE_CODE_EFFORT_LEVEL` accepts a level name or `auto` and is the persistent path to `max`. Seeded value `high` is valid on both, so no seeded value changed. `sync_platform_defaults.py --check` clean after `--apply`. |

| 2026-09-08 | v4.8.0 | Ride-along on the PARTIAL read-contract pass (claude, codex, pi re-fetched) | No BEHAVIORAL-lever drift signal on the three vendor pages visited: no key rename, no config-path move, and no new cross-host redirect (docs.claude.com still 301s to code.claude.com, which the contract already records post-redirect). SCOPE LIMIT, stated plainly: this pass targeted read-paths for three platforms, so the other eleven integrations were NOT re-fetched and carry no status claim from this cycle; their rows are carried forward from the 2026-09-04 full pass. `pi` was the priority because its adapter is new in this range, and it documents no behavioral-default lever, which remains a valid and expected result rather than a gap. No installer default changed; `sync_platform_defaults.py --check` clean. |
| 2026-09-28 | v4.13.3 | Ride-along on the FULL read-contract pass (14 platforms enumerated, 13 re-fetched) | DRIFT, advisory, not yet changed in `configs/platform-defaults.json` (v4.13.3 WN-6): claude `effortLevel` in user settings is ignored on Opus 5.5 and later, with per-model levels under `modelSettings` (settings-reference page), while the seeded `env.CLAUDE_CODE_EFFORT_LEVEL` still applies; codex `model_reasoning_effort` now lists `low|medium|high|xhigh|max|ultra` and `approval_policy` `on-request|never|granular` (`untrusted` unsupported), and the page no longer names these keys as user-only, while every seeded value stays valid; antigravity2 `agentMode` keeps its key, path, and values but `default` now pauses for diff review before file changes and `plan` prepends a `/plan` prefix. MATCH on copilot, cursor, opencode, gemini, gemini-cli, qwen, openclaw, kimi, and pi. windsurf stays UNVERIFIED (UI controls only); nexus-ai UNVERIFIED (private). |

When re-verifying, check three things per platform: that the documented key names are unchanged, that the config file path is unchanged, and that the source URL still resolves without a redirect to a new host. A redirect is not cosmetic; it is the earliest signal that a vendor has reorganized or renamed a product.

### 2026-09-08 - v4.9.0 release follow-up

The [17-row official-source sweep](../archives/v4/v4.9/development/qualification/v4.9-platform-verification.md) found one default-value mismatch. Copilot new installs now seed the documented string `disable` for `permissions.disableBypassPermissionsMode`, confirmed again in the [official configuration reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference). Existing user settings remain seed-if-absent; no user configuration migration was performed. Fourteen rows have documented keys, three remain UNVERIFIED, and this advisory contract has no release freshness gate.

### 2026-09-14 - v4.12 portable attribution

Claude attribution is VERIFIED for the documented `attribution.commit` and `attribution.pr` keys: empty strings disable commit trailers and pull-request attribution. The [official configuration documentation](https://code.claude.com/docs/en/configuration) was retrieved through its indexed attribution section on 2026-09-14. The current settings overview links to `settings-reference`, whose full retrieval exceeded the web tool response limit; no additional key such as `sessionUrl` is asserted from that unavailable page. This targeted check does not refresh prior effort/model evidence or other platforms. `configs/platform-defaults.json` owns the seeded values; the settings template and Claude adapter fallback are synchronized. No undocumented Cursor, Codex or Antigravity attribution setting is invented. Shared Git enforcement and agent instructions cover those local Git paths.

### 2026-09-16 - v4.12.1 read-contract pass (lever rows rechecked in passing)

Scope: the nine vendor pages fetched for the v4.12.1 read-contract verification were also checked for lever drift while open. No lever key, config path, or allowed-value set was observed to change, and no lever was removed. Two host moves are recorded for the record: Codex documentation 308-redirects from `developers.openai.com` to `learn.chatgpt.com`, and the Windsurf documentation host now resolves to `docs.devin.ai` following the Devin rebrand; neither changed a documented lever key. `kimi` and `pi` were NOT rechecked this cycle and retain their prior classification. This was a passing recheck during a read-contract pass, not a dedicated lever research sweep, and no row was promoted from UNVERIFIED on its basis. This contract remains advisory with no release freshness gate.

### 2026-09-28 - v4.13.4 targeted read-contract pass (no lever recheck)

Scope: the v4.13.4 release re-fetched only the Claude, Cursor, and Codex skill-discovery pages for the read-contract stamp. Those pages do not document the effort, model, or approval levers, so no lever row was rechecked or reclassified this cycle; every lever keeps the classification from its last recorded check. This contract remains advisory with no release freshness gate.

### 2026-09-29 - v4.13.5 targeted read-contract pass (no lever recheck)

Scope: the v4.13.5 release re-fetched only the Claude, Cursor, and Codex skill-discovery pages for the read-contract stamp. Those pages do not document the effort, model, or approval levers, so no lever row was rechecked or reclassified this cycle. This contract remains advisory with no release freshness gate.

### 2026-09-30 - v4.13.6 targeted read-contract pass (no lever recheck)

Scope: the v4.13.6 release re-fetched only the Claude, Cursor, and Codex skill-discovery pages for the read-contract stamp. Those pages do not document the effort, model, or approval levers, so no lever row was rechecked or reclassified this cycle. This contract remains advisory with no release freshness gate.

### 2026-10-02 - v4.13.7 targeted read-contract pass (no lever recheck)

Scope: the v4.13.7 release re-fetched only the Claude, Cursor, and Codex skill-discovery pages and the Cursor hooks page for the read-contract stamp. Those pages do not document the effort, model, or approval levers, so no lever row was rechecked or reclassified this cycle. This contract remains advisory with no release freshness gate.


### 2026-10-13 - v4.13.11 release qualification

The full 17-row primary-source review of 2026-10-12 remains the detailed evidence, including PARTIAL and UNVERIFIED classifications. Current discovery-page re-fetches do not requalify every behavioral lever. Claude's current model configuration still documents per-model effort settings; Aider still documents home, repository, and current-directory YAML configuration; Pi still distinguishes trusted project and user configuration. The Codex configuration page resolved, but targeted content retrieval failed, so its lever details are carried from the dated review rather than freshly qualified. Hermes configuration was fetched without a complete lever re-review. No lever classification, seeded value, or approval policy was changed. This advisory record has no release freshness gate.

### 2026-10-15 - v4.13.13 ride-along lever check

Ride-along on the full read-contract pass (14 platforms re-fetched). All VERIFIED key names and config paths are unchanged. OpenClaw's cited page became an index; its keys now sit on `gateway/configuration/common-tasks`, so the source URL and verification date moved (keys unchanged, no seeding change). Nexus-AI stays UNVERIFIED with a corrected reason (repository now public; still no documented settings surface). Windsurf stays UNVERIFIED (modes page documents UI controls only). Advisory only; no freshness marker exists for this contract by design.

### 2026-10-16 - v4.14.0 targeted subagent-model verification

Fetched only the canonical Claude sub-agents and model-config pages. This pass verifies the subagent lever, its precedence, accepted values, built-in exception, force override, and conditional unavailable-model handling. Existing configuration and model-config source links remain intact. Other platform rows retain their evidence dates. One installer default will change only after Phase 2 pins shipped agents and Phase 3 passes the delivery gates; no default changes in this phase.

### 2026-10-16 - v4.14.0 targeted effort-delivery verification

The three requested Claude effort references and the current models overview were fetched. The settings-reference page exceeded the browser tool's response-size limit; the exact canonical URL returned HTTP 200 with Accept: text/markdown, 425177 bytes. The evidence records the narrower source scope, per-model saving, environment precedence, supported levels, and canonical IDs. This changes Claude effort delivery only; other platform entries retain their values and evidence dates.

### 2026-10-18 - v4.14.0 scoped release verification

The current platform discovery pass reuses the genuine October 16 Claude subagent and effort-delivery evidence above. Discovery references do not requalify every behavioral default. All other lever rows retain their prior dates and classifications, including partial and unverified surfaces. No memory lever, approval policy or seeded default changes in this release step. This remains an advisory record without a freshness gate.

### 2026-10-20 - v4.14.1 release verification

Every lever row was re-fetched from first-party documentation alongside the read-contract pass. All VERIFIED rows MATCH; no key was renamed or removed and no seeded default changes. Antigravity 1.0 remains UI-only (its settings page moved to `docs/settings?tab=ide`). Pi's settings page now shows "Automatic" as the default for `defaultProvider` and `defaultModel`, with the keys unchanged. Nexus-AI's no-lever finding was not re-examined this cycle. This remains an advisory record without a freshness gate.

### 2026-12-04 - v4.15.20 advisory release review

This release does not change a seeded behavioral default. The previous lever review remains the baseline. The [targeted platform review](../releases/v4/v4.15/development/v4.15.20-platform-verification.md) concerns discovery and workflow reporting. Vendor-specific commands that Nexus-Hub runs through Settings remain subject to qualification.

### 2026-12-03 - v4.15.19 advisory release review

No lever row was re-fetched for 4.15.19; the [release platform verification](../releases/v4/v4.15/development/v4.15.19-platform-verification.md) reuses the v4.15.2 review below. No lever key, seeded default, source record or gating policy changed in this range.

### 2026-12-02 - v4.15.18 advisory release review

No lever row was re-fetched for 4.15.18; the [release platform verification](../releases/v4/v4.15/development/v4.15.18-platform-verification.md) reuses the v4.15.2 review below. No lever key, seeded default, source record or gating policy changed in this range.

### 2026-12-02 - v4.15.17 advisory release review

No lever row was re-fetched for 4.15.17; the [release platform verification](../releases/v4/v4.15/development/v4.15.17-platform-verification.md) reuses the v4.15.2 review below. No lever key, seeded default, source record or gating policy changed in this range.

### 2026-12-02 - v4.15.16 advisory release review

No lever row was re-fetched for 4.15.16; the [release platform verification](../releases/v4/v4.15/development/v4.15.16-platform-verification.md) reuses the v4.15.2 review below. No lever key, seeded default, source record or gating policy changed in this range. The installers' read-only report of a stale Codex desktop-app path reads `~/.codex/config.toml` but writes nothing, so it adds no lever.

### 2026-12-01 - v4.15.10 advisory release review

No existing lever row was re-fetched for 4.15.10; the [release platform verification](../releases/v4/v4.15/development/v4.15.10-platform-verification.md) reuses the v4.15.2 review below. One lever family was added in this range: the approval-mode mappings for Claude Code, Claude Code in VS Code and Cursor, Codex CLI, Cursor CLI and Antigravity CLI, fetched 2026-11-29 and recorded in the Approval-mode levers section above. The release also carries the Antigravity editor defaults added in 4.15.15. No other lever key, seeded default, source record or gating policy changed.

### 2026-12-01 - v4.15.15 advisory release review

No existing lever row was re-fetched for 4.15.15; the [release platform verification](../releases/v4/v4.15/development/v4.15.15-platform-verification.md) reuses the v4.15.2 review below. One lever was added in this range: the Antigravity editor defaults (`antigravity.autoOpenFiles` and `workbench.editor.enablePreview`), verified 2026-11-30 and recorded in the Antigravity section above. No other lever key, seeded default, source record or gating policy changed.

### 2026-11-29 - v4.15.14 advisory release review

No lever row was re-fetched for 4.15.14; the [release platform verification](../releases/v4/v4.15/development/v4.15.14-platform-verification.md) reuses the v4.15.2 review below. No lever key, seeded default, source record or gating policy changed in this range.

### 2026-11-28 - v4.15.8 advisory release review

No lever row was re-fetched for 4.15.8; the [release platform verification](../releases/v4/v4.15/development/v4.15.8-platform-verification.md) reuses the v4.15.2 review below. No lever key, seeded default, source record or gating policy changed in this range.

### 2026-11-27 - v4.15.12 advisory release review

No lever row was re-fetched for 4.15.12; the [release platform verification](../releases/v4/v4.15/development/v4.15.12-platform-verification.md) reuses the v4.15.2 review below. No lever key, seeded default, source record or gating policy changed in this range.

### 2026-11-27 - v4.15.11 advisory release review

No lever row was re-fetched for 4.15.11; the [release platform verification](../releases/v4/v4.15/development/v4.15.11-platform-verification.md) reuses the v4.15.2 review below. No lever key, seeded default, source record or gating policy changed in this range.

### 2026-11-27 - v4.15.9 advisory release review

No lever row was re-fetched at release time for 4.15.9; the [release platform verification](../releases/v4/v4.15/development/v4.15.9-platform-verification.md) reuses the v4.15.2 review below. The one lever-file change in this range is the dated subagent-effort paragraph above, recorded from the v4.15.9 plan's own documentation fetch of 2026-11-21. No lever key, seeded default, source record or gating policy changed.

### 2026-11-27 - v4.15.7 advisory release review

No lever row was re-fetched for 4.15.7; the [release platform verification](../releases/v4/v4.15/development/v4.15.7-platform-verification.md) reuses the v4.15.2 review below. No lever key, seeded default, source record or gating policy changed in this range.

### 2026-11-27 - v4.15.6 advisory release review

No lever row was re-fetched for 4.15.6; the [release platform verification](../releases/v4/v4.15/development/v4.15.6-platform-verification.md) reuses the v4.15.2 review below. No lever key, seeded default, source record or gating policy changed in this range.

### 2026-11-19 - v4.15.5 advisory release review

No lever row was re-fetched for 4.15.5; the [release platform verification](../releases/v4/v4.15/development/v4.15.5-platform-verification.md) reuses the v4.15.2 review below. No lever key, seeded default, source record or gating policy changed in this range.

### 2026-11-18 - v4.15.4 advisory release review

No lever row was re-fetched for 4.15.4; the [release platform verification](../releases/v4/v4.15/development/v4.15.4-platform-verification.md) reuses the v4.15.2 review below. No lever key, seeded default, source record or gating policy changed in this range.

### 2026-11-17 - v4.15.3 advisory release review

No lever row was re-fetched for 4.15.3; the [release platform verification](../releases/v4/v4.15/development/v4.15.3-platform-verification.md) reuses the same-day v4.15.2 review below. No lever key, seeded default, source record or gating policy changed in this range.

### 2026-11-16 - v4.15.2 advisory release review

Every lever row was re-fetched alongside the [release platform verification](../releases/v4/v4.15/development/v4.15.2-platform-verification.md): 15 of 17 are unchanged and 2 are additive (Claude `effortLevel` is now mostly saved per model under `modelSettings`, where `maxEffortLevel` `"max"` sets no cap and the seeded `high` stays valid; Pi `defaultThinkingLevel` lists `"off"` to `"max"`). OpenCode `small_model` is documented only as a v1 migration item, and the Hermes `agent.reasoning_effort` and `approvals.mode` keys were not re-read this cycle. No lever key, seeded default, source record or gating policy changed.

### 2026-11-15 - v4.15.1 advisory release review

Every lever row was re-fetched alongside the [release platform verification](../releases/v4/v4.15/development/v4.15.1-platform-verification.md): 16 of 17 are unchanged and 1 is additive (Claude `modelSettings` also takes `maxEffortLevel` and `autoCompactWindow`; the seeded `high` stays valid). The corrected OpenCode row (`model`, `permissions`, `default_agent`) matches the vendor page, closing the v4.15.0 finding. Qwen's `tools.approvalMode` page states default `auto`. No lever key, seeded default, source record or gating policy changed.

### 2026-11-12 - v4.15.0 advisory release review

Every lever row was re-fetched alongside the [release platform verification](../releases/v4/v4.15/development/v4.15.0-platform-verification.md): 13 of 17 are unchanged, 3 are additive (Claude `effortLevel` lists low to xhigh and the seeded `high` stays valid; Codex adds `max` and `ultra` examples and marks `untrusted` unsupported and `on-failure` deprecated; Hermes `agent.reasoning_effort` accepts none to `ultra`), and 1 changed: the OpenCode configuration page documents `permissions` as a rule list and no longer mentions `small_model`, while the lever row records `permission` and `small_model`. Nothing is seeded for OpenCode, so no delivered behavior changes; the row correction is recorded as v4.15 known gap WN-31. The Antigravity `agentMode` seed `""` matches the page.

### 2026-11-04 - v4.14.8 advisory release review

Every lever row was re-fetched alongside the [release platform verification](../archives/v4/v4.14/development/v4.14.8-platform-verification.md): 15 of 17 are unchanged. Two findings are recorded as known gaps and change nothing in this release. The Antigravity 2.0 modes page now lists `agentMode` values `auto`, `accept-edits`, `plan` and `""` for default mode, so the seeded literal `default` is no longer a documented value. The Nexus-AI README now names a `nexus.coding.securityPosture` setting, a reclassification candidate that a README alone does not make VERIFIED. No lever key, seeded default, source record or gating policy changed.

### 2026-11-02 - v4.14.7 advisory release review

Reviewed the documented behavioral-default families in the [release platform verification](../archives/v4/v4.14/development/v4.14.7-platform-verification.md). Existing unverified platforms and the Windows Hermes path caveat remain explicit. No lever key, seeded default, source record or gating policy changed; this advisory review does not establish fresh installed-host enforcement.

### 2026-12-04 - v4.15.21 advisory release review

This release leaves seeded behavioral defaults unchanged. The [release platform review](../releases/v4/v4.15/development/v4.15.21-platform-verification.md) covers discovery and the separate scope of installer verification.

### 2026-12-05 - v4.15.22 advisory release review

The [release platform review](../releases/v4/v4.15/development/v4.15.22-platform-verification.md) covers available hook inputs for approval summaries and running work.

### 2026-12-06 - v4.15.23 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.15/development/v4.15.23-platform-verification.md) re-fetched first-party discovery documentation and found no drift relative to v4.15.22.

### 2026-12-08 - v4.15.25 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.15/development/v4.15.25-platform-verification.md) re-fetched the Claude Code and Codex hook documentation for the new deck gate and found no drift relative to v4.15.23.

### 2026-12-09 - v4.15.26 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.15/development/v4.15.26-platform-verification.md) carries the v4.15.25 hook review; no discovery path or hook registration changed.

### 2026-12-11 - v4.15.27 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.15/development/v4.15.27-platform-verification.md) carries the v4.15.25 hook review; no discovery path or hook registration changed.

### 2026-12-12 - v4.15.28 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.15/development/v4.15.28-platform-verification.md) carries the v4.15.25 hook review; no discovery path or hook registration changed.

### 2026-12-14 - v4.15.29 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.15/development/v4.15.29-platform-verification.md) carries the v4.15.25 hook review; no discovery path or hook registration changed.

### 2026-12-16 - v4.15.30 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.15/development/v4.15.30-platform-verification.md) carries the v4.15.25 hook review; no discovery path or hook registration changed.

### 2026-12-16 - v4.16.0 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.0-platform-verification.md) carries the v4.15.25 hook review; no discovery path changed; one Claude Code hook registration was added on documented events.

### 2026-12-16 - v4.16.1 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.1-platform-verification.md) carries the v4.15.25 hook review; no discovery path or hook registration changed.

### 2026-12-16 - v4.16.2 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.2-platform-verification.md) carries the v4.15.25 hook review; no discovery path or hook registration changed.

### 2026-12-17 - v4.16.3 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.3-platform-verification.md) carries the v4.15.25 hook review; no discovery path or hook registration changed; two adapters deliver new hook helper modules.

### 2026-12-17 - v4.16.4 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.4-platform-verification.md) carries the v4.15.25 hook review; no discovery path or hook registration changed.

### 2026-12-17 - v4.16.5 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.5-platform-verification.md) carries the v4.15.25 hook review; no discovery path or hook registration changed; the shared instruction render changed.

### 2026-12-17 - v4.16.6 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.6-platform-verification.md) carries the v4.15.25 hook review; no discovery path or hook registration changed; the settings extension changed.

### 2026-12-18 - v4.16.7 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.7-platform-verification.md) carries the v4.15.25 hook review; no install-time default seeded; Fast is a user-set control written only on confirmation (`fastMode` in Claude Code settings, `service_tier` in Codex config.toml, vendor-documented).

### 2026-12-19 - v4.16.8 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.8-platform-verification.md) carries the v4.15.25 hook review; no install-time default seeded; Fast and the approval mode reach open chats only through the relay after a signed confirmation, using the same vendor-documented fields.

### 2026-12-19 - v4.16.9 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.9-platform-verification.md) carries the v4.15.25 hook review; no install-time default seeded; only the settings extension panel and relay changed.

### 2026-12-20 - v4.16.10 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.10-platform-verification.md) carries the v4.15.25 hook review; no install-time default seeded; only the settings extension panel and relay and a repository test gate changed.

### 2026-12-23 - v4.16.12 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.12-platform-verification.md) carries the v4.15.25 hook review; no install-time default seeded; only the settings extension panel and relay and a repository test gate changed.

### 2026-12-21 - v4.16.11 advisory release review

This release does not change a seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.11-platform-verification.md) carries the v4.15.25 hook review; no install-time default seeded; only the settings extension panel and relay and a repository test gate changed.

### 2026-12-22 - v4.16.13 Claude effort check

Only the Claude effort lever and current model IDs were re-read. The key names and the file path are unchanged. DRIFT in coverage: the `opus`, `sonnet`, and `fable` aliases had moved to models with no per-model entry, so a fresh install ran them at the vendor default. The entries were added. The other Claude levers and every other platform keep their earlier verification dates.

### 2026-12-23 - v4.16.13 advisory release review

This release changes one seeded default: the effort entries for current Claude models, checked on 2026-12-22 as recorded above. The [release platform review](../releases/v4/v4.16/development/v4.16.13-platform-verification.md) carries the v4.15.25 hook review for the other platforms.

### 2026-12-24 - v4.16.14 advisory release review

This release changes no seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.14-platform-verification.md) carries the v4.15.25 hook review.

### 2026-12-28 - v4.16.15 advisory release review

This release changes no seeded behavioral default. The [release platform review](../releases/v4/v4.16/development/v4.16.15-platform-verification.md) names the undocumented Cursor and Antigravity IDE settings that the panel writes.

### 2026-12-29 - v4.17.0 advisory release review

This release changes no seeded behavioral default. The [release platform review](../releases/v4/v4.17/development/v4.17.0-platform-verification.md) carries the v4.15.25 hook review.

### 2026-12-30 - v4.17.1 advisory release review

This release changes no seeded behavioral default. The [release platform review](../releases/v4/v4.17/development/v4.17.1-platform-verification.md) carries the v4.15.25 hook review.

### 2026-12-30 - v4.17.2 advisory release review

This release changes no seeded behavioral default. The [release platform review](../releases/v4/v4.17/development/v4.17.2-platform-verification.md) carries the v4.15.25 hook review.

### 2026-12-31 - v4.17.3 advisory release review

This release changes no seeded behavioral default. The [release platform review](../releases/v4/v4.17/development/v4.17.3-platform-verification.md) carries the v4.15.25 hook review.

### 2027-01-01 - v4.17.4 advisory release review

This release changes no seeded behavioral default. The [release platform review](../releases/v4/v4.17/development/v4.17.4-platform-verification.md) carries the v4.15.25 hook review.
