// Optional offline check against the signed 256-seat race and independent host reads.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { AbiCoder, Interface } from "ethers/abi";
import { keccak256, sha256 } from "ethers/crypto";
import { concat, dataLength, encodeRlp, hexlify, toBeHex } from "ethers/utils";
import { continuation34 } from "../dist/continuation34.js";
import { recoveryAbi } from "../dist/recovery.js";

const [root, observationFile, observationSha] = process.argv.slice(2);
assert.ok(root && observationFile && /^[a-f0-9]{64}$/.test(observationSha),
  "Expected archive, independent observations and their SHA-256");
function json(file, pin) {
  const data = readFileSync(file);
  assert.equal(sha256(data), "0x" + pin);
  return JSON.parse(data);
}
const build = json(join(root, "w1/build.json"), "e3e63af9eae7355cd170b5ba19783ff49dfbfdac4720bfd9a4da1d9204e13b36");
const summary = json(join(root, "race34/summary.json"), "46718cfa4accf3dccbc13565da01224c4e551db16ce11c2168fab229f3973154");
const receipts = "63ae2389afa4040fb81cca4f86f839657c84ae88f67c54cef9d8ab6393669568";
const folder = join(root, "race34/race");
const run = json(join(folder, "run.json"), receipts);
const obs = json(observationFile, observationSha);
assert.equal(obs.run, receipts);
assert.deepEqual(summary.build, build);
assert.equal(summary.cases.race.receipts, receipts);
assert.deepEqual(summary.cases.race.publications, run.publications);
assert.equal(build.version, 34);
assert.equal(build.seats, 256);
assert.equal(run.version, build.version);
const byNumber = new Map(run.receipts.map(r => [r.number, r]));
const row = n => byNumber.get(n);
function input(n) {
  const r = row(n);
  assert.equal(r.dataFile, n + ".bin");
  const bytes = readFileSync(join(folder, r.dataFile));
  assert.equal(sha256(bytes), "0x" + r.sha256);
  assert.equal(keccak256(bytes), r.calldata);
  assert.equal(bytes.length, r.size);
  return hexlify(bytes);
}
const names = run.receipts.slice(0, 14).map(r => r.action.split(".")[0]);
assert.equal(names[13], "R20Medium");
assert.equal(new Set(names).size, 14);
for (const name of names) assert.equal(run.runtime[name], "0x" + build.sizes[name].runtime);
const modules = keccak256(concat(names.slice(0, 13).map(name => run.runtime[name])));
assert.equal(modules, "0x" + build.modules);
assert.deepEqual(run.publications.map(p => p.to), [264, 6024, 6064]);
const [previousRoot, frontierRoot, selectedRoot] = run.publications.map(p => p.root);
const pin = {
  chainId: 31337n, verifierVersion: 34, controller: { address: run.receipts[13].contract, runtimeHash: run.runtime.R20Medium },
  network: "0x363532392d6272696467652d6f7574626f756e642d6c61622d303032342d3031",
  scheduleRoot: "0x9460088f1cf365effafe7a4495ebdef78ff7b521e8b2590743561bc256595b9d",
  operator: "0x3c44cdddb6a900fa2b585dd299e03d12fa4293bc",
  bootstrap: "0x" + build.bootstrap, modules, previousRoot, frontierRoot, selectedRoot,
};
const { preparation, before, afterFix, afterAdvance } = obs;
assert.deepEqual([before.blockNumber, afterFix.blockNumber, afterAdvance.blockNumber], [118, 121, 137]);
assert.deepEqual([before.supportedSlot, afterFix.supportedSlot, afterAdvance.supportedSlot], [6046, 6046, 6086]);
assert.deepEqual([before.publishedRoot, afterFix.publishedRoot, afterAdvance.publishedRoot],
  [previousRoot, frontierRoot, selectedRoot]);
assert.equal(preparation.data, input(118));
assert.equal(row(118).accepted, true);
assert.equal(row(118).size, 35812);
const { address, topics, data } = preparation.event;
assert.equal(keccak256(encodeRlp([[address, topics, data]])), row(118).logsHash);
assert.equal(row(121).accepted, true);
assert.equal(row(121).action, "R20Medium.publishFix");
assert.equal(afterFix.progress, before.progress);
assert.equal(afterAdvance.progress, before.progress);

// Reconstruct before opening either continuation input.
const job = continuation34(pin, preparation);
assert.equal(job.linkHash, "0x7311412964e18410808f0278d6d1a92e7099d66efefabf17e0cbe0f3c9ae4bd2");
assert.equal(job.tail, "0x8ced4fb2e769f0c9a9379cffd243935ec4e83010b164f20e37033cd55557a129");
assert.equal(job.query.scope, before.scope);
assert.equal(job.tag, before.progress);
const wait = await job.plan(before, () => before);
assert.equal(wait.status, "need-ancestry");
assert.ok(!("data" in wait));
const candidate = await job.plan(before, () => afterFix);
assert.equal(candidate.status, "candidate");
assert.equal(candidate.method, "advance");
assert.equal(candidate.value, 0n);
assert.equal(candidate.ethereumBlock, afterFix.ethereumBlock);
assert.equal(candidate.from, row(137).sender);
assert.equal(candidate.to, row(137).to);
assert.deepEqual([118, 121, 137].map(i => row(i).seat), [1, 0, 2]);
assert.equal(new Set([118, 121, 137].map(i => row(i).sender)).size, 3);
assert.equal(dataLength(candidate.data), 15780);
assert.equal(candidate.digest, "0xd950c6a6ea797bf1fb6b2d4f54edcfe26558aff11c0908aacb9dfd509481086c");
assert.equal(candidate.data, input(137));
assert.equal(row(137).accepted, true);
assert.equal(row(137).gas, 3913049);

const abi = new Interface(["function prepare(bytes)", "function advance(bytes)", "function catchUp(bytes,bytes)"]);
const coder = AbiCoder.defaultAbiCoder();
const links = recoveryAbi.getFunction("prepare").inputs[1];
const envelope = [links, "bytes", "bytes", "uint8", "uint8"];
const [body] = abi.decodeFunctionData("prepare", preparation.data);
const [[original], weights] = coder.decode(envelope, body).toArray(true);
const [memo] = coder.decode(["bytes"], data);
const [packet, path] = abi.decodeFunctionData("catchUp", input(123));
assert.equal(row(123).refused, "BadSequence()");
assert.equal(row(123).size, 16452);
assert.equal(abi.decodeFunctionData("advance", candidate.data)[0], packet);
assert.equal((await job.plan(before, () => before, path)).data, input(123));
assert.equal((await job.plan(before, () => afterFix, path)).data, candidate.data);
assert.equal(input(118), input(124));
assert.equal(row(124).refused, "AlreadyInstalled()");
assert.equal(input(138), candidate.data);
assert.equal(row(138).refused, "BadSequence()");
for (const initial of [before, afterFix, afterAdvance]) {
  const done = await job.plan(initial, () => afterAdvance);
  assert.equal(done.reason, "already-published");
  assert.ok(!("data" in done));
}

// Independently derive the projection, then reproduce every rejected branch with the same ABI.
const [selected, parent, , , , openings, suffix] = original;
assert.equal(openings.length, 13);
assert.equal(suffix.length, 7);
const projected = [selected, parent, keccak256(coder.encode([links], [[original]])), [], [], [openings[8]], suffix.slice(4)];
const args = [[projected], weights, memo, 4, 7];
assert.equal(coder.encode(envelope, args), packet);
function change(bytes) {
  return toBeHex(Number(bytes.slice(0, 4)) ^ 1, 1) + bytes.slice(4);
}
function control(number, mutate) {
  const copy = structuredClone(args);
  mutate(copy[0][0], copy);
  const call = abi.encodeFunctionData("advance", [coder.encode(envelope, copy)]);
  assert.equal(keccak256(call), row(number).calldata);
  assert.equal(call, input(number));
  assert.notEqual(call, candidate.data);
  assert.equal(row(number).accepted, false);
  assert.equal(row(number).refused, number === 126 ? "WrongRoster()" : "BadSequence()");
}
control(125, (_, a) => { a[2] = memo.slice(0, -2); });
control(126, (_, a) => { a[1] = weights.slice(0, -2) + toBeHex(Number("0x" + weights.slice(-2)) ^ 1, 1).slice(2); });
control(127, link => { link[2] = link[2].slice(0, -2); });
control(128, link => { link[2] = change(link[2]); });
control(129, link => { link[0][0] = change(link[0][0]); });
control(130, link => { link[1][0] = change(link[1][0]); });
control(131, link => { link[5][0] = change(link[5][0]); });
control(132, link => { link[6][0][0] = change(link[6][0][0]); });
control(133, link => { link[6].pop(); });
control(134, link => { link[6].push(link[6].at(-1)); });
control(135, link => { link[6].reverse(); });
control(136, (_, a) => { a[0] = [original]; });
assert.equal(row(136).size - row(137).size, 23040);
console.log("V34 exact local replay", candidate.digest, "15780 bytes, 12 continuation refusal controls");
