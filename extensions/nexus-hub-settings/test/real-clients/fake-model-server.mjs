// Fake model server for the Nexus-Hub real-client rig. No network, no real model.
// Anthropic Messages (SSE) for Claude Code and OpenAI Responses (SSE) for Codex.
// Every request is appended to <log dir>/requests.jsonl.
// A user message containing RUNTOOL makes the model answer with a shell tool call (echo hi).
import http from "node:http";
import fs from "node:fs";
import path from "node:path";

const port = Number(process.env.FAKE_PORT || 8799);
const logDir = process.env.FAKE_LOG_DIR || path.resolve("logs");
fs.mkdirSync(logDir, { recursive: true });
const logFile = path.join(logDir, "requests.jsonl");
let seq = 0;

function log(entry) { fs.appendFileSync(logFile, JSON.stringify({ t: new Date().toISOString(), ...entry }) + "\n"); }
function sse(res, event, data) { res.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`); }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function lastUserText(messages) {
  const m = [...(messages || [])].reverse().find((x) => x.role === "user");
  if (!m) { return { text: "", toolResult: false }; }
  if (typeof m.content === "string") { return { text: m.content, toolResult: false }; }
  const parts = Array.isArray(m.content) ? m.content : [];
  return { text: parts.map((p) => p.text || "").join(" "), toolResult: parts.some((p) => p.type === "tool_result") };
}

async function anthropic(req, res, body) {
  const info = lastUserText(body.messages);
  const id = `msg_fake${++seq}`;
  res.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache" });
  sse(res, "message_start", { type: "message_start", message: { id, type: "message", role: "assistant", model: body.model, content: [], stop_reason: null, stop_sequence: null, usage: { input_tokens: 10, output_tokens: 1 } } });
  const toolMatch = /RUNTOOL:\s*([^\n]+)/.exec(info.text);
  // `info.text` holds the text blocks only, so a RUNTOOL in it is a new request even when the same user message also carries a tool_result (a declined or interrupted earlier call).
  const wantTool = !!toolMatch && Array.isArray(body.tools) && body.tools.some((t) => t.name === "Bash");
  if (wantTool) {
    sse(res, "content_block_start", { type: "content_block_start", index: 0, content_block: { type: "tool_use", id: `toolu_fake${seq}`, name: "Bash", input: {} } });
    sse(res, "content_block_delta", { type: "content_block_delta", index: 0, delta: { type: "input_json_delta", partial_json: JSON.stringify({ command: toolMatch[1].trim(), description: "Rig command" }) } });
    sse(res, "content_block_stop", { type: "content_block_stop", index: 0 });
    sse(res, "message_delta", { type: "message_delta", delta: { stop_reason: "tool_use", stop_sequence: null }, usage: { output_tokens: 20 } });
  } else {
    const text = info.toolResult ? "FAKE: the tool finished." : `FAKE reply ${seq}`;
    sse(res, "content_block_start", { type: "content_block_start", index: 0, content_block: { type: "text", text: "" } });
    sse(res, "content_block_delta", { type: "content_block_delta", index: 0, delta: { type: "text_delta", text } });
    sse(res, "content_block_stop", { type: "content_block_stop", index: 0 });
    sse(res, "message_delta", { type: "message_delta", delta: { stop_reason: "end_turn", stop_sequence: null }, usage: { output_tokens: 5 } });
  }
  sse(res, "message_stop", { type: "message_stop" });
  res.end();
}

const OUTPUT_TYPE = /function_call_output|custom_tool_call_output|local_shell_call_output/;
const userText = (i) => (i.content || []).map((c) => c.text || "").join(" ");

/** The last user message that asks for a tool, and whether a tool output already follows it. */
function lastResponsesInput(input) {
  const items = Array.isArray(input) ? input : [];
  const asked = items.map((i, n) => ({ i, n })).filter(({ i }) => i.type === "message" && i.role === "user" && /RUNTOOL(-ESCALATE)?:/.test(userText(i))).pop();
  const answered = asked ? items.slice(asked.n + 1).some((i) => OUTPUT_TYPE.test(i.type || "")) : false;
  const isOutput = OUTPUT_TYPE.test((items[items.length - 1] || {}).type || "");
  return { isOutput, answered, latestUser: asked ? userText(asked.i) : "" };
}

/** Every tool the request offers, in either shape: a flat tools array or an additional_tools input item. */
function offeredTools(body) {
  const flat = Array.isArray(body.tools) ? body.tools : [];
  const nested = (body.input || []).filter((i) => i.type === "additional_tools").flatMap((i) => i.tools || []).flatMap((t) => (t.type === "namespace" ? t.tools || [] : [t]));
  return [...flat, ...nested];
}

async function responses(req, res, body) {
  const info = lastResponsesInput(body.input);
  const rid = `resp_fake${++seq}`;
  const tools = offeredTools(body);
  const shell = tools.find((t) => t.type === "function" && /^(shell_command|shell|exec_command)$/.test(t.name));
  const custom = tools.find((t) => t.type === "custom" && t.name === "exec");
  const toolMatch = /RUNTOOL(-ESCALATE)?:\s*([^\n]+)/.exec(info.latestUser);
  const toolCommand = toolMatch ? toolMatch[2].trim() : "echo hi";
  // RUNTOOL-ESCALATE asks for a run outside the sandbox, which a Codex session in an asking mode must put to the person.
  const escalate = toolMatch && toolMatch[1] ? { sandbox_permissions: "require_escalated", justification: "rig approval check" } : {};
  const wantTool = !!toolMatch && !info.answered && !!(shell || custom);
  res.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache" });
  const base = { id: rid, object: "response", status: "in_progress", model: body.model };
  sse(res, "response.created", { type: "response.created", response: base });
  if (wantTool && custom) {
    const input = `text(await tools.exec_command(${JSON.stringify({ cmd: toolCommand, ...escalate })}));`;
    const item = { type: "custom_tool_call", id: `ctc_fake${seq}`, call_id: `call_fake${seq}`, name: "exec", input };
    sse(res, "response.output_item.added", { type: "response.output_item.added", output_index: 0, item: { ...item, input: "" } });
    sse(res, "response.output_item.done", { type: "response.output_item.done", output_index: 0, item });
  } else if (wantTool) {
    const args = { ...(shell.name === "shell" ? { command: ["powershell", "-Command", toolCommand] } : shell.name === "exec_command" ? { cmd: toolCommand } : { command: toolCommand }), ...escalate };
    const item = { type: "function_call", id: `fc_fake${seq}`, call_id: `call_fake${seq}`, name: shell.name, arguments: JSON.stringify(args) };
    sse(res, "response.output_item.added", { type: "response.output_item.added", output_index: 0, item: { ...item, arguments: "" } });
    sse(res, "response.output_item.done", { type: "response.output_item.done", output_index: 0, item });
  } else {
    const text = info.isOutput ? "FAKE: the tool finished." : `FAKE reply ${seq}`;
    const mid = `msg_fake${seq}`;
    sse(res, "response.output_item.added", { type: "response.output_item.added", output_index: 0, item: { type: "message", id: mid, role: "assistant", status: "in_progress", content: [] } });
    sse(res, "response.output_text.delta", { type: "response.output_text.delta", item_id: mid, output_index: 0, content_index: 0, delta: text });
    sse(res, "response.output_item.done", { type: "response.output_item.done", output_index: 0, item: { type: "message", id: mid, role: "assistant", status: "completed", content: [{ type: "output_text", text }] } });
  }
  sse(res, "response.completed", { type: "response.completed", response: { ...base, status: "completed", usage: { input_tokens: 10, input_tokens_details: { cached_tokens: 0 }, output_tokens: 5, output_tokens_details: { reasoning_tokens: 0 }, total_tokens: 15 } } });
  res.end();
}

const server = http.createServer(async (req, res) => {
  const chunks = [];
  for await (const c of req) { chunks.push(c); }
  const raw = Buffer.concat(chunks).toString("utf8");
  let body; try { body = raw ? JSON.parse(raw) : undefined; } catch { body = undefined; }
  const url = req.url || "";
  const headers = Object.fromEntries(Object.entries(req.headers).filter(([k]) => /^(user-agent|anthropic-beta|anthropic-version|x-app|originator|session_id|x-codex|openai-beta|content-type)/i.test(k)));
  log({ method: req.method, url, headers, body });
  try {
    if (req.method === "POST" && /^\/v1\/messages(\?|$)/.test(url)) { return await anthropic(req, res, body || {}); }
    if (req.method === "POST" && /\/responses(\?|$)/.test(url)) { return await responses(req, res, body || {}); }
    if (req.method === "POST" && /count_tokens/.test(url)) { res.writeHead(200, { "content-type": "application/json" }); return res.end(JSON.stringify({ input_tokens: 10 })); }
    if (req.method === "GET" && /\/models(\?|$)/.test(url)) { res.writeHead(200, { "content-type": "application/json" }); return res.end(JSON.stringify({ data: [], models: [], has_more: false })); }
    res.writeHead(200, { "content-type": "application/json" }); res.end("{}");
  } catch (error) { log({ error: String(error) }); try { res.end(); } catch { /* closed */ } }
});
server.listen(port, "127.0.0.1", () => console.log(`fake model server on ${port}, log ${logFile}`));
