import { describe, expect, it } from "vitest";
import { agentOptions } from "../src/agents";

const installed = (...ids: string[]) => ({ hasExtension: (id: string) => ids.includes(id) });
const EVERYTHING = { effort: true, fast: true, approvals: ["manual", "auto", "full-auto"] };

describe("agents the panel can control in this editor", () => {
  it.each(["anthropic.claude-code", "openai.chatgpt"])("offers effort, Fast and approval when %s is installed", (id) => {
    expect(agentOptions(installed(id))).toEqual(EVERYTHING);
    expect(agentOptions(installed("anthropic.claude-code", "openai.chatgpt"))).toEqual(EVERYTHING);
  });
  it("offers nothing without an agent extension, whatever else is installed", () => {
    expect(agentOptions(installed("ms-python.python"))).toEqual({ effort: false, fast: false, approvals: [] });
  });
});
