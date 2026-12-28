// Proof, without the rig, that each chip check accepts the right reading and fails the wrong one: node chips.proof.mjs
import assert from "node:assert/strict";
import { NEXUS_CHIP, OWN_CHIP, chipRank, chipWord, judgeChip, runOf, unchanged } from "./chips.mjs";

let cases = 0;
const word = (name, expected, right, wrong) => {
  assert.equal(expected.test(right), true, `${name}: ${right} must pass`);
  for (const bad of [...wrong, ""]) { assert.equal(expected.test(bad), false, `${name}: "${bad}" must fail`); }
  cases += 1;
};
// Follows the panel.
word("approval.{open,new}.*.codex and mw.approval.*.codex, manual", NEXUS_CHIP.manual, "Nexus Manual", ["Ask for approval", "Nexus Auto", "Nexus Fully automated"]);
word("... auto, and exp d.autoChip", NEXUS_CHIP.auto, "Nexus Auto", ["Approve for me", "Auto", "Nexus Manual"]);
word("... full-auto", NEXUS_CHIP["full-auto"], "Nexus Fully automated", ["Full access", "Nexus Manual"]);
word("saved.panel.manual.*.chip, saved.newAfterChange.manual.*.chip", NEXUS_CHIP.manual, "Nexus Manual", ["Ask for approval", "Full access"]);
word("saved.panel.full-auto.*.chip, saved.reload.blankChip", NEXUS_CHIP["full-auto"], "Nexus Fully automated", ["Full access", "Ask for approval"]);
word("newtab.*.chip, newtab.titleButton.chip", NEXUS_CHIP.manual, "Nexus Manual", ["Full access", "Ask for approval", "Nexus Fully automated"]);
word("newtab.strictPick.chip", NEXUS_CHIP["full-auto"], "Nexus Fully automated", ["Full access", "Ask for approval", "Nexus Manual"]);
word("pin.noPick.fullAuto, pin.personPickedAsk.thenPanelFullAuto", NEXUS_CHIP["full-auto"], "Nexus Fully automated", ["Full access", "Ask for approval"]);
word("pin.noPick.manual, pin.personPickedFullAccess.thenPanelManual (+newChat)", NEXUS_CHIP.manual, "Nexus Manual", ["Ask for approval", "Full access"]);
word("kept.*.{chatA,chatB,newCodex}.chip, kept.*.otherOpenChatsKeepFollowing", NEXUS_CHIP["full-auto"], "Nexus Fully automated", ["Full access", "Ask for approval"]);
// A person's own pick.
word("saved.pickAfterPanel.open.keepsThePick, pin.personPickedFullAccess.showsFullAccess", OWN_CHIP["full-auto"], "Full access", ["Nexus Fully automated", "Nexus Manual"]);
word("kept.*.picked.chip, pin.personPickedAsk.showsAskForApproval", OWN_CHIP.manual, "Ask for approval", ["Nexus Manual", "Full access"]);

// The chip's text is read whole.
assert.equal(chipWord("  Nexus\n Auto "), "Nexus Auto");
assert.equal(chipWord("Auto"), "Auto");
assert.equal(chipWord(""), null);
assert.equal(chipRank("Auto"), null);
assert.equal(chipRank(null), null);
cases += 1;

// What ran, from the request's permissions text and the tap.
const body = (sandbox, policy) => ({ input: [{ role: "developer", content: [{ text: `<permissions instructions>\n\`sandbox_mode\` is \`${sandbox}\`. ${policy === "never" ? "Approval policy is currently never." : "Commands may ask."}` }] }] });
const older = [{ sandboxPolicy: { type: "dangerFullAccess" }, approvalPolicy: "never" }];
const full = runOf([{}], body("danger-full-access", "never"));
const manual = runOf(older, body("workspace-write", "on-request"));
const auto = runOf([{ approvalsReviewer: "guardian_subagent" }], body("workspace-write", "on-request"));
assert.deepEqual([full.rank, manual.rank, auto.rank, runOf([], body("read-only", "never")).rank], [2, 0, 1, -1]);
// A turn that states nothing: the thread's last values count, also for a looser one.
assert.equal(runOf(older, { input: [] }).rank, 2);
assert.equal(runOf([{ sandboxPolicy: { type: "workspaceWrite", readOnlyAccess: {} }, approvalPolicy: "on-request" }], { input: [] }).rank, 0);
assert.equal(runOf([], { input: [] }).rank, null);
cases += 1;

// The judgment of one turn: *.request.notLooserThanChip, saved.{ask,reload}.firstTurn*, codexTurn.*.chipNotStricterThanRun.
const judge = (log, run, end = 5000) => judgeChip(log, end, run);
for (const [chip, run] of [["Nexus Manual", manual], ["Ask for approval", manual], ["Nexus Auto", auto], ["Nexus Fully automated", full], ["Full access", manual]]) {
  assert.equal(judge([[0, chip]], run).ok, true, `${chip} over ${run.rank}`);
}
for (const [chip, run] of [["Nexus Manual", full], ["Ask for approval", full], ["Nexus Manual", auto], ["Nexus Auto", full], ["Read only", manual]]) {
  assert.equal(judge([[0, chip]], run).verdict, "chip reads stricter than what runs", `${chip} over ${run.rank}`);
}
assert.equal(judge([[0, ""]], manual).verdict, "no reading");
assert.equal(judge([], manual).verdict, "no reading");
assert.equal(judge([[0, "Custom"]], manual).verdict, "chip word of no known strictness");
assert.equal(judge([[0, "Nexus Manual"]], null).verdict, "no reading of what ran");
cases += 1;

// DF-235: a redraw under 250 ms is listed with its length; 250 ms or more counts.
const short = judge([[0, "Nexus Fully automated"], [1000, "Ask for approval"], [1042, "Nexus Fully automated"]], full);
assert.deepEqual([short.ok, short.flashes], [true, [{ chip: "Ask for approval", ms: 42 }]]);
assert.equal(judge([[0, "Nexus Fully automated"], [1000, "Ask for approval"], [1250, "Nexus Fully automated"]], full).ok, false);
// The reading that stands at the end is judged however new it is.
assert.equal(judge([[0, "Nexus Fully automated"], [4990, "Ask for approval"]], full).ok, false);
cases += 1;

// approval.cancelChangesNothing: before the click against after the cancel; two blank readings prove nothing.
assert.equal(unchanged({ claude: "Manual", codex: "Nexus Manual" }, { claude: "Manual", codex: "Nexus Manual" }), true);
assert.equal(unchanged({ claude: "Manual", codex: "Nexus Manual" }, { claude: "Manual", codex: "Nexus Fully automated" }), false);
assert.equal(unchanged({ claude: "Manual", codex: null }, { claude: "Manual", codex: null }), false);
cases += 1;
console.log(`chips.proof: ${cases} groups passed`);
