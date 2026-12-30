# Decision: A process-ownership guard blocks kills selected by name or port

Status: implemented - `process-ownership-guard` blocks commands that kill by process name or by a PID looked up from a name or port, and allows a literal or session-owned PID.

## Problem

An agent freeing a busy dev-server port could run `pkill node`, `taskkill /IM node.exe`, or `kill -9 $(lsof -ti:PORT)` and end another session's process, losing its unsaved work. Nothing in the catalog said which processes an agent may stop, and no hook checked.

## Decision

`catalog/rules/process/dev-server-safety.md` states four constraints: pin the port, reuse a healthy server this project owns, terminate only a PID this session started or positively established, and stop on ambiguity. Ownership evidence is portable (a registry entry, a health endpoint, the listener's command line), never another process's working directory, which Windows does not expose.

`catalog/hooks/process-ownership-guard.{sh,ps1}` backs constraint three under the `Bash|PowerShell` matcher. It blocks name-based kills, the laundered forms that resolve a name or port into a PID, and kills of a process group or of every process (`kill 0`, `kill -9 -1`, `pkill -P 1`). A variable is judged by its latest assignment. It ignores text that is only written or mentioned: heredoc and here-string bodies warn and allow, and a quoted argument with spaces is ignored unless a shell runs it. It follows the host-mode contract (warns and allows under `bypassPermissions`).

It reads the command once (`awk` in the shell guard, .NET in the PowerShell sibling). It blocks as "could not be checked in time" when the runnable part is over 50000 characters, when quote matching passes over more than 1000000 characters, or when quotes and parentheses nest past a fixed depth, with the same limits in both. The first quote that never closes ends the matching, and the rest is read as runnable text.

It is defense-in-depth, not a boundary: it matches a raw command string.

## Alternatives considered

**A session ledger of started PIDs, allowing only those.** Rejected. The hook sees the command, not the PIDs it produced, so the ledger would be incomplete and would block legitimate stops.

**Name-based patterns only.** Rejected. An agent told not to kill by name reaches for a port lookup next.

**Block inside written file content too.** Rejected. The rule file that documents the patterns could then not be edited, the false positive `git-guardrails` already recorded once.

**A wall-clock time budget in the shell guard.** Rejected. A watchdog costs a second process on every call and answers differently on a busy machine. Counted limits (size, scanned characters, depth) bound the time and give the same answer in both implementations. The PowerShell sibling also stops pattern matching after 4 seconds in total.

**A real shell parser.** Rejected. Two parsers in two implementations would cost more than the accidents they would additionally catch.

**An approve-once flow like the git guard's.** Rejected for now. A blocked command can be run by the user in their own terminal; adding a grant path widens the change to the approval-capture hook.

## Consequences

- Claude Code gets the guard from `catalog/hooks/settings.json`; adapters that derive their hooks from that file inherit it. The Cursor, Devin Desktop (Windsurf), and Antigravity adapters list their hooks by hand and do not run it.
- A rare legitimate command that looks up a PID and kills a variable in one line is blocked; splitting it into a lookup and a literal kill passes.
- Not read: a script file, an alias, a command name held in a variable (`x=pkill; $x node`), `powershell -EncodedCommand`, and inline code in another language (`python -c "import os; os.system('pkill node')"`, `node -e "process.kill(1234)"`).
