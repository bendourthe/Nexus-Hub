// Nexus panel helpers: instrumentation, reads and clicks inside the settings webview.
import { sleep } from "./lib.mjs";

/** Count render messages and DOM replacements from now on; returns nothing. Idempotent. */
export async function instrument(frame) {
  await frame.evaluate(() => {
    if (window.__rig) { return; }
    const rig = (window.__rig = { renders: [], mutations: 0, clicks: [], detachedClicks: 0 });
    window.addEventListener("message", (e) => { if (e.data && e.data.type === "render") { rig.renders.push(Date.now()); } }, true);
    const app = document.getElementById("app") || document.body;
    new MutationObserver((list) => { rig.mutations += list.length; }).observe(app, { childList: true });
    // A click needs mousedown and mouseup on the same node: record whether the node mousedown hit is still attached at mouseup.
    let down = null;
    window.addEventListener("mousedown", (e) => { down = e.target; }, true);
    window.addEventListener("mouseup", (e) => { if (down && !down.isConnected) { rig.detachedClicks++; } down = null; }, true);
    // The spinner is drawn in the click handler: the page's own clock says how long after the click event it was on screen,
    // whatever the host's round trip to the test is (a slow editor answers the test late, not the person).
    rig.clickAt = null; rig.spinnerAt = null;
    window.addEventListener("click", (e) => { rig.clickAt = performance.now(); rig.spinnerAt = null; rig.clicks.push({ t: Math.round(performance.now()), value: (e.target.closest && e.target.closest("button") ? e.target.closest("button").getAttribute("data-value") : null) }); }, true);
    new MutationObserver(() => { if (rig.clickAt !== null && rig.spinnerAt === null && document.querySelector("[data-loading] .spinner, .confirm-dialog")) { rig.spinnerAt = performance.now(); } }).observe(app, { childList: true, subtree: true, attributes: true });
  });
}
/** Milliseconds from the last click event to the spinner (or the card) being drawn, by the page's own clock; null when neither was drawn. */
export const spinnerDelay = (frame) => frame.evaluate(() => (window.__rig && window.__rig.clickAt !== null && window.__rig.spinnerAt !== null ? Math.round((window.__rig.spinnerAt - window.__rig.clickAt) * 10) / 10 : null)).catch(() => null);
export const rigStats = (frame) => frame.evaluate(() => ({ renders: window.__rig.renders.slice(), mutations: window.__rig.mutations, detachedClicks: window.__rig.detachedClicks }));

export const effortState = (frame) => frame.evaluate(() => {
  const radios = [...document.querySelectorAll('button[data-setting="effort"]')];
  return { selected: radios.find((r) => r.getAttribute("aria-checked") === "true")?.getAttribute("data-value") || null, ariaDisabled: radios.some((r) => r.getAttribute("aria-disabled") === "true"), effortEffect: [...document.querySelectorAll(".effort-effect li, .vendor-state li")].map((x) => x.textContent.trim()).slice(0, 12) };
});
export const fastState = (frame) => frame.evaluate(() => { const b = document.querySelector('button[data-setting="fast"]'); return b ? { checked: b.getAttribute("aria-checked"), ariaDisabled: b.getAttribute("aria-disabled") } : null; });
export const approvalState = (frame) => frame.evaluate(() => {
  const radios = [...document.querySelectorAll('button[data-setting="approvals"]')];
  return { selected: radios.find((r) => r.getAttribute("aria-checked") === "true")?.getAttribute("data-value") || null, values: radios.map((r) => r.getAttribute("data-value")), status: document.getElementById("approvals-status")?.textContent || null, rows: [...document.querySelectorAll("#approvals-rows li")].map((x) => x.textContent.trim()), applied: document.getElementById("approvals-applied")?.textContent || null, hasConfirmDialog: !!document.querySelector(".confirm-dialog"), confirmParent: document.querySelector(".confirm-dialog")?.closest("section")?.className || null, confirmOpenChats: !!document.querySelector('[data-setting="applyApprovals"]') };
});
export const confirmState = (frame) => frame.evaluate(() => { const d = document.querySelector(".confirm-dialog"); if (!d) { return null; } const r = d.getBoundingClientRect(); const s = d.closest("section"); const sr = s?.getBoundingClientRect(); return { title: d.querySelector(".confirm-title")?.textContent, summary: d.querySelector(".confirm-summary")?.textContent, insideSection: s?.getAttribute("aria-labelledby") || null, sectionHeading: s?.querySelector("h2")?.textContent || null, rect: [r.x, r.y, r.width, r.height].map(Math.round), sectionRect: sr ? [sr.x, sr.y, sr.width, sr.height].map(Math.round) : null, buttons: [...d.querySelectorAll("button")].map((b) => b.textContent.trim()) }; });
export const panelText = (frame, n = 1800) => frame.evaluate((k) => document.body.innerText.slice(0, k), n);

/** Real mouse click at the center of an element's box: it is hit-tested like a person's click. */
export async function realClick(page, frame, selector, holdMs = 70) {
  // A render can replace the node between the lookup and the measurement; look again a few times, as a person's pointer would simply land on the new node.
  let box = null;
  for (let attempt = 0; attempt < 5 && !box; attempt++) { box = await frame.locator(selector).first().boundingBox({ timeout: 4000 }).catch(() => null); if (!box) { await sleep(60); } }
  if (!box) { return false; }
  const x = box.x + box.width / 2, y = box.y + box.height / 2;
  // What the workbench has on top at that point: a toast or a hover card over the webview would take the click.
  realClick.last = { selector, x: Math.round(x), y: Math.round(y), top: await page.evaluate(([px, py]) => { const e = document.elementFromPoint(px, py); return e ? `${e.tagName}.${String(e.className).slice(0, 90)}` : null; }, [x, y]).catch(() => null) };
  await page.mouse.move(x, y);
  await page.mouse.down(); await sleep(holdMs); await page.mouse.up();
  return true;
}

/** Where the Fast confirmation card is drawn: it must sit right under the Fast switch, inside the effort section, never in Approval mode. */
export const fastCardPlacement = (frame) => frame.evaluate(() => {
  const dialog = document.querySelector(".confirm-dialog");
  if (!dialog) { return null; }
  const row = dialog.previousElementSibling;
  const rect = (n) => { const r = n.getBoundingClientRect(); return [r.x, r.y, r.width, r.height].map(Math.round); };
  return {
    title: dialog.querySelector(".confirm-title")?.textContent || null,
    insideEffortSection: !!dialog.closest(".effort-section"),
    insideApprovals: !!dialog.closest(".approvals-section"),
    followsFastRow: !!row && row.classList.contains("session-row") && !!row.querySelector('[data-setting="fast"]'),
    dialogRect: rect(dialog), fastRowRect: row ? rect(row) : null,
    visibleText: [...dialog.children].filter((n) => n.tagName !== "DETAILS" && !n.classList.contains("confirm-actions")).map((n) => n.textContent.trim()),
  };
});

/** Text a person must never read in the panel: status essays, per-tool lines and "do this by hand" steps. Returns every match. */
export const forbiddenPanelText = (frame) => frame.evaluate(() => {
  const patterns = [/Next session/i, /in its own setting/i, /requested (low|medium|high|extra high|max|ultra)/i, /acknowledged/i, /in effect/i, /select Custom/i, /\bin Codex once\b/i, /Set it yourself/i, /Saved for/i, /Acting as/i, /does not redraw/i, /your choice in the session/i, /Run Nexus-Hub/i, /set the mode in .* itself/i];
  // The drawn page only: the visually hidden live region announces the last notice to screen readers and is not drawn.
  const text = (document.getElementById("app") || document.body).innerText;
  return patterns.flatMap((p) => { const m = p.exec(text); return m ? [m[0]] : []; });
});

/** What the card is made of: nothing but a title, one line, rated rows and the buttons. */
export const cardAnatomy = (frame) => frame.evaluate(() => {
  const d = document.querySelector(".confirm-dialog");
  if (!d) { return null; }
  const rows = [...d.querySelectorAll(".confirm-rating")].map((row) => { const dots = [...row.querySelectorAll(".rating-dot")], filled = dots.filter((x) => x.classList.contains("filled")); return { label: row.querySelector(".rating-label")?.textContent, drawn: dots.length, filled: filled.length, tone: row.getAttribute("data-tone"), color: filled[0] ? getComputedStyle(filled[0]).backgroundColor : null, note: row.querySelector(".rating-note")?.textContent }; });
  const visible = [...d.children].filter((c) => !c.classList.contains("confirm-actions")).map((c) => c.innerText.replace(/\s+/g, " ").trim()).join(" ");
  return { title: d.querySelector(".confirm-title")?.textContent, summary: d.querySelector(".confirm-summary")?.textContent, rows, extras: d.querySelectorAll("details, table, .confirm-points").length, words: visible.split(/\s+/).filter(Boolean).length, buttons: [...d.querySelectorAll("button")].map((b) => b.textContent.trim()) };
});

/** Puts a spinner on each approval option and on Fast, as a press does, and says where it lands against the title row and what it moves. */
export const spinnerGeometry = (frame) => frame.evaluate(() => [...document.querySelectorAll("button.approval-choice"), document.querySelector('button[data-setting="fast"]')].filter(Boolean).map((control) => {
  const row = control.closest(".session-row") || control, title = row.querySelector(".approval-label, .setting-label");
  const before = row.getBoundingClientRect().height, spin = document.createElement("span");
  spin.className = "spinner"; control.appendChild(spin);
  const s = spin.getBoundingClientRect(), t = title.getBoundingClientRect(), r = row.getBoundingClientRect();
  spin.remove();
  return { name: title.textContent, offset: Math.round(s.top + s.height / 2 - (t.top + Math.min(t.height, 20) / 2)), fromRightEdge: Math.round(r.right - s.right), grew: Math.round(r.height - before) };
}));

/** Where the card sits and how big it is: the gap below the control that was clicked, the card height, and whether every rating is one row (label, dots, sentence). */
export const cardGeometry = (frame, selector) => frame.evaluate((sel) => {
  const d = document.querySelector(".confirm-dialog"), clicked = document.querySelector(sel);
  if (!d || !clicked) { return null; }
  const control = clicked.closest(".session-row, button.approval-choice") || clicked;
  const dr = d.getBoundingClientRect(), cr = control.getBoundingClientRect();
  const rows = [...d.querySelectorAll(".confirm-rating")].map((row) => {
    const label = row.querySelector(".rating-label").getBoundingClientRect(), dots = row.querySelector(".rating-dots").getBoundingClientRect(), note = row.querySelector(".rating-note").getBoundingClientRect(), r = row.getBoundingClientRect();
    return { label: row.querySelector(".rating-label").textContent, rowHeight: Math.round(r.height), noteHeight: Math.round(note.height), sameLine: Math.abs(label.top - dots.top) < 8 && Math.abs(note.top + note.height / 2 - (dots.top + dots.height / 2)) < note.height, noteRightOfDots: note.left >= dots.right - 1 };
  });
  const dotsX = [...d.querySelectorAll(".rating-dots")].map((n) => Math.round(n.getBoundingClientRect().left * 10) / 10);
  return { dotsColumnSpread: Math.max(...dotsX) - Math.min(...dotsX), gapBelowControl: Math.round(dr.top - cr.bottom), cardHeight: Math.round(dr.height), cardWidth: Math.round(dr.width), rows };
}, selector);
