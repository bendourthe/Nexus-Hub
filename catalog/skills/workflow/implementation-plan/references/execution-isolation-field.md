# Execution Isolation Field

The single owner of when a plan phase records the isolation it needs. `implementation-plan` writes the field; the run-start check of `implement-phase` reads it. The isolation grades are owned by `[[agent-execution-isolation]]`, so this file uses its grade names and does not define them.

## Triggers

A phase carries `**Execution isolation**` only when it does one of these:

1. **Runs third-party code:** a downloaded script, a cloned project's build or benchmark, a fetched binary.
2. **Installs third-party content:** a package, skill, MCP server, hook, or agent plugin.
3. **Processes untrusted external input** (web pages, inbound messages, supplied files) with tools that can write outside the repository or reach the network.

Not triggers, so the field is omitted:

- running the repository's own tests or CI profiles on the plan's own changes
- editing prose, documentation, or wording
- ordinary coding with dependencies the repository already declares
- a final or verification phase that exercises what the plan itself produced
- a later phase that only uses content an earlier phase installed, unless that phase's own tasks run third-party programs

Ask the question per phase, from that phase's own tasks. A field on every phase teaches readers to skip it, so `unknown` is never a default for later phases.

## Field

One line under the phase's effort fields:

```markdown
**Execution isolation**: <grade>; reach: credentials <which or none>, deploy <yes or no>, network <what>, write scope <where>
```

- **Grade:** the isolation-tier result from `[[agent-execution-isolation]]`: `pass`, `weak`, or `fail` (a host process).
- **Reach:** what the agent can touch while the phase runs, not what the task intends to touch.
- **Accepted risk:** when the phase runs below the minimum grade on purpose, append `; accepted risk on this host (<who>, <date>)`. Only the user can accept it; a planner never writes this on their behalf.
- **Unknown:** when the planner cannot tell whether a trigger applies, write `unknown - <reason>`. It is raised at run start.

If `agent-execution-isolation` is not available, name it as missing, write the reach, and mark the grade `uncovered`. Do not improvise the grades.

## Minimum Grade

| Trigger | Minimum grade |
|---|---|
| Runs third-party code | `pass` |
| Installs third-party content | `weak`, together with the pre-install scan for agent content |
| Untrusted external input with outside write or network access | `pass` |

A phase that meets two triggers takes the stricter grade. A record below the minimum with no accepted risk is raised at run start, even when the record is otherwise complete.

## Plans Written Before the Field

A plan whose `**Created**` date is before 2026-12-07 and that has the field in no phase predates it (Nexus-Hub v4.17.3). For such a plan only triggers 2 and 3 apply: raise a phase when one of its tasks names a third-party install or untrusted external input. **Running third-party code without installing it (trigger 1) does not raise an older plan's phase**, and downloaded code is not "untrusted input" for this rule. A newer plan, or one with no date, gets the full check.

## Examples

Runs third-party code:

```markdown
**Execution isolation**: pass (per-session container); reach: credentials none, deploy no, network off after download, write scope the container's work folder
```

Installs a third-party skill:

```markdown
**Execution isolation**: weak; reach: credentials the operator's git token, deploy no, network the skill's source host, write scope the project's skill folder
```

Installs a third-party package on the host, with the user's acceptance:

```markdown
**Execution isolation**: fail (host process); reach: credentials the operator's environment, deploy no, network the package registry, write scope the repository; accepted risk on this host (project owner, 2027-01-12)
```

Ordinary coding phase that runs the repository's tests: no field.

Older plan with no field: a task that says "install the chart plugin" is raised; a task that says "fetch the sizing script and run it once" is not.
