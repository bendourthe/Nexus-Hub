// The confirmation card in a dark and a light theme: screenshots of the Fast card and the three approval cards, and the contrast
// of every rating dot against the card background (WCAG 1.4.11 asks 3:1 for the parts of a control that carry meaning).
import fs from "node:fs";
import path from "node:path";
import { RIG, sleep, check, screenshot } from "./lib.mjs";
import { palette } from "./drive.mjs";
import { realClick, cardGeometry } from "./panel.mjs";
import { ownerSetup } from "./scn-owner.mjs";
import { ownerCleanPrepare } from "./scn-owner-clean.mjs";

const USER_SETTINGS = path.join(RIG, "vscode", "data", "user-data", "User", "settings.json");
export const ownerCardPrepare = (out) => ownerCleanPrepare(out);

export async function ownerCardScenario(page, out) {
  const ctx = await ownerSetup(page, out, "card", { quick: true });
  const { nexus } = ctx;
  const original = fs.readFileSync(USER_SETTINGS, "utf8");
  const contrast = () => nexus.evaluate(() => {
    const parse = (c) => { const m = /rgba?\(([^)]+)\)/.exec(c); return m ? m[1].split(",").slice(0, 3).map((x) => Number(x)) : null; };
    const lum = ([r, g, b]) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
    const d = document.querySelector(".confirm-dialog"); if (!d) { return null; }
    const bg = parse(getComputedStyle(d).backgroundColor);
    return [...d.querySelectorAll(".confirm-rating")].map((row) => {
      const dot = row.querySelector(".rating-dot.filled"), fill = parse(getComputedStyle(dot).backgroundColor);
      const a = lum(fill), b = lum(bg), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      return { label: row.querySelector(".rating-label").textContent, tone: row.getAttribute("data-tone"), fill: getComputedStyle(dot).backgroundColor, ratio: Math.round(ratio * 100) / 100 };
    });
  });
  try {
    for (const theme of [["dark", "Default Dark Modern"], ["light", "Default Light Modern"]]) {
      const json = JSON.parse(original); json["workbench.colorTheme"] = theme[1]; fs.writeFileSync(USER_SETTINGS, JSON.stringify(json, null, 2)); await sleep(3500);
      await palette(page, "Nexus Hub: Open Settings", 1500);
      const cards = [["fast", 'button[data-setting="fast"]'], ["auto", 'button[data-setting="approvals"][data-value="auto"]'], ["full-auto", 'button[data-setting="approvals"][data-value="full-auto"]'], ["manual", 'button[data-setting="approvals"][data-value="manual"]']];
      for (const [name, selector] of cards) {
        await realClick(page, nexus, selector);
        for (let i = 0; i < 20 && !(await nexus.locator(".confirm-dialog").count()); i++) { await sleep(150); }
        await sleep(400);
        const ratios = await contrast();
        out[`card.${theme[0]}.${name}`] = ratios;
        await screenshot(page, `card-${theme[0]}-${name}`);
        const geometry = await cardGeometry(nexus, selector);
        out[`card.${theme[0]}.${name}.geometry`] = geometry;
        // The card opens right under the control that was clicked (a few px, never above it), stays small, and each rating is one row.
        check(out, `card.${theme[0]}.${name}.underClickedControl`, !!geometry && geometry.gapBelowControl >= 0 && geometry.gapBelowControl <= 16, geometry);
        check(out, `card.${theme[0]}.${name}.compact`, !!geometry && geometry.cardHeight <= 150, geometry);
        check(out, `card.${theme[0]}.${name}.ratingsOneRow`, !!geometry && geometry.rows.length >= 2 && geometry.rows.every((r) => r.sameLine && r.noteRightOfDots && r.noteHeight < 22), geometry);
        check(out, `card.${theme[0]}.${name}.dotContrastAtLeast3`, !!ratios && ratios.every((r) => r.ratio >= 3), ratios);
        await nexus.locator(".confirm-dialog button").filter({ hasText: /^Cancel$/ }).first().click(); await sleep(1200);
      }
    }
  } finally { fs.writeFileSync(USER_SETTINGS, original); }
}
