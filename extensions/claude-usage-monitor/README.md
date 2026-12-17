# Claude Usage Monitor

A VS Code extension that monitors your Claude Code (Anthropic) usage limits, displays them in the status bar with a rich SVG tooltip, and provides a full dashboard with model and effort recommendations.

> Looking to monitor Codex (ChatGPT / OpenAI) usage? That lives in the separate **Codex Usage Monitor** extension (`nexus-hub.codex-usage-monitor`). This extension is Claude-only.

## Features

- **Auto-fetch**: Reads your Claude Code local OAuth token and fetches usage from your own Anthropic account
- **Status bar**: Shows session and weekly usage percentages with the Claude icon
- **SVG tooltip**: Hover for theme-aware progress bars showing per-metric breakdown with reset timers
- **Dashboard panel**: Click for a full usage dashboard with model recommendations and optimization tips
- **Fail-soft**: When credentials are missing or the endpoint is unavailable, shows cached data rather than erroring
- **Auto-refresh**: Configurable interval (default 10 min) to keep data current
- **Refresh feedback**: A manual refresh (dashboard button or the Refresh command) always reports its outcome, including "the usage service asked to wait" when rate limited. Each fetch outcome (time, manual or auto, status, duration; never tokens or response bodies) is logged to the "Claude Usage" output channel (0.10.2)
- **One fetch for all windows**: Windows of the same VS Code profile share one usage fetch through a small file in the extension's global storage (usage numbers only, never the token). A window that finds a fresh result uses it instead of calling the service, a rate limit seen by one window pauses the others, and the other windows update when the shared file changes. The output channel logs `shared` and `skipped: backoff` (0.10.3)

## Setup

1. Open a terminal in this directory:
   ```powershell
   cd extensions/claude-usage-monitor
   ```

2. Install dependencies:
   ```powershell
   npm install
   ```

3. Compile:
   ```powershell
   npm run compile
   ```

4. Install locally (one of these methods):

   **Option A: VSIX package**
   ```powershell
   npm run package
   ```
   Then in VS Code: Extensions sidebar > "..." menu > "Install from VSIX" > select the generated `.vsix` file.

   **Option B: Development mode**
   Open this folder in VS Code, press `F5` to launch the Extension Development Host.

## Usage

### Status Bar

Once activated, a status bar item appears on the right side showing your current usage:

```
$(claude-icon) Claude Usage: 12% (current) 5% (week)
```

- The extension auto-fetches usage data on startup using your Claude OAuth credentials
- **Hover** for a detailed SVG tooltip with progress bars for the Current Session, Weekly (All Models), and any model-scoped weekly limit your plan reports, each with its reset timer
- **Click** to open the full usage dashboard panel

The status bar background changes color based on urgency:

- No highlight: Healthy (0-50%)
- Yellow: Moderate (51-75%)
- Red: High/Critical (76-100%)

### Commands

Open the Command Palette (`Ctrl+Shift+P`) and search:

| Command | Description |
|---|---|
| `Claude Usage: Dashboard` | Open the full usage dashboard panel |
| `Claude Usage: Refresh` | Fetch latest usage data from the API |
| `Claude Usage: Recommend Model` | View recommendation and tips |
| `Claude Usage: Clear Data` | Reset all stored usage data |
| `Claude Usage: Settings` | Open the thresholds and colors settings panel |
| `Claude Usage: Save Raw Usage Response` | Save one redacted copy of the usage response under the extension's global storage (opt-in; see below) |

### Settings

Open Settings (`Ctrl+,`) and search "Claude Usage":

| Setting | Default | Description |
|---|---|---|
| `claudeUsage.autoFetch` | `true` | Auto-fetch usage data on startup and at intervals |
| `claudeUsage.refreshInterval` | `10` | Minutes between automatic usage data refreshes (1-120) |
| `claudeUsage.showInStatusBar` | `true` | Show/hide the status bar item |
| `claudeUsage.thresholds.*` | `50` / `75` / `95` | Moderate / High / Critical urgency thresholds |
| `claudeUsage.thresholdMetric` | `highest` | Which metric the thresholds evaluate against: highest session/all-models weekly, session, all-models weekly, or opt-in model-scoped weekly. If the scoped limit is absent, scoped selection raises no threshold alert. |

The thresholds and colors are application-scoped: they are read from your user settings only, so a workspace's `.vscode/settings.json` cannot change them. `refreshInterval` is clamped to 1-120 minutes.

## How It Works

### Auto-Fetch

The extension reads the OAuth access token written by Claude Code and calls the usage API. The token location is platform-dependent:

- **Windows / Linux**: `~/.claude/.credentials.json`
- **macOS**: the login Keychain (generic password, service `Claude Code-credentials`), read via the `security` CLI. macOS Claude Code does not write the JSON file, so the Keychain is the only source there.

The request:

```
GET https://api.anthropic.com/api/oauth/usage
Authorization: Bearer {token}
anthropic-beta: oauth-2025-04-20
```

The API returns a self-describing `limits` array plus the older flat fields. Each `limits` entry carries a `kind` (`session`, `weekly_all`, or `weekly_scoped`), a `percent` (0-100), a `resets_at` (ISO 8601 timestamp), and — for a `weekly_scoped` entry — a `scope.model.display_name` naming the model the limit applies to. The extension reads that array when present and falls back to the flat `five_hour` (session), `seven_day` (weekly all-models), and `extra_usage` fields when it is absent.

The scoped weekly bar is labeled from `display_name` rather than from a hardcoded model name, and the flat sibling keys that carry the same numbers are rotating internal codenames, so they are deliberately not read.

The credential is read-only. The extension never refreshes the token and never writes to `~/.claude/.credentials.json` or the macOS Keychain, because Claude Code's refresh token is single-use and a refresh from another program can sign you out of Claude Code. When the access token has expired, the extension sends no request, reports `waiting for Claude Code`, keeps showing cached data, and reads the credential again at the next poll. Claude Code renews the token itself the next time it runs.

If credentials are missing, the extension falls back gracefully to cached data.

### Model Recommendations

The extension classifies your usage into four levels:

| Usage % | Level | Action |
|---|---|---|
| 0-50% | Low | Continue current model freely |
| 51-75% | Moderate | Reduce Effort to High or Medium (no model swap yet) |
| 76-95% | High | Switch to Sonnet if on Opus, and reduce Effort to High or Medium |
| 95-100% | Critical | Switch to Haiku and set Effort to Low to avoid hitting your limit |

The thresholds (50 / 75 / 95) and the per-bucket guidance can be customized in `Claude Usage: Settings`. Notifications auto-dismiss after `claudeUsage.notificationTimeoutSeconds` (default 12 seconds) so they never stack while VS Code is in the background.

Based on your current model and usage level, the dashboard also shows model-specific guidance:

- **Opus users at high usage**: Switch to Sonnet for routine tasks
- **Sonnet users at high usage**: Switch to Haiku for simple tasks
- **Session near capacity**: Wait for the session reset (typically a few minutes)

### Usage-limit resets

The claude.ai usage page can list a one-time limit reset with its expiry date. The dashboard has a **Limit Resets** row in the same place as the Codex monitor's, but it reads "Not reported by the Claude usage API", because the usage response this monitor reads (`api.anthropic.com/api/oauth/usage`) carries no reset count: captures on 2026-10-01 and 2026-10-19 had no reset field. The monitor never claims a reset is available or absent, and never infers one from percentages or dates. The row's **Open reset page** button opens the claude.ai usage page, which shows any reset you hold; the monitor never uses a reset itself.

### Save Raw Usage Response

`Claude Usage: Save Raw Usage Response` sends the same requests as a refresh and writes `raw-usage-response.json` under the extension's VS Code global storage. Keys, numbers, booleans, dates, and short lowercase words such as a plan type are kept; every other string, any value under an id-, name-, email-, account-, or secret-shaped key (in snake_case or camelCase), and any key that itself looks like an id or an email are replaced with placeholders. Nothing is uploaded. It runs only when you invoke it, and it is how a maintainer can check whether the response starts reporting resets.

## Data Storage

Usage data is stored in VS Code's `globalState` (persists across sessions, local to your machine). The only external call is to the Anthropic usage API to fetch your own usage data; the OAuth token is read locally and never transmitted anywhere except back to your own account. Use `Claude Usage: Clear Data` to remove all stored data.

## Effort Level - Current State & Roadmap

The Claude Code effort level (`xhigh` / `high` / `max` / `medium` / `low`) is a separate configuration surface owned by the Claude Code harness (`~/.claude/settings.json`), not by this extension. As of v0.9.7, this extension **does not** read, display, or manage the effort level.

### Where the effort level is configured today

- Default source: [configs/platform-defaults.json](../../configs/platform-defaults.json) - the single place the shipped `effortLevel` (currently `high`) and its matching `env.CLAUDE_CODE_EFFORT_LEVEL` are declared
- Harness template: [catalog/hooks/settings.json](../../catalog/hooks/settings.json) - **generated** from that source; do not hand-edit its core keys
- User override: `~/.claude/settings.json` (written by the installer on first run; edit directly or via the `/model` slash command in a Claude Code session)
- Decision guidance: [prompt-engineering/SKILL.md - Effort-Level Strategy](../../catalog/skills/ai-development/prompt-engineering/SKILL.md#effort-level-strategy)
- Setting reference: [guides/reference/CLAUDE_CODE_SETTINGS_REFERENCE.md - Effort Levels](../../guides/reference/CLAUDE_CODE_SETTINGS_REFERENCE.md)

### Why this extension does not yet surface the effort level

Two concrete blockers were hit in prior attempts:

1. **Cannot read the current effort level reliably.** The Claude Code process does not expose the currently-active effort level through a stable API, file watch, or IPC channel that a VS Code extension can observe. Reading `~/.claude/settings.json` directly returns the configured value but not the value Claude Code has loaded into the current session (they can differ after a `/model` command or mid-session override).
2. **Edits to `~/.claude/settings.json` do not propagate live** to a running Claude Code session. Claude Code reads the file on session start; mid-session edits have no effect. An auto-switching implementation that writes to the file would change the next session's default but not the current session.

Until both blockers are resolved, surfacing the effort level in this extension would be misleading - operators would see a value that may not match what Claude Code is actually using, and an "auto-switch" that writes to `settings.json` would produce no visible change until the next session.

### Intended future behavior (roadmap, not yet implemented)

Target design if the read/live-update blockers are resolved in a future Claude Code release:

- **Display** the current effort level in the status bar tooltip and dashboard.
- **Auto-band switching** based on current usage percentage (opt-in; starts above the installed `high` default when usage is low, holds the default in the next band, then reduces as usage rises):

  | Usage % | Effort Level |
  |---------|--------------|
  | 0-50%   | `xhigh`      |
  | 51-75%  | `high`       |
  | 76-95%  | `medium`     |
  | 96-100% | `low`        |

  Note: the bands range from above the installed Nexus-Hub default of `high`, through that default, and then below it. Spend the headroom on deeper reasoning while usage is plentiful, then step down as the budget tightens. The feature is opt-in so operators who pin a single tier across the board are never surprised by an automatic change.

- **Manual override** via a settings-panel control and a Command Palette entry.
- **Opt-in only** - auto-switching is off by default; operators enable it explicitly.

This section will be updated when the upstream blockers have a known path forward.

## Usage Alerts

Usage warning panels dismiss automatically after 10 seconds. Nexus Hub Settings has a prominent All usage alerts switch and separate Claude Code, Codex, GitHub Copilot, Cursor, and Gemini / Antigravity switches. The master switches every provider together; a mixed state indicates that only some providers are enabled. Individual choices are shared across local editors in `~/.nexus-hub/usage-alerts.json` and default to enabled. Turning an alert off closes its current warning and suppresses future usage warnings, including fallback urgency notifications. Usage polling, taskbar colors, connection errors and explicit command results remain available.
