// Recreate a PairRecord candidate from native inputs before reading any delivery report.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { AbiCoder } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { concat, dataLength, toBeHex } from "ethers/utils";
import {
  SET_RECORD_OBSERVATION, encodePairRecordPublication, pairRecordAbi, setRecordAbi, setRecordKey,
} from "../dist/index.js";

assert.equal(process.argv.length, 5, "Expected sealed directory, openings and one-call delivery");
const [directory, openings, report] = process.argv.slice(2);
const seal = "5d3e94063efebc8ce4f423a0bbf461973698d446a97e6efb7976a5b1d7160ec0";
function read(file, expected) {
  const data = readFileSync(file);
  assert.equal(createHash("sha256").update(data).digest("hex"), expected);
  return JSON.parse(data.toString("utf8"));
}
const pins = read(resolve(directory, "CLOSED.json"), seal).sha256;
const load = name => read(resolve(directory, name), pins[name]);
const wire = read(openings, "85a72b9b61b9cbfdb1d2eb53ec2e4d5a1c99db64e98fb9bd30a22c0bf7eb3fa5");
const { actionPlan, activationMs, network, scheduleRoot } = load("profile.json");
const states = load("history/states.json");
const rosters = load("history/rosters.json");
const { proposalId, eventId } = load("history/transactions.json")[0];
const key = setRecordKey(network, proposalId);
const slot = 5776, day = 20766, prior = states[5736], state = states[slot];
const roster = d => rosters.find(row => row.day === d);
function weights(d) {
  return concat(roster(d).entries.map(({ weight, first, active }) =>
    concat([toBeHex(weight, 8), toBeHex(Number(first) + 2 * Number(active), 1)])));
}
const proof = (n, k) => load("history/open-" + n + ".json")[k].proof;
const time = n => BigInt(activationMs + n * 300000);
const now = time(slot + 23) / 1000n + 60n;
const pin = {
  network, scheduleRoot, previous: prior.root, selected: state.root, chainId: 31337n, verifierVersion: 24,
};
const candidate = {
  selected: {
    network, blockRoot: state.root, stateRoot: state.stateRoot, epoch: state.epoch, slot,
    height: state.height, nativeTimeMs: time(slot), rule: state.ruleVersion, scheduleRoot,
    rosterRoot: roster(day).root, continuation: states[slot + 16].root, verifierVersion: 24,
  },
  realizedAt: slot + 16, supportedThrough: slot + 23, votingRoster: roster(day).root,
};
const evidence = {
  observation: AbiCoder.defaultAbiCoder().encode([SET_RECORD_OBSERVATION], [candidate]), stateProof: proof(slot, key),
  plan: proof(prior.slot, "0x0c29" + toBeHex(day, 4).slice(2)),
  roster: proof(prior.slot, "0x0c17" + toBeHex(day, 4).slice(2)), weights: weights(day), link: wire.bundle,
};
const prepare = (p = pin, e = evidence, when = now) =>
  encodePairRecordPublication(p, e, proposalId, actionPlan.payload, when);
const data = prepare();
const digest = keccak256(data);
assert.equal(dataLength(data), 37092);
assert.equal(digest, "0x9bf690f40934db418adf0ee7d5a9f7d9ee6617a54247dfe88077641e6c8ad6e5");
for (const change of [{ chainId: 1n }, { verifierVersion: 20 }, { previous: states[5735].root },
  { selected: states[5800].root }, { selected: pin.previous }]) {
  assert.throws(() => prepare({ ...pin, ...change }));
}
for (const change of [{ weights: weights(day - 1) }, { link: "0x" }, { plan: evidence.roster },
  { roster: evidence.plan }, { stateProof: proof(5800, key) }]) {
  assert.throws(() => prepare(pin, { ...evidence, ...change }));
}
assert.throws(() => prepare(pin, evidence, time(5771) / 1000n), /future/);
assert.throws(() => prepare(pin, evidence, (BigInt(actionPlan.validUntilMs) + 999n) / 1000n), /window/);

const baseline = read(report, "235442fa1b4384092a29c043faa4a396b8fc089611c8d1de69d3545188f688b0");
assert.equal(baseline.profile, pins["profile.json"]);
assert.equal(baseline.seal, seal);
assert.equal(baseline.event, eventId);
assert.equal(baseline.pin, "0x425fef9821de7683c09be22acdb0483f43a83a29eeb16c3ddf32984aa45dd90a");
const [request, observed, id, payload, opening] = pairRecordAbi.decodeFunctionData("publish", data);
const consume = setRecordAbi.encodeFunctionData("consume", [observed, id, payload, opening]);
const variant = (q, o, v, path) => pairRecordAbi.encodeFunctionData("publish", [q, o, id, v, path]);
const wrongWeights = { ...request.toObject(), weights: weights(day - 1) };
const later = { ...candidate, supportedThrough: slot + 24 };
const changes = [
  [data, "NotUsable()"],
  [variant(request, observed, "0x" + "02".repeat(32), opening), "WrongAction()"],
  [variant(wrongWeights, observed, payload, opening), "InvalidWeights()"],
  [variant(request, later, payload, opening), "Unavailable()"],
  [variant(request, observed, payload, proof(5800, key)), "WrongBlock()"],
];
for (const mode of ["single", "ready", "published"]) {
  const s = baseline.runs[mode];
  assert.equal(s.destination.chainId, 31337);
  assert.equal(s.destination.addresses.RecordReceiver, actionPlan.receiver);
  assert.equal(s.runtime.PairRecord, "0x66355739e37ac8cb536a994f25cb114961cdea1eda96152cee7dae239eea9e85");
  assert.equal(s.runtime.PairDelivery, "0x34cbfabf3c040c704a71a0b67ff1ba6298f8523bc13b83516d35812949493f2b");
  assert.equal(s.proposed, digest);
  assert.equal(s.observations[0].abi, evidence.observation);
  const attempts = s.receipts.filter(r => r.action === "PairRecord.publish");
  const wanted = mode === "single" ? [...changes] : [];
  if (mode !== "published") wanted.push([data, null]);
  wanted.push([data, "Stale()"]);
  assert.deepEqual(attempts.map(t => [t.calldata, t.size, t.refused, t.accepted]),
    wanted.map(([raw, why]) => [keccak256(raw), dataLength(raw), why, why === null]));
  const saved = s.receipts.find(r => r.tx === s.delivered);
  assert.ok(saved.accepted);
  assert.equal(saved.calldata, mode === "published" ? keccak256(consume) : digest);
  assert.equal(saved.action, mode === "published" ? "RecordReceiver.consume" : "PairRecord.publish");
  console.log(mode, saved.action, saved.size, "bytes", saved.gas, "gas", saved.calldata);
}
