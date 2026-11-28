import * as os from "node:os";
import * as path from "node:path";
import * as vscode from "vscode";
import { readRegularFileSync } from "./safeRead";

const HISTORY_INDEX_MAX_BYTES = 8_000_000;
const CONVERSATION_ID = /^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;

/** Titles are untrusted display text: strip control, invisible format and line-separator characters and keep codicon syntax literal. */
export function displayText(value: string, limit: number): string {
  return value.replace(/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/gu, " ").replace(/\s+/g, " ").trim().slice(0, limit).replace(/\$\(/g, "\\$(");
}

/** Only an absolute CODEX_HOME names a supported local profile; a relative value would depend on the working directory. */
export function codexProfile(env: NodeJS.ProcessEnv, home: string): string | undefined {
  const configured = env.CODEX_HOME?.trim();
  if (!configured) { return path.join(home, ".codex"); }
  return path.isAbsolute(configured) ? configured : undefined;
}

/** Local index metadata only; conversation content is opened by Codex itself. */
export function historyEntries(index: string): { id: string; label: string; description: string }[] {
  const entries = new Map<string, { id: string; label: string; description: string }>();
  for (const line of index.split("\n")) {
    try {
      const row = JSON.parse(line);
      if (!CONVERSATION_ID.test(row.id) || typeof row.thread_name !== "string" || typeof row.updated_at !== "string") { continue; }
      entries.set(row.id, { id: row.id, label: displayText(row.thread_name, 160) || "Untitled conversation", description: /^[0-9]{4}-[0-9]{2}-[0-9]{2}/.exec(row.updated_at)?.[0] ?? "" });
    } catch { /* Ignore incomplete or malformed index rows. */ }
  }
  return [...entries.values()].reverse();
}
export async function openCodexHistory(): Promise<void> {
  if (!vscode.workspace.isTrusted || !vscode.extensions.getExtension("openai.chatgpt")) { return; }
  const profile = codexProfile(process.env, os.homedir());
  let entries: ReturnType<typeof historyEntries>;
  try {
    if (!profile) { throw new Error("CODEX_HOME is not an absolute path."); }
    // The index of the intended profile only. A redirected or oversized file is treated as unavailable.
    entries = historyEntries(readRegularFileSync(path.join(profile, "session_index.jsonl"), { maxBytes: HISTORY_INDEX_MAX_BYTES, refuseSymlink: true, refusal: "History index is redirected or too large." }));
  } catch { await vscode.window.showInformationMessage("Codex history is unavailable. Open the Codex sidebar to browse all sessions."); return; }
  const chosen = await vscode.window.showQuickPick(entries, { title: "Codex History: conversations on this computer", placeHolder: "Select a local conversation to open in an editor tab", matchOnDescription: true });
  if (chosen) { await vscode.commands.executeCommand("vscode.openWith", vscode.Uri.from({ scheme: "openai-codex", authority: "route", path: "/local/" + chosen.id }), "chatgpt.conversationEditor", { preview: false }); }
}
