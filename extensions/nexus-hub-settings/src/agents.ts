/**
 * The agents this editor can run that Nexus Hub can control, and the options each one takes. A control is drawn only
 * when one of them is present in this editor: an installed command-line tool alone does not count, and neither does
 * the number of connected chats. An editor's own agent is added as another entry with its own list of options.
 */
import type { ApprovalValue } from "./viewModel";

/** An editor with its own built-in agent whose approval mode Nexus Hub can set. */
export type OwnAgent = "cursor" | "antigravity";

export interface AgentHost {
  hasExtension(id: string): boolean;
  /** The editor product name (`vscode.env.appName`). */
  appName?: string;
  /** The modes the engine can write for an editor's own agent; empty when it is not installed or its file is unknown. */
  offers?(editor: OwnAgent): readonly ApprovalValue[];
}

export function ownAgent(appName: string): OwnAgent | null {
  return /antigravity/i.test(appName) ? "antigravity" : /cursor/i.test(appName) ? "cursor" : null;
}

/** The union over the agents that are present. */
export interface AgentOptions {
  effort: boolean;
  fast: boolean;
  approvals: ApprovalValue[];
}

interface AgentProvider extends AgentOptions {
  isPresent(host: AgentHost): boolean;
}

const EXTENSION_AGENT = (extension: string): AgentProvider => ({ isPresent: (host) => host.hasExtension(extension), effort: true, fast: true, approvals: ["manual", "auto", "full-auto"] });

const PROVIDERS: readonly AgentProvider[] = [EXTENSION_AGENT("anthropic.claude-code"), EXTENSION_AGENT("openai.chatgpt")];

/** An editor's own agent counts only inside that editor. Its modes come from the engine; it has no effort or Fast. */
function ownProvider(host: AgentHost): AgentProvider[] {
  const editor = ownAgent(host.appName ?? "");
  const approvals = editor ? [...(host.offers?.(editor) ?? [])] : [];
  return approvals.length ? [{ isPresent: () => true, effort: false, fast: false, approvals }] : [];
}

export function agentOptions(host: AgentHost): AgentOptions {
  const present = [...PROVIDERS.filter((provider) => provider.isPresent(host)), ...ownProvider(host)];
  return {
    effort: present.some((provider) => provider.effort),
    fast: present.some((provider) => provider.fast),
    approvals: [...new Set(present.flatMap((provider) => provider.approvals))],
  };
}
