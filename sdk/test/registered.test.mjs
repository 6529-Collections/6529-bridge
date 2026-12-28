import assert from "node:assert/strict";
import test from "node:test";
import { keccak256 } from "ethers/crypto";
import { dataLength } from "ethers/utils";
import {
  Bridge, bridgeAbi, decimalJSON, delivery, facts, factsAbi, keys, ratingTotal, verifyPaths, verifyValue,
} from "../dist/index.js";
import { command } from "../dist/commands.js";
import { registered } from "../examples/registered.mjs";
import { caps, digest, harness, included } from "./provider.mjs";

const trial = registered();
const { from, target, query, row, evidence, value, principal } = trial;
const latest = state => bridgeAbi.encodeFunctionResult("latest", [state]);
const expected = "0x07040001000000000000000000000000000000240000000000000001";

test("the registration and incoming roster are separate proofs under the old finalized root", () => {
  assert.equal(trial.observedAt, 280n);
  const rows = trial.registration.proofs;
  assert.deepEqual(rows.map(r => r.key), ["0x0c280000510b", "0x0c170000510b"]);
  const registration = trial.registration.get(rows[0].key).value;
  const roster = trial.registration.get(rows[1].key).value;
  assert.ok(registration.startsWith("0x0c280001") && roster.startsWith("0x0c170001"));
  assert.throws(() => verifyValue(target, rows[0].key, rows[0].stateProof));
  assert.throws(() => verifyValue(from, rows[1].key, rows[0].stateProof));
});

test("registered trial 02 retains ordinary v3 checkpoints, direct delivery and raw state reads", async () => {
  assert.equal(trial.bootstrap, "0xac8674885a54ed3e873f67274f66f8200a6304d4bda438beb4a47d8c80c1fef4");
  assert.deepEqual([from.epoch, from.height, from.rule], [33n, 264n, 1]);
  assert.deepEqual([target.epoch, target.height, target.rule], [37n, 296n, 2]);
  assert.notEqual(from.rosterRoot, target.rosterRoot);
  assert.notEqual(from.scheduleRoot, target.scheduleRoot);
  assert.notEqual(from.continuation, target.continuation);
  const call = delivery(evidence);
  assert.equal(dataLength(call.data), 78500);
  assert.equal(call.digest, "0x851f79c7c38984cfdefe24cd7b219dbbd9670b56bf73ccb547f98e260a4e0c08");
  assert.equal(dataLength(query.data), 1028);
  assert.equal(keccak256(query.data), "0x51f7b2db1799b734473c9fb3fb5dca501740ac5a659c6bf580cdf2d0cc666450");
  assert.equal(value, expected);
  assert.deepEqual(trial.nic, { score: 36n, raters: 1n });
  assert.equal(verifyValue(target, row.key, row.stateProof), expected);
  const { fixture, provider, deployment, update } = harness(trial);
  const bridge = new Bridge(provider, deployment);
  await assert.rejects((await bridge.snapshot()).read(query), /different checkpoint/);
  const preview = await bridge.preview(update, caps);
  assert.deepEqual(preview.next, target);
  assert.equal(preview.transaction.data, call.data);
  Object.assign(fixture, { state: target, query, value });
  assert.equal(await (await bridge.snapshot()).read(query), expected);
  assert.equal(fixture.transferred.length, 0);
});

test("the raw rule 2 proof grants no typed rating support and never opens under another checkpoint", async () => {
  const verified = verifyPaths(target, [row], [row.key]);
  const nic = { matter: "nic" };
  assert.throws(() => ratingTotal(verified, principal, nic), /Unsupported rating rule/);
  assert.throws(() => facts.rating(verified, principal, nic), /Unsupported rating rule/);
  assert.throws(() => verifyPaths(from, [row], [row.key]));
  assert.throws(() => verifyValue(target, keys.rating(digest("ab"), nic), row.stateProof));
  assert.throws(() => query.decode(factsAbi.encodeFunctionResult("value", [false, "0x"])));
  const { fixture, deployment, provider, update } = harness(trial);
  const v1 = new Bridge(provider, { ...deployment, verifierVersion: 1 });
  await assert.rejects(v1.snapshot(), /Unexpected source or verifier/);
  const wrong = new Bridge(provider, { ...deployment, bootstrap: digest("56") });
  await assert.rejects(wrong.preview(update, caps), /Wrong bridge anchor/);
  fixture.state = target;
  await assert.rejects(new Bridge(provider, deployment).preview(update, caps), /Checkpoint mismatch/);
  assert.equal(fixture.transferred.length, 0);
});

test("a registered proof and latest() projection use the same offline CLI as other verifiers", () => {
  const contents = { UPDATE: decimalJSON({ evidence }), PROOF: decimalJSON(row), LATEST: latest(target), OLD: latest(from) };
  const read = file => contents[file];
  const result = JSON.parse(command(["path", "PROOF", "LATEST", row.key], read));
  assert.deepEqual(result, { blockRoot: target.blockRoot, key: row.key, value: expected, data: query.data });
  assert.equal(JSON.parse(command(["update", "UPDATE"], read)).data, delivery(evidence).data);
  assert.throws(() => command(["path", "PROOF", "OLD", row.key], read));
  assert.throws(() => command(["path", "PROOF", "LATEST", "0x0704"], read));
});

test("the injected provider matches the v3 delivery and event to the exact claimed checkpoint", async () => {
  const { deployment, fixture, update, provider, hash } = included(trial);
  const bridge = new Bridge(provider, deployment);
  const check = () => bridge.receipt(hash, update);
  const result = await check();
  assert.equal(result.status, "finalized");
  assert.equal(result.digest, delivery(evidence).digest);
  assert.ok(result.gasCostWei > 0n);
  assert.equal(result.currentAtBlockEnd, true);
  fixture.final = { number: "0x1f", hash: digest("56") };
  assert.equal((await check()).status, "included");
  const event = fixture.receipt.logs[0];
  const old = bridgeAbi.encodeEventLog(bridgeAbi.getEvent("Advanced"),
    [from.blockRoot, from.height, from.stateRoot, from.nativeTimeMs]);
  fixture.receipt.logs = [{ ...event, ...old }];
  await assert.rejects(check(), /Missing exact advancement/);
  fixture.receipt.logs = [event];
  fixture.transaction.input = delivery(evidence + "00").data;
  await assert.rejects(check(), /Unexpected relay transaction/);
  assert.equal(fixture.transferred.length, 0);
});
