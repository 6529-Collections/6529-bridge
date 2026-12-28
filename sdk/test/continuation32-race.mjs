// Optional comparison against closed local Prague runs. Supply the observation pin independently.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { AbiCoder, Interface } from "ethers/abi";
import { keccak256, sha256 } from "ethers/crypto";
import { concat, encodeRlp, hexlify, toBeHex } from "ethers/utils";
import { continuation32, recoveryAbi } from "../dist/index.js";

const [root, capture, captureSha] = process.argv.slice(2);
assert.ok(root && capture && /^[a-f0-9]{64}$/.test(captureSha), "Expected archive, observation file, SHA-256");
function read(path, digest) {
  const bytes = readFileSync(path);
  assert.equal(sha256(bytes), "0x" + digest);
  return JSON.parse(bytes);
}
const build = read(join(root, "c32", "build.json"), "2724126ca318180ae84d8569ea979bd29b3e666317305a36a5094e294a033b81");
const v31sha = "6b1568adf7366a6e401024c558d8ca93e2b0d83f4c6d39dde3ec0f3e65d6d642";
const v32sha = "670e5b9f8613be47a644414eede1b0532c22e913a74a72e62238edff556577e6";
const obs = read(capture, captureSha);
assert.equal(obs.run, v32sha);

function archive(version, digest) {
  const base = join(root, "race" + version, "race");
  const run = read(join(base, "run.json"), digest);
  assert.equal(run.version, version);
  const byNumber = new Map(run.receipts.map(r => [r.number, r]));
  const row = number => byNumber.get(number);
  function input(n) {
    const r = row(n);
    assert.equal(r.dataFile, n + ".bin");
    const data = readFileSync(join(base, r.dataFile));
    assert.equal("0x" + r.sha256, sha256(data));
    assert.equal(r.calldata, keccak256(data));
    assert.equal(data.length, r.size);
    return hexlify(data);
  }
  return { run, row, input };
}

const old = archive(31, v31sha), current = archive(32, v32sha);
const { run, row, input } = current;
assert.equal(build.version, 32);
assert.equal(build.seats, 256);
const names = run.receipts.slice(0, 14).map(r => r.action.split(".")[0]);
assert.equal(names[13], "R20Medium");
assert.equal(new Set(names).size, 14);
for (const name of names) assert.equal(run.runtime[name], "0x" + build.sizes[name].runtime);
const modules = keccak256(concat(names.slice(0, 13).map(name => run.runtime[name])));
assert.equal(modules, "0x" + build.modules);
assert.equal(old.run.runtime.R20Medium, "0x289d5766340bf40a22be2e04a44e6d1885cebcf069b9f4bb5e4c1c61dbaf1681");
assert.deepEqual(run.publications.map(p => p.to), [264, 6024, 6064]);
const roots = run.publications.map(p => p.root);
assert.deepEqual(roots, old.run.publications.map(p => p.root));
const [previousRoot, frontierRoot, selectedRoot] = roots;
const pin = {
  chainId: 31337n, verifierVersion: 32, controller: { address: run.receipts[13].contract, runtimeHash: run.runtime.R20Medium },
  network: "0x363532392d6272696467652d6f7574626f756e642d6c61622d303032342d3031",
  scheduleRoot: "0x9460088f1cf365effafe7a4495ebdef78ff7b521e8b2590743561bc256595b9d",
  operator: "0x3c44cdddb6a900fa2b585dd299e03d12fa4293bc",
  bootstrap: "0x" + build.bootstrap, modules, previousRoot, frontierRoot, selectedRoot,
};
const { preparation, before, afterFix, afterAdvance } = obs;
assert.deepEqual([before.blockNumber, afterFix.blockNumber, afterAdvance.blockNumber], [118, 121, 128]);
assert.equal(preparation.data, input(118));
assert.equal(row(118).accepted, true);
assert.equal(row(121).accepted, true);
assert.equal(row(121).action, "R20Medium.publishFix");
assert.equal(afterFix.progress, before.progress);
assert.equal(afterAdvance.progress, before.progress);
assert.equal(before.frontierRoot, afterFix.frontierRoot);
assert.equal(before.publishedRoot, previousRoot);
assert.equal(afterFix.publishedRoot, frontierRoot);

// The replacement sees no advance or catchUp bytes here.
const job = continuation32(pin, preparation);
const wait = await job.plan(before, () => before);
assert.equal(wait.status, "need-ancestry");
assert.ok(!("data" in wait));
const next = await job.plan(before, () => afterFix);
assert.equal(next.status, "candidate");
assert.equal(next.method, "advance");
assert.equal(next.from, row(128).sender);
assert.notEqual(next.from, row(118).sender);
assert.notEqual(next.from, row(121).sender);
assert.equal(next.ethereumBlock, afterFix.ethereumBlock);
assert.equal(next.to, row(128).to);
assert.equal(next.value, 0n);
assert.equal(next.data, input(128));
assert.equal(next.digest, row(128).calldata);
assert.equal(row(128).accepted, true);
assert.equal(row(128).gas, 5404827);
assert.equal(row(128).size, 41316);
assert.equal(obs.advance.data, next.data);
assert.equal(obs.advance.to, next.to);
assert.equal(BigInt(obs.advance.value), next.value);
assert.equal(input(129), next.data);
assert.equal(row(129).refused, "BadSequence()");
for (const initial of [before, afterFix, afterAdvance]) {
  const done = await job.plan(initial, () => afterAdvance);
  assert.equal(done.reason, "already-published");
  assert.ok(!("data" in done));
}

const coder = AbiCoder.defaultAbiCoder();
const abi = new Interface(["function prepare(bytes)", "function advance(bytes)", "function catchUp(bytes,bytes)",
  "event Prepared(bytes32 indexed scope,uint8 indexed stop,bytes32 indexed tag,bytes state)"]);
const [packet, path] = abi.decodeFunctionData("catchUp", input(123));
assert.equal(obs.staleCatchUp.data, input(123));
assert.equal(row(123).refused, "BadSequence()");
assert.equal(row(123).size, 41988);
assert.equal(abi.decodeFunctionData("advance", next.data)[0], packet);
assert.equal((await job.plan(before, () => before, path)).data, input(123));
assert.equal((await job.plan(before, () => afterFix, path)).data, next.data);
await assert.rejects(job.plan(before, () => before, path.slice(0, -2) + "ff"), /history/);
assert.equal(input(118), input(124));
assert.equal(row(124).refused, "AlreadyInstalled()");
assert.deepEqual([125, 126, 127].map(i => row(i).refused), ["BadSequence()", "WrongRoster()", "BadSequence()"]);
for (const i of [125, 126, 127]) assert.notEqual(input(i), next.data);

// The same memo can yield distinct V31 tags. Check the exact RLP logs in both archives.
const link = recoveryAbi.getFunction("prepare").inputs[1];
const [links, rows] = coder.decode([link, "bytes", "bytes", "uint8", "uint8"],
  abi.decodeFunctionData("prepare", preparation.data)[0]);
const [memo] = coder.decode(["bytes"], preparation.event.data);
function compareEvent(version, published, receipt) {
  const scope = keccak256(coder.encode(["address", "bytes32", "uint32", "bytes32",
    ...(version === 31 ? ["bytes32"] : []), "uint64", "uint32", "bytes32", "bytes32", "bytes32"],
  [pin.controller.address, pin.bootstrap, version, frontierRoot, ...(version === 31 ? [published] : []),
    6047, 20767, links[0][0][1][11], keccak256(rows), keccak256(coder.encode([link], [links]))]));
  const tag = keccak256(concat([scope, toBeHex(4, 32), keccak256(memo)]));
  const { topics, data } = abi.encodeEventLog("Prepared", [scope, 4, tag, memo]);
  assert.equal(keccak256(encodeRlp([[pin.controller.address, topics, data]])), receipt.logsHash);
  return { scope, tag };
}
assert.deepEqual(compareEvent(32, previousRoot, row(118)), { scope: job.query.scope, tag: job.tag });
assert.deepEqual(compareEvent(32, frontierRoot, row(118)), { scope: job.query.scope, tag: job.tag });
const first = compareEvent(31, previousRoot, old.row(118));
const replacement = compareEvent(31, frontierRoot, old.row(125));
assert.notEqual(first.scope, replacement.scope);
assert.notEqual(first.tag, replacement.tag);
assert.equal(old.input(118), preparation.data);
assert.equal(old.input(125), preparation.data);
assert.equal(old.row(125).accepted, true);
assert.equal(old.row(125).size, 38308);
assert.equal(old.row(125).gas, 6157006);
assert.equal(old.input(123), input(123));
assert.equal(old.row(123).refused, "BadSequence()");
assert.equal(old.input(124), next.data);
assert.equal(old.row(124).refused, "BadSequence()");
assert.equal(old.input(126), next.data);
assert.equal(old.row(126).accepted, true);
assert.throws(() => continuation32({ ...pin, verifierVersion: 31 }, preparation), /deployment/);
const stale = structuredClone(preparation);
stale.event.topics[1] = first.scope;
stale.event.topics[3] = first.tag;
assert.throws(() => continuation32(pin, stale), /scope/);
console.log("V32 local byte comparison passed", next.digest, "V31 repeat", old.row(125).gas, "gas");
