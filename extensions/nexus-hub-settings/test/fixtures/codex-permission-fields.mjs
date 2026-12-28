// Writes codex-permission-fields.json: every client request parameter of Codex's protocol that can carry permissions.
// Run it again whenever test/real-clients/versions.json moves to another Codex build:
//   codex app-server generate-json-schema --experimental --out <dir>
//   node test/fixtures/codex-permission-fields.mjs <dir> <build>
import * as fs from "node:fs";
import * as path from "node:path";
import { fileURLToPath } from "node:url";

const [schema, build] = process.argv.slice(2);
if (!schema || !build) { throw new Error("usage: codex-permission-fields.mjs <schema dir> <build>"); }
const document = JSON.parse(fs.readFileSync(path.join(schema, "ClientRequest.json"), "utf8"));
const word = /permission|approv|sandbox|profile|^config$|^keyPath$|^edits$/i;
const resolve = (node) => node?.$ref ? resolve(document.definitions[node.$ref.split("/").pop()]) : node;
const methods = {};
for (const variant of document.oneOf) {
  const params = variant.properties.params ?? {};
  const names = [params, ...(params.anyOf ?? [])].flatMap((part) => Object.keys(resolve(part)?.properties ?? {})).filter((name) => word.test(name));
  if (names.length) { methods[variant.properties.method.enum[0]] = [...new Set(names)].sort(); }
}
const out = path.join(path.dirname(fileURLToPath(import.meta.url)), "codex-permission-fields.json");
fs.writeFileSync(out, JSON.stringify({ build, methods }, null, 2) + "\n");
