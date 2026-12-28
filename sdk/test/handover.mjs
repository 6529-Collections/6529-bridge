// Local sender failover and TDH eligibility with the same Bridge and StateFacts APIs.
import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { AbiCoder } from "ethers/abi";
import { sha256 } from "ethers/crypto";
import { dataLength, getBytes } from "ethers/utils";
import { Bridge, FINALIZED, decimalJSON, delivery, factsAbi, verifyBundle, walletStanding } from "../dist/index.js";
import { command } from "../dist/commands.js";
import { delayedLink } from "../examples/delayed.mjs";
import { decision, handover } from "../examples/handover.mjs";
import { delayLab } from "./delay-lab.mjs";
import { addr, caps, harness, included } from "./provider.mjs";

const { wallet, policy, steps } = handover();
const [old, next, changed] = steps;
assert.deepEqual(steps.map(s => s.target.height), [2477n, 2531n, 2741n]);
assert.deepEqual(steps.map(s => s.tdh.cycle), [20746, 20746, 20747]);
assert.deepEqual(steps.map(s => s.tdh.standing.walletTDH), [25663n, 25663n, 26444n]);
assert.deepEqual(steps.map(s => s.decision), ["below minimum", "wrong TDH day or rule", "eligible"]);
assert.deepEqual(steps.map(s => dataLength(s.update.data)), [55012, 36036, 33060]);
assert.deepEqual(steps.map(s => s.update.digest), [
  "0x4cfc8ae604d821bccd745460665481bdc7649dc6d3e05810e9d9065368e59718",
  "0x98ddccc55c68e52af0f0d51c173a6b02eabd6c7144b3281aff4b7f53e4fc7aef",
  "0xca1baf70b32851b71c0f4fc3a3aab48872a1370ba749c263766f3cddb74c4325",
]);
// These are the independent observer's three call hashes, including the
// exact request at 2741 even though the shortened update starts at 2531.
assert.deepEqual(steps.map(s => sha256(s.query.data)), [
  "0xae72104bcc8f4153835857598247fbd2d0aa5809f0e735cf5e389d55a6df974e",
  "0x2d42b571dbdd2929cc7fe15350ed5b553711cc76b402321528ab27e7d6fd759a",
  "0xa0cd219906b22eac908b10b043307a2bd24ea0101f87b3ba1dfa26c711e8925c",
]);
assert.deepEqual(old.roster.map(r => r[6]), [1n, 1n, 1n, 1n, 1n, 1n]);
assert.deepEqual(next.roster.map(r => r[6]), [18453n, 21357n, 22681n, 16715n, 15603n, 18655n]);
assert.equal(decision(changed.target, changed.tdh, changed.target.nativeTimeMs + policy.maxAgeMs), "eligible");
assert.equal(decision(changed.target, changed.tdh, changed.target.nativeTimeMs + policy.maxAgeMs + 1n),
  "outside time limit");
assert.throws(() => walletStanding(changed.bundle, wallet, next.leaf), /Wrong wallet opening/);
assert.throws(() => walletStanding(changed.bundle, addr("55"), changed.leaf), /Wrong wallet opening/);

for (const s of steps) {
  const { target, claim, tdh } = s;
  const args = ["claim", target.network, target.blockRoot, String(target.epoch)];
  const read = () => decimalJSON(claim);
  assert.equal(JSON.parse(command(["fact", ...args, "tdh", wallet], read)).data, s.query.data);
  assert.equal(JSON.parse(command(["app", ...args, "mint", wallet], read)).data, s.mint);
  assert.equal(tdh.standing.identityTDH, tdh.standing.walletTDH);

  // A fresh sender can reconstruct identical calldata without a new vote.
  const mock = harness(s);
  const bridge = new Bridge(mock.provider, mock.deployment);
  const a = await bridge.preview(mock.update, caps);
  const b = await bridge.preview({ ...mock.update, operator: addr("77") }, caps);
  assert.notEqual(a.transaction.from, b.transaction.from);
  assert.equal(a.transaction.data, b.transaction.data);
  assert.equal(a.transaction.data, s.update.data);
  Object.assign(mock.fixture, { state: target, ...tdh });
  const snapshot = await bridge.snapshot();
  const observed = await snapshot.read(s.query);
  assert.equal(observed.walletTDH, tdh.standing.walletTDH);
  for (const other of steps.filter(other => other !== s)) {
    await assert.rejects(snapshot.read(other.query), /different checkpoint/);
    assert.throws(() => verifyBundle(target, other.claim), /Checkpoint mismatch/);
  }
  await assert.rejects(bridge.preview(mock.update, caps), /Checkpoint mismatch/);
  assert.equal(mock.fixture.transferred.length, 0);
}
const rpc = included({ ...changed, operator: addr("77") });
const client = new Bridge(rpc.provider, rpc.deployment);
const receipt = () => client.receipt(rpc.hash, rpc.update);
assert.equal((await receipt()).currentAtBlockEnd, true);
rpc.fixture.transaction.to = addr("44");
await assert.rejects(receipt(), /Unexpected relay transaction/);

const abi = AbiCoder.defaultAbiCoder();
const altered = abi.decode([delayedLink], next.evidence)[0].toArray(true);
altered[3][0][6] = 1n; // A weight from the earlier day.
const wrongRoster = delivery(abi.encode([delayedLink], [altered])).data;
const oldProof = factsAbi.decodeFunctionData("walletTdh", next.query.data)[2];
const wrongState = factsAbi.encodeFunctionData("walletTdh", [changed.target.blockRoot, wallet, oldProof]);
const samples = steps.map(s => {
  const { cycle, ruleId, standing } = s.tdh;
  const answer = factsAbi.encodeFunctionResult("walletTdh", [cycle, ruleId, standing]);
  assert.equal(s.query.decode(answer).walletTDH, standing.walletTDH);
  return [s.target, s.nowMs / 1000n, s.update.data, s.ancestry.data, s.query.data, answer, s.mint];
});
const type = "(bytes32,address,bytes32,uint64,uint64,uint32,(" + FINALIZED
  + ",uint64,bytes,bytes,bytes,bytes,bytes)[3],bytes,bytes)";
const data = abi.encode([type], [[old.bootstrap, wallet, policy.ruleId, policy.minWalletTdh,
  policy.maxAgeMs, policy.maxDayLag, samples, wrongRoster, wrongState]]);
const { lab, copy } = delayLab("handover", "SdkHandover");
copy("fixtures/r19/compact/delay-pair-362.abi");
copy("src/AssetTokens.sol");
copy("test/r19/state/Examples.sol");
writeFileSync(new URL("fixtures/sdk-handover.abi", lab), getBytes(data));
console.log("Matched three observer reads, two senders and the changed TDH. Prepared work/handover.");
