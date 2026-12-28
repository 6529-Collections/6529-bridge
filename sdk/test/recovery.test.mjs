import assert from "node:assert/strict";
import test from "node:test";
import { dataLength, dataSlice } from "ethers/utils";
import { Bridge, ZERO, advanceRecovery, bridgeAbi, decimalJSON, prepareRecovery, recoveryAbi, recoveryRoute,
  recoveryScope, splitRecoveryLinks, verifyValue } from "../dist/index.js";
import { command } from "../dist/commands.js";
import { resumeRecovery } from "../dist/examples/client.js";
import { recovery, recoveryClock } from "../examples/recovery.mjs";
import { interrupted } from "./interrupted.mjs";
import { addr, caps, digest, harness, included } from "./provider.mjs";

const trial = recovery(addr("11"));
const { input, bootstrap, from, target, links, points, actions, route, statuses, query, value } = trial;
const scope = statuses[0].scope;
const publication = { from, target, bootstrap, evidence: actions[2].evidence };

test("a fresh reader can resume each handover and only the endpoint is published", async () => {
  assert.deepEqual(route.days, [20746, 20747, 20748]);
  for (const [i, expected] of statuses.entries()) {
    const { fixture, provider, deployment } = harness(publication);
    Object.assign(fixture, { state: expected.published, recovery: expected, query, value });
    const client = new Bridge(provider, deployment);
    const status = await client.recovery(route.days);
    assert.deepEqual(status.days, expected.days);
    assert.equal(status.publishedThrough, i === 3 ? 20748 : 20746);
    assert.equal(status.published.height, i === 3 ? 576n : 0n);
    assert.equal(status.days[2].authorized, i === 3 ? target.rosterRoot : null);
    assert.equal(status.days[2].installed, i >= 2 ? target.rosterRoot : null);
    assert.equal(status.days[2].progress?.height, i === 2 ? 552n : undefined);
    const step = route.next(status);
    assert.deepEqual(step, actions[i]);
    if (i === 1) assert.deepEqual(await resumeRecovery(client, input), step);
    if (step.kind === "prepare") {
      assert.equal("target" in step || "evidence" in step, false);
      assert.equal(step.prior, points[i].blockRoot);
    }
    const snapshot = await client.snapshot();
    if (i !== 3) await assert.rejects(snapshot.read(query), /different checkpoint/);
    else assert.equal(await snapshot.read(query), value);
    if (step.kind === "advance") {
      const preview = await client.preview({ ...step, operator: addr("c3") }, caps);
      assert.equal(preview.transaction.data, step.data);
      assert.deepEqual(preview.next, target);
    }
    assert.equal(fixture.transferred.length, 0);
  }
  assert.equal(verifyValue(target, trial.row.key, trial.row.stateProof), value);
  assert.throws(() => verifyValue(points[1], trial.row.key, trial.row.stateProof));
});

test("scope commits to the exact deployed instance and the complete published state", async () => {
  const { fixture, provider, deployment } = harness(publication);
  const bridge = new Bridge(provider, deployment);
  for (const wrong of [
    recoveryScope(31337n, addr("22"), bootstrap, from),
    recoveryScope(31337n, addr("11"), digest("ab"), from),
    recoveryScope(31337n, addr("11"), bootstrap, { ...from, continuation: digest("aa") }),
    statuses[3].scope,
  ]) {
    fixture.recovery = { ...statuses[0], scope: wrong };
    await assert.rejects(bridge.recovery(route.days), /Recovery scope/);
  }
  assert.throws(() => recoveryScope(1n, addr("11"), bootstrap, from), /local only/);
  fixture.recovery = statuses[0];
  await assert.rejects(bridge.recovery([20747, 20747]), /Duplicate/);
  await assert.rejects(bridge.recovery([20764]), /schedule/);
  fixture.state = target;
  await assert.rejects(bridge.recovery(route.days), /Recovery scope/);
});

test("the local CLI encodes exactly one compact link per step and rejects combined evidence", () => {
  assert.deepEqual(links, splitRecoveryLinks(input.links));
  for (const [i, link] of links.entries()) {
    const kind = i < 2 ? "prepare" : "advance";
    const result = JSON.parse(command(["recover", "FILE", scope, kind], () => decimalJSON({ link })));
    assert.equal(result.kind, kind);
    assert.equal(result.data, actions[i].data);
    assert.equal(result.value, "0");
    assert.equal(dataLength(result.data), [36996, 34468, 36260][i]);
    if (kind === "prepare") {
      const [tag, one] = recoveryAbi.decodeFunctionData(kind, result.data);
      assert.equal(tag, scope);
      assert.equal(one.length, 1);
    } else {
      const [evidence] = bridgeAbi.decodeFunctionData(kind, result.data);
      assert.equal(dataSlice(evidence, 0, 32), scope);
      assert.equal(dataSlice(evidence, 32), link);
    }
  }
  assert.throws(() => prepareRecovery(scope, links[2]), /single roster/);
  assert.throws(() => prepareRecovery(scope, input.links), /single roster/);
  assert.throws(() => advanceRecovery(scope, input.links), /single final/);
  assert.throws(() => advanceRecovery(ZERO, links[2]), /nonzero/);
  assert.throws(() => splitRecoveryLinks(links[2] + "00"), /Noncanonical/);
  assert.throws(() => recoveryRoute({ ...input, slotMs: 30000 }), /calendar/);
  assert.throws(() => recoveryRoute({ ...input, destination: digest("ef") }), /destination/);
});

test("a competing shorter publication clears staged authority even with both lists cached", async () => {
  const shorter = points[0];
  const { current, resumed } = interrupted(trial);
  const { fixture, deployment, provider } = harness(publication);
  Object.assign(fixture, { recovery: current, state: shorter });
  const bridge = new Bridge(provider, deployment);
  const step = route.next(await bridge.recovery(route.days));
  assert.equal(step.kind, "prepare");
  assert.equal(step.day, 20748);
  const [tag, [link]] = recoveryAbi.decodeFunctionData("prepare", step.data);
  assert.notEqual(tag, scope);
  assert.equal(tag, current.scope);
  assert.deepEqual([link[3].length, link[4].length], [0, 0]);
  fixture.recovery = resumed;
  const publish = route.next(await bridge.recovery(route.days));
  assert.equal(publish.kind, "advance");
  assert.equal(dataSlice(publish.evidence, 0, 32), current.scope);
  assert.equal(publish.from.blockRoot, shorter.blockRoot);
});

test("progress disagreement, absent predecessors and uncommitted authority stop recovery", async () => {
  const { fixture, deployment, provider } = harness(publication);
  const client = new Bridge(provider, deployment);
  const status = structuredClone(statuses[2]);
  fixture.recovery = status;
  status.publishedThrough = 20748;
  await assert.rejects(client.recovery(route.days), /Different published day/);
  status.publishedThrough = 20746;
  status.days[0].authorized = digest("aa");
  await assert.rejects(client.recovery(route.days), /Different published roster/);
  status.days[0].authorized = from.rosterRoot;
  status.days[2].authorized = target.rosterRoot;
  await assert.rejects(client.recovery(route.days), /Unpublished authorization/);
  status.days[2].authorized = null;
  status.days[1].progress.root = digest("da");
  assert.throws(() => route.next(status), /Different prepared path/);
  status.days[1].progress.root = points[0].blockRoot;
  status.days[1].installed = digest("cc");
  await assert.rejects(client.recovery(route.days), /Different cached roster/);
  status.days[1].installed = null;
  status.days[1].progress.height = 0n;
  await assert.rejects(client.recovery(route.days), /Inconsistent preparation/);
  status.days[0].authorized = null;
  assert.throws(() => route.next(status), /Missing predecessor/);
  const outside = { ...statuses[0], published: { ...from, blockRoot: digest("cd") } };
  assert.throws(() => route.next(outside), /outside route/);
  const missing = structuredClone(statuses[2]);
  missing.days[2].installed = null;
  assert.throws(() => route.next(missing), /Missing current list/);
});

test("a Prepared log alone cannot satisfy a publication receipt", async () => {
  const { provider, deployment, fixture, update, hash } = included(publication);
  const client = new Bridge(provider, deployment);
  const [advanced] = fixture.receipt.logs;
  const stage = actions[1];
  const raw = recoveryAbi.encodeEventLog(recoveryAbi.getEvent("Prepared"),
    [scope, stage.day, stage.prior, stage.roster]);
  fixture.receipt.logs = [{ ...advanced, ...raw }];
  await assert.rejects(client.receipt(hash, update), /Missing exact advancement/);
  fixture.receipt.logs = [advanced];
  assert.equal((await client.receipt(hash, update)).status, "finalized");
  fixture.transaction.input = stage.data;
  await assert.rejects(client.receipt(hash, update), /Unexpected relay transaction/);
});

test("RecoveryClock exposes the same origin getters under its own pin and calendar", async () => {
  const clock = recoveryClock(addr("11"));
  const { provider, deployment, fixture } = harness(clock);
  fixture.recovery = { scope: clock.scope, publishedThrough: 20746, days: [
    { day: 20746, authorized: clock.from.rosterRoot }, { day: 20747 },
  ] };
  const status = await new Bridge(provider, deployment).recovery([20746, 20747]);
  assert.equal(status.published.blockRoot, clock.from.blockRoot);
  assert.equal(status.published.height, 0n);
  assert.notEqual(status.scope, scope);
  assert.equal(status.days[0].installed, null);
  assert.equal(status.days[0].authorized, clock.from.rosterRoot);
  assert.equal(status.days[1].progress, null);
  assert.throws(() => route.next(status), /Different recovery verifier or network/);
});
