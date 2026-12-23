// Waits until the machine is quiet enough for the timing checks of the gate: average CPU below a limit over one
// minute (default 60 percent) and at least minFreeMemoryMB free (default 0). Gives up after maxMinutes (default 30) and exits 1,
// so a busy machine is reported, not gated.
//   node test/real-clients/wait-quiet.mjs [limitPercent] [maxMinutes] [minFreeMemoryMB]
import os from "node:os";

const limit = Number(process.argv[2] || 60), maxMinutes = Number(process.argv[3] || 30), minFree = Number(process.argv[4] || 0);
const totals = () => { let idle = 0, total = 0; for (const c of os.cpus()) { for (const v of Object.values(c.times)) { total += v; } idle += c.times.idle; } return { idle, total }; };
const started = Date.now();
for (let round = 1; ; round++) {
  const a = totals();
  await new Promise((resolve) => setTimeout(resolve, 60_000));
  const b = totals(), span = b.total - a.total;
  const percent = span > 0 ? Math.round(100 * (1 - (b.idle - a.idle) / span)) : 100;
  const free = Math.round(os.freemem() / 1048576);
  console.log(`[quiet] minute ${round}: CPU ${percent}% (limit ${limit}%), free memory ${free} MB (need ${minFree} MB)`);
  if (percent < limit && free >= minFree) { process.exit(0); }
  if (Date.now() - started >= maxMinutes * 60_000) { console.log(`[quiet] the machine did not settle (CPU below ${limit}%, ${minFree} MB free) within ${maxMinutes} minutes`); process.exit(1); }
}
