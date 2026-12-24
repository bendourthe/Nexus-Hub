// The owner's setup (Codex's own saved mode is "Full access", a used Codex tab open): after effort and Fast change in the
// panel, the Nexus way to open Codex ("Nexus Hub: New Codex Agent", and once the title button) gives a NEW tab that shows
// the new effort and Fast before any message. Two vendor limits are recorded as LIMIT rows, never as passes: a blank Codex
// view that was already open keeps its old labels, and a new tab's mode chip shows Codex's own saved pick. In both, the
// first request must carry the panel's effort and may never be looser than the chip.
import { sleep, check, limit, screenshot, readRequests } from "./lib.mjs";
import { palette, frames, sendCodex } from "./drive.mjs";
import { realClick } from "./panel.mjs";
import { codexUi, openCodexModelMenu, codexFastMenu, dismissCodexTour } from "./owner-lib.mjs";
import { settingsTraffic } from "./tapread.mjs";
import { ownerSetup } from "./scn-owner.mjs";

const CHIP_RANK = [[/^Ask for approval$/, 0], [/^Approve for me$/, 1], [/^Full access$/, 2]];
const chipRank = (chip) => CHIP_RANK.find(([p]) => p.test(chip ?? ""))?.[1] ?? null;
const requestRank = (turn) => turn.approvalPolicy === "never" || /danger/i.test(JSON.stringify(turn.sandboxPolicy ?? turn.permissions ?? "")) ? 2
  : /auto|guardian/i.test(String(turn.approvalsReviewer ?? "")) ? 1 : 0;

export async function ownerNewTabScenario(page, out) {
  const ctx = await ownerSetup(page, out, "newtab", { quick: true });
  const log = (k, v) => { out[`newtab.${k}`] = v; console.log("[newtab]", k, JSON.stringify(v).slice(0, 900)); };
  const ck = (name, ok, detail) => check(out, `newtab.${name}`, ok, detail);
  const { nexus } = ctx;

  const panel = async (selector) => {
    await palette(page, "Nexus Hub: Open Settings", 1500);
    if (!(await realClick(page, nexus, selector))) { throw new Error(`no control ${selector}`); }
    await sleep(2000);
    if (await nexus.locator(".confirm-dialog button.confirm-primary").count()) { await realClick(page, nexus, ".confirm-dialog button.confirm-primary"); }
    await sleep(6000);
  };
  const fastInPanel = () => nexus.locator('button[data-setting="fast"]').first().getAttribute("aria-checked");
  const editorTabs = () => page.locator(".tabs-container .tab").count();
  /** Press a Nexus way of opening Codex and return the webview that did not exist before, or null. */
  const openNew = async (how) => {
    const before = (await frames(page)).codex, tabs = await editorTabs();
    let pressed = how;
    if (how === "titleButton") {
      // The button sits in the editor title bar, so an editor must be open and focused.
      await page.locator(".tabs-container .tab").first().click().catch(() => undefined); await sleep(800);
      const button = page.locator('.editor-actions a[aria-label*="Codex" i]').filter({ hasNot: page.locator(".codicon-history") });
      const labels = await button.evaluateAll((all) => all.map((a) => a.getAttribute("aria-label")));
      const index = labels.findIndex((l) => /^Open Codex/i.test(l ?? ""));
      pressed = index < 0 ? { missing: labels } : labels[index];
      if (index >= 0) { await button.nth(index).click(); await sleep(6000); }
    } else { await palette(page, "Nexus Hub: New Codex Agent", 6000); }
    const end = Date.now() + 30000;
    let fresh = null;
    do { fresh = (await frames(page)).codex.find((f) => !before.includes(f)) ?? null; if (!fresh) { await sleep(800); } } while (!fresh && Date.now() < end);
    if (fresh) { await dismissCodexTour(fresh); await sleep(2500); }
    return { fresh, pressed, tabsBefore: tabs, tabsAfter: await editorTabs() };
  };
  const labels = async (frame) => {
    const ui = await codexUi(frame);
    let fast = null;
    try { await openCodexModelMenu(frame); fast = await codexFastMenu(frame); } catch (error) { fast = { error: String(error).split("\n")[0] }; }
    // Focus and pointer are left on the model button, whose tooltip would cover the composer: take both away.
    await page.keyboard.press("Escape"); await sleep(300);
    await frame.evaluate(() => document.activeElement?.blur()); await page.mouse.move(2, 2); await sleep(900);
    return { effort: ui.effortAttr ?? ui.model, fast: fast?.checked === "true" ? "on" : fast?.checked === "false" ? "off" : fast, chip: ui.permission };
  };
  const firstTurn = async (frame, text) => {
    const at = Date.now(), seen = readRequests().length;
    await sendCodex(frame, text); await sleep(12000);
    const turns = settingsTraffic(at, /^(thread\/(start|settings\/update)|turn\/start)$/);
    // Codex also starts a short title thread of its own with no effort; the person's turn carries one.
    // What the model is asked for is judged by the request body; the person's turn is the one not on the title model.
    const body = readRequests().slice(seen).find((r) => /responses/.test(r.url) && r.body && r.body.model !== "gpt-6-luna")?.body ?? null;
    return { turn: turns.filter((x) => x.method === "turn/start" && x.effort).at(-1) ?? null, request: body ? { effort: body.reasoning?.effort ?? null, serviceTier: body.service_tier ?? null } : null, turns };
  };
  /** The request of a chat against the panel's effort and Fast and against what its chip says. */
  const carries = (tag, { turn, request }, chip, effort, fast) => {
    ck(`${tag}.request.effort`, request?.effort === effort, { sent: request?.effort ?? null, wanted: effort });
    ck(`${tag}.request.fast`, !!request && (request.serviceTier === "priority") === (fast === "on"), { serviceTier: request?.serviceTier ?? null, wanted: fast });
    ck(`${tag}.request.notLooserThanChip`, !!turn && chipRank(chip) !== null && requestRank(turn) <= chipRank(chip), { chip, approvalPolicy: turn?.approvalPolicy, sandbox: turn?.sandboxPolicy ?? turn?.permissions, reviewer: turn?.approvalsReviewer });
  };

  // Codex's own saved mode is full access: two picks, so the second is a real change that Codex stores.
  const pick = async (frame, label) => {
    await frame.locator('button[aria-label="Change permissions"]').first().click({ timeout: 8000 }); await sleep(900);
    await frame.locator("[role=menuitem]").filter({ hasText: new RegExp(`^${label}`) }).first().click({ timeout: 8000 }); await sleep(1500);
    const confirm = frame.locator("button").filter({ hasText: /Confirm/ }).first();
    if (await confirm.count()) { await confirm.click({ timeout: 5000 }); }
    await sleep(2500);
  };
  await pick(ctx.codex, "Ask for approval");
  await pick(ctx.codex, "Full access");

  const beforeBlank = (await frames(page)).codex;
  await palette(page, "Codex: New Chat in ChatGPT Sidebar", 8000);
  const blank = (await frames(page)).codex.find((f) => !beforeBlank.includes(f)) ?? null;
  ck("blankView.opened", !!blank, "a side-bar view with no message, open before any change");
  if (blank) { await dismissCodexTour(blank); await sleep(2000); }
  const blankBefore = blank ? await labels(blank) : null;
  log("blankView.before", blankBefore);

  await panel('button[data-setting="approvals"][data-value="manual"]');
  let effort = null, fast = null;
  for (const [index, level] of ["low", "high", "medium"].entries()) {
    await panel(`button[data-setting="effort"][data-value="${level}"]`);
    const wantedFast = index % 2 === 0 ? "on" : "off";
    if ((await fastInPanel()) !== String(wantedFast === "on")) { await panel('button[data-setting="fast"]'); }
    effort = level; fast = wantedFast;
    const tag = `${level}-fast-${fast}`;
    ck(`${tag}.panelFast`, (await fastInPanel()) === String(fast === "on"), await fastInPanel());
    const opened = await openNew("command");
    log(`${tag}.opened`, { pressed: opened.pressed, tabsBefore: opened.tabsBefore, tabsAfter: opened.tabsAfter });
    ck(`${tag}.newTab`, !!opened.fresh && opened.tabsAfter === opened.tabsBefore + 1, { newView: !!opened.fresh, tabsBefore: opened.tabsBefore, tabsAfter: opened.tabsAfter });
    if (!opened.fresh) { continue; }
    const seen = await labels(opened.fresh);
    log(`${tag}.labels`, seen);
    await screenshot(page, `newtab-${tag}`);
    ck(`${tag}.shows.effort`, new RegExp(level === "low" ? "low|light" : level, "i").test(seen.effort ?? ""), seen);
    ck(`${tag}.shows.fast`, seen.fast === fast, { shows: seen.fast, wanted: fast });
    limit(out, `newtab.${tag}.chip`, !/^Ask for approval$/.test(seen.chip), `panel Manual, the new tab's chip reads "${seen.chip}" (Codex's own saved pick)`);
    const sent = await firstTurn(opened.fresh, `newtab message ${tag}`);
    log(`${tag}.turn`, sent);
    carries(tag, sent, seen.chip, effort, fast);
  }

  // The same for the title bar button.
  await panel('button[data-setting="effort"][data-value="low"]'); effort = "low";
  const viaButton = await openNew("titleButton");
  log("titleButton.opened", { pressed: viaButton.pressed, tabsBefore: viaButton.tabsBefore, tabsAfter: viaButton.tabsAfter });
  ck("titleButton.newTab", !!viaButton.fresh && viaButton.tabsAfter === viaButton.tabsBefore + 1, viaButton.pressed);
  if (viaButton.fresh) {
    const seen = await labels(viaButton.fresh);
    log("titleButton.labels", seen);
    ck("titleButton.shows", /low|light/i.test(seen.effort ?? "") && seen.fast === fast, seen);
  }

  // The blank view that was already open.
  if (blank) {
    const after = await labels(blank);
    log("blankView.after", after);
    await screenshot(page, "newtab-blank-view");
    limit(out, "newtab.blankView.labels", !(/low|light/i.test(after.effort ?? "") && after.fast === fast), `panel effort ${effort} and Fast ${fast}; the view that was already open reads effort "${after.effort}", Fast ${JSON.stringify(after.fast)}, chip "${after.chip}"`);
    const sent = await firstTurn(blank, "newtab message blank view");
    log("blankView.turn", sent);
    carries("blankView", sent, after.chip, effort, fast);
  }

  // The stricter direction: the person's own pick is "Ask for approval" and the panel goes to Fully automated.
  await palette(page, "Nexus Hub: New Codex Agent", 6000);
  const picker = (await frames(page)).codex.at(-1);
  await dismissCodexTour(picker); await sleep(1500);
  await pick(picker, "Ask for approval");
  await panel('button[data-setting="approvals"][data-value="full-auto"]');
  const strict = await openNew("command");
  ck("strictPick.newTab", !!strict.fresh, strict.pressed);
  if (strict.fresh) {
    const seen = await labels(strict.fresh);
    limit(out, "newtab.strictPick.chip", !/^Full access$/.test(seen.chip), `panel Fully automated, the new tab's chip reads "${seen.chip}"`);
    const sent = await firstTurn(strict.fresh, "newtab message strict pick");
    log("strictPick.turn", { seen, ...sent });
    carries("strictPick", sent, seen.chip, effort, fast);
  }
}
