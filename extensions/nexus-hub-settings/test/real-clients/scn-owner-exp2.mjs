// Experiment: what does the editor's own "Developer: Reload Webviews" do to the chats and to the new-chat labels?
// Evidence only. Steps: a conversation and an unsent draft in each vendor tab, the panel changes effort, the webviews reload;
// then read the conversation, the draft and the labels of a new chat.
import { sleep, readRequests, check, screenshot } from "./lib.mjs";
import { palette, frames } from "./drive.mjs";
import { realClick } from "./panel.mjs";
import { claudeUi, codexUi } from "./owner-lib.mjs";
import { ownerSetup } from "./scn-owner.mjs";
import { ownerCleanPrepare } from "./scn-owner-clean.mjs";
export const ownerExp2Prepare = (out) => ownerCleanPrepare(out);

export async function ownerExp2Scenario(page, out) {
  const ctx = await ownerSetup(page, out, "exp2", {});
  const log = (k, v) => { out[`exp2.${k}`] = v; console.log("[exp2]", k, JSON.stringify(v).slice(0, 700)); };
  const showPanel = () => palette(page, "Nexus Hub: Open Settings", 1500);
  const click = async (sel) => { const f = (await frames(page)).nexus; if (!(await realClick(page, f, sel))) { throw new Error(`no control ${sel}`); } };
  await palette(page, "Codex: Open Codex Sidebar", 5000);
  // Baseline labels of the existing "new chat" surfaces.
  await showPanel(); await click('button[data-setting="effort"][data-value="medium"]'); await sleep(5000);
  const newSession = async () => { await palette(page, "Claude Code: New Session", 4500); await sleep(1500); const all = (await frames(page)).claude; return all; };
  const sideLabels = async () => {
    const claudeFrames = await newSession();
    const claude = []; for (const f of claudeFrames) { claude.push({ effort: (await claudeUi(f)).effort, text: (await f.evaluate(() => document.body.innerText.slice(0, 60).replace(/\s+/g, " "))) }); }
    await palette(page, "Codex: New Chat in ChatGPT Sidebar", 4500); await sleep(2000);
    const codex = []; for (const f of (await frames(page)).codex) { codex.push({ effort: (await codexUi(f)).effortAttr, text: (await f.evaluate(() => document.body.innerText.slice(0, 60).replace(/\s+/g, " "))) }); }
    return { claude, codex };
  };
  log("baseline", await sideLabels());
  // Unsent drafts in the two open tabs.
  const type = async (frame, selector, text) => { const box = frame.locator(selector).first(); await box.click(); await page.keyboard.type(text); };
  await type(ctx.claude, '[role=textbox][aria-label="Message input"]', "DRAFT-CLAUDE-UNSENT");
  await type(ctx.codex, "[role=textbox]", "DRAFT-CODEX-UNSENT");
  const draftsBefore = { claude: await ctx.claude.evaluate(() => document.querySelector('[role=textbox]')?.innerText), codex: await ctx.codex.evaluate(() => document.querySelector('[role=textbox]')?.innerText) };
  log("draftsBefore", draftsBefore);
  await showPanel(); await click('button[data-setting="effort"][data-value="xhigh"]'); await sleep(5000);
  log("staleAfterChange", await sideLabels());
  await screenshot(page, "exp2-before-reload");
  await palette(page, "Developer: Reload Webviews", 12000);
  const all = await frames(page);
  const texts = async (list) => { const rows = []; for (const f of list) { rows.push(await f.evaluate(() => ({ body: document.body.innerText.replace(/\s+/g, " ").slice(0, 200), draft: document.querySelector("[role=textbox]")?.innerText ?? null }))); } return rows; };
  log("afterReload.claudeFrames", await texts(all.claude));
  log("afterReload.codexFrames", await texts(all.codex));
  log("afterReload.nexus", !!all.nexus);
  await screenshot(page, "exp2-after-reload");
  log("labelsAfterReload", await sideLabels());
  await screenshot(page, "exp2-labels-after-reload");
  check(out, "exp2.completed", true);
}
