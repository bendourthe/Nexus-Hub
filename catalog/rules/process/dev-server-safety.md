---
title: Dev Server and Process Safety
category: process
priority: high
---

# Dev Server and Process Safety

Rules for starting, reusing, and stopping development servers and other long-running processes. A process an agent does not own can hold another session's unsaved work, so the default is to leave it running.

**Reach:** this file ships with `catalog/rules/`. Claude Code loads it, and Cursor loads it from a workspace install. Gemini, Antigravity, and Nexus-AI receive a copy that their documentation does not show them loading. Codex, GitHub Copilot, and the other platforms do not receive it. The `process-ownership-guard` hook is the mechanical backstop for constraint three, on the platforms that run it.

## Constraint One: Pinned Port

Check the project's port registry before starting a server: the file the project's instructions name, or else `.nexus/ports.json` (keep it out of version control). Then pin an explicit port so a collision fails loudly instead of the server moving to another port.

| Server | How to pin | What a busy port does |
|---|---|---|
| Vite, SvelteKit, Vue with Vite | `vite --port 5173 --strictPort` | `--strictPort` makes it exit |
| Next.js | `next dev -p 3000` | Read the printed URL and confirm the port |
| Astro | `astro dev --port 4321` | It tries the next port; there is no strict flag, so read the printed URL and, if it moved, stop the server you just started and report |
| Uvicorn, FastAPI | `uvicorn app:app --port 8000` | Read the startup output and confirm the port |
| Anything else | the server's own port option | Read the printed URL and confirm the port |

When the registry is absent or malformed, still pin an explicit port and write it down. Never scan for a free port and use it silently.

After starting, record what you started: port, process id, and project path.

```json
[{ "port": 5173, "pid": 12345, "project": "/home/me/app", "command": "vite --port 5173 --strictPort" }]
```

## Constraint Two: Reuse Before Start

Before starting a server, look for a healthy server that already belongs to this project, and reuse it. Treat a server as this project's only on portable evidence. Do not rely on another process's working directory: Windows does not expose it.

| Evidence | Windows | Linux | macOS |
|---|---|---|---|
| A registry entry this session wrote, with a live PID | `Get-Process -Id 12345` | `kill -0 12345` | `kill -0 12345` |
| The server's health or status endpoint reports this project's root | `Invoke-RestMethod http://127.0.0.1:5173/<status path>` | `curl -s http://127.0.0.1:5173/<status path>` | `curl -s http://127.0.0.1:5173/<status path>` |
| The listener's command line contains this project's path | `(Get-NetTCPConnection -LocalPort 5173 -State Listen).OwningProcess`, then `(Get-CimInstance Win32_Process -Filter "ProcessId = 12345").CommandLine` | `ss -ltnp 'sport = :5173'`, then `tr '\0' ' ' < /proc/12345/cmdline` | `lsof -nP -iTCP:5173 -sTCP:LISTEN`, then `ps -o command= -p 12345` |

A server that is unreachable or slow to answer its health check does not match. Leave it running.

## Constraint Three: Owned Processes Only

Never terminate a process selected by name pattern, and never terminate a PID obtained by resolving a name or a port in the same command. Terminate only a PID this session started, or one you have positively established as this project's with the evidence above, and name it literally.

Do not run any of these:

- `pkill <name>`, `killall <name>`
- `taskkill /IM <image>`, `taskkill /F /FI "IMAGENAME eq <image>"`
- `Stop-Process -Name <name>`, `Get-Process <name> | Stop-Process`
- `kill $(pgrep -f <pattern>)`, `kill -9 $(lsof -ti:<port>)`, `fuser -k <port>/tcp`, `npx kill-port <port>`
- `wmic process where "name='<image>'" delete`

These are fine:

- `kill 12345` or `Stop-Process -Id 12345`, after you established that 12345 is yours
- `kill $!` for the child you just started, or `kill %1`
- `kill "$(cat .nexus/server.pid)"` when this session wrote that file

The `process-ownership-guard` hook does not read a script file, an alias, a command name held in a variable, an encoded command, or inline code in another language. The constraint applies there all the same.

## Constraint Four: Stop on Ambiguity

Stop and report when the match is ambiguous or no portable evidence exists. Two servers that both claim the project, a port held by an unidentified process, or a health check that reports another project are all reasons to report and change nothing. Say what holds the port and what you would need to proceed. Never choose one and terminate the other.
