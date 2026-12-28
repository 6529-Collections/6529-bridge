// Optional local comparison. Run after building the SDK. The provider
// models the destination response. The isolated Forge test executes it.
import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { AbiCoder, Interface } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { dataLength, getBytes, hexlify } from "ethers/utils";
import { Bridge, FINALIZED, bridgeAbi, decimalJSON, delivery, facts, factsAbi, verifyBundle,
  walletStanding } from "../dist/index.js";
import { command } from "../dist/commands.js";
import { delayed, delayedLink } from "../examples/delayed.mjs";
import { delayLab } from "./delay-lab.mjs";
import { addr, caps, harness, included } from "./provider.mjs";

const x = delayed();
const { from, target, update, tdh, steps, wallet, bundle, query, claim } = x;
const t = steps[0].block;
assert.deepEqual([from.height, target.height, target.slot, target.epoch], [0n, 688n, 688n, 86n]);
assert.deepEqual([x.provenance.parentHeight, x.provenance.retainedFromEpoch], [707n, 87n]);
assert.deepEqual(x.provenance.successorPathLengths, [10, 9]);
assert.deepEqual(steps.map(s => [s.block.height, s.block.slot, s.justified.epoch, s.finalized.epoch]),
  [[708n, 712n, 87n, 86n], [714n, 720n, 88n, 86n], [722n, 728n, 89n, 87n]]);
assert.equal(steps[2].justified.root, t.blockRoot);
assert.ok(steps.every(s => s.finalized.root !== t.blockRoot));
assert.equal(steps[2].block.nativeTimeMs - target.nativeTimeMs, 1200000n);
assert.equal(dataLength(update.data), 50596);
assert.equal(update.digest, "0x4e154f8e60ef6f3cd054bcd1bea91af3c760393288aae909cd9e9fd9cd3f2bcb");
assert.equal(update.value, 0n);
assert.deepEqual([tdh.cycle, tdh.standing.walletTDH, tdh.standing.identityTDH], [20746, 25663n, 25663n]);
assert.throws(() => verifyBundle(t, claim), /Checkpoint mismatch/);
assert.throws(() => walletStanding(bundle, addr("99"), claim.leaf), /Wrong wallet opening/);
const wrongAmount = { ...claim.leaf, standing: { ...tdh.standing, walletTDH: 25664n } };
assert.throws(() => walletStanding(bundle, wallet, wrongAmount), /Wrong wallet opening/);
const args = ["fact", "claim", target.network, target.blockRoot, "86", "tdh", wallet];
assert.equal(JSON.parse(command(args, () => decimalJSON(claim))).data, query.data);
assert.throws(() => command(["verify", "claim", t.network, t.blockRoot, "89"], () => decimalJSON(claim)));
assert.equal(JSON.parse(command(["update", "call"], () => decimalJSON({ evidence: x.evidence }))).digest,
  update.digest);

async function simulatedReads() {
  const mock = harness(x);
  const bridge = new Bridge(mock.provider, mock.deployment);
  assert.equal((await bridge.preview(mock.update, caps)).digest, update.digest);
  mock.fixture.next = { ...target, ...t };
  await assert.rejects(bridge.preview(mock.update, caps), /Checkpoint mismatch/);
  await assert.rejects((await bridge.snapshot()).read(query), /different checkpoint/);
  Object.assign(mock.fixture, { state: target, ...tdh });
  const answer = await (await bridge.snapshot()).read(query);
  assert.deepEqual(answer, { cycle: tdh.cycle, ruleId: tdh.ruleId, ...tdh.standing });
  assert.equal(mock.fixture.transferred.length, 0);

  const receipt = included(x);
  const client = new Bridge(receipt.provider, receipt.deployment);
  const read = () => client.receipt(receipt.hash, receipt.update);
  assert.equal((await read()).currentAtBlockEnd, true);
  const wrongEvent = bridgeAbi.encodeEventLog("Advanced", [t.blockRoot, t.height, t.stateRoot, t.nativeTimeMs]);
  Object.assign(receipt.fixture.receipt.logs[0], wrongEvent);
  await assert.rejects(read(), /Missing exact advancement/);
}
await simulatedReads();

const abi = AbiCoder.defaultAbiCoder();
const events = new Interface([
  "event Realized(uint64 indexed epoch,bytes32 indexed root,uint64 targetEpoch,bytes32 targetRoot)",
  "event Endorsed(uint64 indexed epoch,bytes32 indexed root,uint64 weight,uint64 step,uint32 participants)",
]);
function event(source, name, args) {
  const { topics, data } = source.encodeEventLog(name, args);
  return keccak256(abi.encode(["bytes32[]", "bytes"], [topics, data]));
}
const logs = [
  event(events, "Realized", [86, target.blockRoot, 89, t.blockRoot]),
  event(events, "Endorsed", [89, t.blockRoot, 5, 91, 0x2f]),
  event(bridgeAbi, "Advanced", [target.blockRoot, 688, target.stateRoot, target.nativeTimeMs]),
];
const reply = factsAbi.encodeFunctionResult("walletTdh", [tdh.cycle, tdh.ruleId, tdh.standing]);
assert.equal(query.decode(reply).walletTDH, 25663n);
const names = bundle.proofs.map(p => p.key);
const records = names.map(name => bundle.get(name).value ?? "0x");
const batch = facts.values(bundle, names);
const values = factsAbi.encodeFunctionResult("values", [records]);
assert.deepEqual(batch.decode(values), records);
const [, , proof] = factsAbi.decodeFunctionData("walletTdh", query.data);
const altered = proof.toArray(true);
altered[2][2] = wrongAmount.standing.walletTDH;
const badReads = [
  factsAbi.encodeFunctionData("walletTdh", [t.blockRoot, wallet, proof]),
  factsAbi.encodeFunctionData("walletTdh", [target.blockRoot, addr("99"), proof]),
  factsAbi.encodeFunctionData("walletTdh", [target.blockRoot, wallet, altered]),
];

function changed(edit) {
  const link = abi.decode([delayedLink], x.evidence)[0].toArray(true);
  edit(link);
  return delivery(abi.encode([delayedLink], [link])).data;
}
function changedPath(i) {
  return changed(link => {
    const path = getBytes(link[2][i]);
    path[path.length - 1] ^= 1;
    link[2][i] = hexlify(path);
  });
}
const refused = [
  changed(link => { link[3][4][6] += 1n; }),
  changedPath(0), changedPath(1),
  // End at the first justification attempt, before the late vote can count.
  changed(link => { link[5].length = 2; link[6].length = 7; }),
];

const { lab, copy } = delayLab("delayed", "SdkDelayed");
copy("fixtures/r19/compact/delayed.abi");
const trial = "(bytes32," + FINALIZED + "," + FINALIZED + ",bytes,bytes32[3],bytes,bytes,bytes,bytes,bytes,bytes[3],bytes[4])";
const data = abi.encode([trial], [[x.bootstrap, from, target, update.data, logs, x.ancestry.data, query.data, reply,
  batch.data, values, badReads, refused]]);
writeFileSync(new URL("fixtures/sdk-delayed.abi", lab), getBytes(data));
console.log("Checked E86, the two steps for T89, simulated reads and CLI calls. Prepared work/delayed.");
