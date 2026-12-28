// The independent lab exported the public offer after the preparing process stopped.
// No later call, signed transaction, native store or secret is an input.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmdirSync, unlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { keccak256, sha256 } from "ethers/crypto";
import { dataLength, encodeRlp } from "ethers/utils";
import { decimalJSON, resumeRelayV29 } from "../dist/index.js";

assert.equal(process.argv.length, 4, "Expected public offer file and independent SHA-256");
const input = readFileSync(process.argv[2]);
assert.equal(sha256(input), process.argv[3]);
const { pins, preparation, initial, recheck, stop } = JSON.parse(input.toString("utf8"));
const proof = preparation.event;
assert.equal(initial.blockNumber, 139);
assert.equal(keccak256(preparation.data), "0xc3a902893ac605e3de8df53198932768bc41917fd0645a13411f3ff1b3d56fb1");
assert.equal(keccak256(encodeRlp([[proof.address, proof.topics, proof.data]])),
  "0xd326ec6ef8cfa7e2ffa32ebf5043dc722ca39a8c69aab9bef9ffe613c6150d2f");
let reads = 0;
const output = await resumeRelayV29(pins, preparation, initial, query => {
  assert.equal(query.tag, initial.tag);
  assert.equal(query.day, 20767);
  reads++;
  return recheck;
}, stop);
assert.equal(reads, 1);
assert.equal(output.method, "advance");
assert.equal(output.start, 4);
assert.equal(output.stop, 8);
assert.equal(output.value, 0n);
assert.equal(dataLength(output.data), 41316);
// Compare only after reconstruction. This digest comes from the original,
// independently retained local receipt, outside the second relay's inputs.
assert.equal(keccak256(output.data), "0x57f8170b980bd4f79290b04935af530d51095715f2a4ad449a87183b39b2f8e5");
assert.equal(output.digest, keccak256(output.data));
const old = { ...recheck, acceptedRoot: pins.selectedRoot, supportedSlot: 6087 };
await assert.rejects(resumeRelayV29(pins, preparation, initial, () => old, stop), /checkpoint/);

const options = { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"], timeout: 15000 };
const host = fileURLToPath(new URL("relay-v29-host.mjs", import.meta.url));
const viaPipe = execFileSync(process.execPath, [host], { ...options, input, stdio: "pipe" });
assert.equal(viaPipe, decimalJSON(output) + "\n");
const folder = mkdtempSync(join(tmpdir(), "relay-v29-"));
const files = [];
try {
  for (const [name, item] of Object.entries({ preparation, pins, initial, recheck })) {
    const path = join(folder, name + ".json");
    writeFileSync(path, decimalJSON(item), { flag: "wx" });
    files.push(path);
  }
  const script = fileURLToPath(new URL("../dist/cli.js", import.meta.url));
  const viaFiles = execFileSync(process.execPath, [script, "relay-v29", ...files, String(stop)], options);
  assert.equal(viaFiles, viaPipe);
} finally {
  for (const file of files) unlinkSync(file);
  rmdirSync(folder);
}
console.log("V29 SDK, host pipe and CLI agree", output.method, dataLength(output.data), output.digest);
