import assert from "node:assert/strict";
import test from "node:test";
import { keccak256 } from "ethers/crypto";
import { dataLength } from "ethers/utils";
import { Bridge, bridgeAbi, decimalJSON, delivery, facts, verifyPaths, verifyValue } from "../dist/index.js";
import { command } from "../dist/commands.js";
import { rotation, rotationPin } from "../examples/rotation.mjs";
import { addr, caps, harness, included } from "./provider.mjs";

const { plan, checkpoints, steps } = rotation();
const [origin, old, current, end] = checkpoints;
const [first, second, third] = steps;
const updates = [
  [73348, "0x453fba9cfc5138477ca0e0f13dd2f1d1b0c9af834af33bb3d076981d5108ea55"],
  [95972, "0x11582fe29ef28cab0e66c0200209a87512d5bf273de5b6a163f28487a6617d8f"],
  [83460, "0xa2eaa354b35e3a4b65063c43b8e71b9605ae9be20b1e5801077637ee4d980274"],
];
const queries = [
  "0xd49e08f40381bb7a1086c41e95ca74f8d1dca14ce2485c6f1810eadb7ec43366",
  "0x0d82f47cabc64085581b45570dbb2ff2e5e33e42e0f8be5582d956753c3c18d7",
];
// The in-memory provider uses placeholder code. The optional Forge run
// independently binds the SDK to actual compiled and deployed helper classes.
const bootstrap = rotationPin(plan, "0x6001", "0x6002");
const latest = state => bridgeAbi.encodeFunctionResult("latest", [state]);

test("trial 03 follows the fixing block, rotation and retained history in order", () => {
  assert.deepEqual(checkpoints.map(c => [c.height, c.epoch, c.rule, c.verifierVersion]), [
    [264n, 33n, 1, 5], [552n, 69n, 2, 5], [584n, 73n, 3, 5], [592n, 74n, 3, 5],
  ]);
  assert.deepEqual(steps.map(s => s.from), [origin, old, current]);
  assert.deepEqual(steps.map(s => s.target), [old, current, end]);
  assert.equal(new Set(checkpoints.map(c => c.continuation)).size, 4);
  assert.equal(new Set(checkpoints.map(c => c.rosterRoot)).size, 3);
  assert.equal(new Set(checkpoints.map(c => c.scheduleRoot)).size, 3);
  assert.deepEqual([first.duty, second.duty].map(d => [d.day, d.slot, d.count, d.totalWeight]), [
    [20747, 288n, 6, 106500n], [20748, 576n, 5, 90000n],
  ]);
  for (const { from, target, duty } of [first, second]) {
    assert.equal(duty.rosterRoot, target.rosterRoot);
    assert.equal(duty.paths.block.blockRoot, from.blockRoot);
    assert.equal(duty.paths.proofs.length, 2);
    for (const row of duty.paths.proofs) {
      assert.throws(() => verifyValue(target, row.key, row.stateProof));
    }
  }
});

test("direct CLI updates keep all three verifier-specific evidence tags intact", () => {
  for (const [i, { evidence }] of steps.entries()) {
    const call = delivery(evidence);
    const cli = JSON.parse(command(["update", "FILE"], () => decimalJSON({ evidence })));
    assert.deepEqual([dataLength(call.data), call.digest], updates[i]);
    assert.deepEqual([cli.data, cli.digest], [call.data, call.digest]);
    assert.equal(bridgeAbi.decodeFunctionData("advance", cli.data)[0], evidence);
  }
});

test("NIC 36/1 requires distinct old and new proofs and cannot be carried to the last checkpoint", () => {
  assert.equal(first.claim.row.key, second.claim.row.key);
  assert.notEqual(first.claim.row.stateProof, second.claim.row.stateProof);
  assert.equal(third.claim, undefined);
  for (const [i, { target, claim }] of [first, second].entries()) {
    const { row, query, value } = claim;
    assert.equal(value, "0x07040001000000000000000000000000000000240000000000000001");
    assert.deepEqual(claim.nic, { score: 36n, raters: 1n });
    assert.equal(keccak256(query.data), queries[i]);
    const paths = verifyPaths(target, [row], [row.key]);
    assert.throws(() => facts.rating(paths, claim.principal, { matter: "nic" }), /Unsupported rating rule/);
    const read = c => command(["path", "PROOF", "LATEST", row.key],
      file => file === "PROOF" ? decimalJSON(row) : latest(c));
    assert.deepEqual(JSON.parse(read(target)), { blockRoot: target.blockRoot, key: row.key, value, data: query.data });
    for (const other of checkpoints) {
      if (other !== target) assert.throws(() => read(other));
    }
  }
});

test("v5 previews and reader calls follow each exact checkpoint and reject replay", async () => {
  const { provider, deployment, fixture } = harness({ ...first, bootstrap });
  const bridge = new Bridge(provider, deployment);
  for (const [i, step] of steps.entries()) {
    const update = { ...step, operator: addr(["b2", "c3", "a1"][i]) };
    fixture.next = step.target;
    if (step.claim) await assert.rejects((await bridge.snapshot()).read(step.claim.query), /different checkpoint/);
    const preview = await bridge.preview(update, caps);
    assert.deepEqual(preview.next, step.target);
    assert.equal(preview.transaction.data, delivery(step.evidence).data);
    fixture.state = step.target;
    await assert.rejects(bridge.preview(update, caps), /Checkpoint mismatch/);
    const snapshot = await bridge.snapshot();
    if (step.claim) {
      Object.assign(fixture, { query: step.claim.query, value: step.claim.value });
      assert.equal(await snapshot.read(step.claim.query), step.claim.value);
    }
    if (i) await assert.rejects(snapshot.read(steps[i - 1].claim.query), /different checkpoint/);
  }
  assert.equal(fixture.transferred.length, 0);
});

test("rotation receipts bind all three senders, the exact calls and both helper roles", async () => {
  assert.throws(() => rotationPin(plan, "0x", "0x6002"));
  for (const [i, step] of steps.entries()) {
    const operator = addr(["b2", "c3", "a1"][i]);
    const { provider, deployment, fixture, hash, update } = included({ ...step, bootstrap, operator });
    const bridge = new Bridge(provider, deployment);
    const result = await bridge.receipt(hash, update);
    assert.equal(result.status, "finalized");
    assert.equal(result.currentAtBlockEnd, true);
    assert.equal(result.digest, updates[i][1]);
    assert.ok(result.gasCostWei > 0n);
    const wrong = new Bridge(provider, { ...deployment, bootstrap: rotationPin(plan, "0x6002", "0x6001") });
    await assert.rejects(wrong.receipt(hash, update), /Wrong bridge anchor/);
    fixture.transaction.input = delivery(steps[(i + 1) % 3].evidence).data;
    await assert.rejects(bridge.receipt(hash, update), /Unexpected relay transaction/);
    assert.equal(fixture.transferred.length, 0);
  }
});
