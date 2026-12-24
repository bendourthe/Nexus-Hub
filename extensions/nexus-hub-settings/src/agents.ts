/**
 * The agents this editor can run that Nexus Hub can control, and the options each one takes. A control is drawn only
 * when one of them is present in this editor: an installed command-line tool alone does not count, and neither does
 * the number of connected chats. An editor's own agent is added as another entry with its own list of options.
 */
import type { ApprovalValue } from "./viewModel";

export interface AgentHost {
  hasExtension(id: string): boolean;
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

export function agentOptions(host: AgentHost): AgentOptions {
  const present = PROVIDERS.filter((provider) => provider.isPresent(host));
  return {
    effort: present.some((provider) => provider.effort),
    fast: present.some((provider) => provider.fast),
    approvals: [...new Set(present.flatMap((provider) => provider.approvals))],
  };
}
