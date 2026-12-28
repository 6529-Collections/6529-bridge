import assert from "node:assert/strict";
import test from "node:test";
import { AbiCoder } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { dataLength, dataSlice, getBytes, hexlify } from "ethers/utils";
import {
  SET_RECORD_OBSERVATION, ZERO, decimalJSON, decodeSetRecordInspection, encodeSetRecord, finalizedState, setRecordAbi,
  setRecordKey, verifySetRecord, verifySetRecordV24, verifyValue,
} from "../dist/index.js";
import { command } from "../dist/commands.js";
import { setRecordExample } from "../examples/set-record.mjs";

const examples = [0, 1, 2].map(setRecordExample);
const [first, second, again] = examples;
const { pins, evidence, row, calls, destinationSeconds } = first;
const { proposalId, payload } = row;

function changed(data, index = 0) {
  const bytes = getBytes(data);
  bytes[index] ^= 1;
  return hexlify(bytes);
}

function check(example, seconds) {
  return verifySetRecord(example.pins, example.evidence, example.row.proposalId, example.row.payload, seconds);
}

test("SetRecord projection on a shared source and destination clock", () => {
  const remaining = examples.map(example => {
    const { row: r } = example;
    const ready = BigInt(r.selected.nativeTimeMs)
      + (BigInt(r.supportedThrough) - BigInt(r.selected.slot)) * 300000n;
    assert.equal(ready % 1000n, 0n);
    const seconds = ready / 1000n;
    if (example === first) {
      assert.equal(check(example, seconds).record, r.value);
      assert.equal(check(example, seconds + 599n).record, r.value);
      assert.throws(() => check(example, seconds + 600n), /validity window/);
    } else {
      assert.throws(() => check(example, seconds), /validity window/);
    }
    return BigInt(r.validUntilMs) - ready;
  });
  assert.deepEqual(remaining, [600000n, -1799999n, -1800000n]);
  assert.equal(first.row.value, again.row.value);
  assert.notEqual(first.row.selected.blockRoot, again.row.selected.blockRoot);
});

test("SetRecord matches all three Python records, observations and simulated Ethereum inputs", () => {
  for (const { row: r, evidence: e, calls: c, fixture: f } of examples) {
    const a = encodeSetRecord(r.selected.network, r.proposalId, r.payload,
      BigInt(r.issuedAtMs), BigInt(r.validFromMs), BigInt(r.validUntilMs));
    assert.equal(a.key, r.key);
    assert.equal(a.key, setRecordKey(r.selected.network, r.proposalId));
    assert.equal(a.eventId, r.eventId);
    assert.equal(a.authorityId, f.authorityId);
    assert.equal(a.actionType, f.actionType);
    assert.equal(a.policyHash, f.policyHash);
    assert.equal(a.typeHash, f.typeHash);
    assert.equal(a.chainId, 31337n);
    assert.equal(a.to, f.receiver);
    assert.equal(a.bodyHash, r.actionHash);
    assert.equal(dataLength(a.record), 280);
    assert.equal(a.record, r.value);
    assert.equal(c.record, r.value);
    assert.equal(c.value, 0n);
    assert.equal(c.usage, "unknown");
    assert.equal(c.observationHash, r.observationHash);
    assert.equal(keccak256(e.observation), r.observationHash);
    assert.equal(keccak256(c.consumeData), r.transactionInputHash);
    assert.equal(dataSlice(c.inspectData, 4), dataSlice(c.consumeData, 4));
    const [obs, id, data, proof] = setRecordAbi.decodeFunctionData("inspect", c.inspectData);
    assert.equal(obs.selected.blockRoot, c.blockRoot);
    assert.equal(id, r.proposalId);
    assert.equal(data, r.payload);
    assert.equal(proof, r.proof);
  }
});

test("reusing the root or the event cannot establish whether the receiver used it", () => {
  assert.equal(second.calls.blockRoot, again.calls.blockRoot);
  assert.notEqual(second.calls.eventId, again.calls.eventId);
  assert.notEqual(calls.blockRoot, again.calls.blockRoot);
  assert.equal(calls.eventId, again.calls.eventId);
  assert.equal(calls.record, again.calls.record);
  assert.notEqual(calls.consumeData, again.calls.consumeData);
  assert.equal(again.calls.usage, "unknown");
  for (const used of [false, true]) {
    const result = setRecordAbi.encodeFunctionResult("inspect", [calls.eventId, used]);
    assert.equal(decodeSetRecordInspection(calls.eventId, result), used);
    assert.throws(() => decodeSetRecordInspection(second.calls.eventId, result), /Different SetRecord event/);
    assert.throws(() => decodeSetRecordInspection(calls.eventId, result + "00"));
  }
});

test("destination seconds respect the exact millisecond boundaries, including subsecond endpoints", () => {
  assert.throws(() => check(first, 1792543199n), /future/);
  assert.throws(() => check(first, 1792546499n), /window/);
  assert.deepEqual(check(first, 1792546500n), calls);
  assert.deepEqual(check(again, 1792550999n), again.calls);
  assert.throws(() => check(first, 1792551000n), /window/);
  assert.throws(() => check(second, 1792546500n), /window/);
  assert.deepEqual(check(second, 1792546501n), second.calls);
  assert.deepEqual(check(second, 1792551000n), second.calls);
  assert.throws(() => check(second, 1792551001n), /window/);
  for (const bad of [-1n, 1n << 64n, Number.MAX_SAFE_INTEGER + 1, "0001", "1.5"]) {
    assert.throws(() => check(first, bad));
  }
});

test("SetRecord requires independent archive pins, canonical metadata and the exact state proof", () => {
  const verify = (p, e) => verifySetRecord(p, e, proposalId, payload, destinationSeconds);
  for (const name of ["network", "blockRoot", "scheduleRoot", "commitment"]) {
    assert.throws(() => verify({ ...pins, [name]: changed(pins[name]) }, evidence));
  }
  assert.throws(() => verify({ ...pins, verifierVersion: 19 }, evidence));
  assert.throws(() => verify(pins, { ...evidence, observation: again.evidence.observation }));
  for (const proof of [again.evidence.stateProof, changed(row.proof, 6), row.proof.slice(0, -2),
    row.proof + "00", changed(row.proof, 600)]) {
    assert.throws(() => verify(pins, { ...evidence, stateProof: proof }));
  }
  for (const patch of [{ realizedAt: row.selected.slot }, { supportedThrough: "311" }, { votingRoster: ZERO },
    { selected: { ...row.selected, rule: "19" } }, { selected: { ...row.selected, stateRoot: changed(row.selected.stateRoot) } },
    { selected: { ...row.selected, height: "0" } }, { selected: { ...row.selected, epoch: "0" } }]) {
    const observation = AbiCoder.defaultAbiCoder().encode([SET_RECORD_OBSERVATION], [{ ...row, ...patch }]);
    assert.throws(() => verify({ ...pins, commitment: keccak256(observation) }, { ...evidence, observation }));
  }
  const dirty = changed(evidence.observation, 32 * 12);
  assert.throws(() => verify({ ...pins, commitment: keccak256(dirty) }, { ...evidence, observation: dirty }));
});

test("an authenticated value still needs the right proposal and payload", () => {
  assert.equal(verifyValue(finalizedState(row.selected), row.key, row.proof), row.value);
  for (const [id, data] of [[ZERO, payload], [proposalId, ZERO], [changed(proposalId), payload],
    [proposalId, changed(payload)], [proposalId, payload + "00"]]) {
    assert.throws(() => verifySetRecord(pins, evidence, id, data, destinationSeconds));
  }
  for (const times of [[0n, 1n, 2n], [3n, 1n, 3n], [1n, 3n, 3n], [1n, 2n, 1n << 64n]]) {
    assert.throws(() => encodeSetRecord(pins.network, proposalId, payload, ...times));
  }
});

test("offline set-record CLI separates the proof, trusted pins, requested effect and clock", () => {
  const args = ["set-record", "proof", "pin", proposalId, payload, String(destinationSeconds)];
  const run = (proof = evidence, pin = pins, a = args) => command(a, path => decimalJSON({ proof, pin }[path]));
  assert.equal(run(), decimalJSON(calls));
  assert.throws(() => run({ ...evidence, ...pins }));
  assert.throws(() => run({ ...evidence, destinationSeconds: "1" }));
  assert.throws(() => run({ ...evidence, receiver: calls.to }));
  assert.throws(() => run(evidence, { ...pins, signer: calls.to }));
  assert.throws(() => run(evidence, { ...pins, commitment: ZERO }));
  assert.throws(() => run(evidence, pins, args.slice(0, -1)));
  assert.throws(() => run(evidence, pins, [...args, "extra"]));
});

// Mock archive for parser tests only. The signed trial has its own unmodified
// verifier observations, deployment and Ethereum block pins in set-record-action-c.mjs.
function mockPair() {
  const digest = byte => "0x" + byte.repeat(32);
  const archive = { address: "0x" + "12".repeat(20), runtimeHash: digest("ab") };
  const receiver = { address: calls.to, runtimeHash: digest("ba") };
  const snapshot = { archive, receiver, bootstrap: digest("bc"), ethereumBlock: digest("cd") };
  const context = { ...snapshot, network: pins.network, scheduleRoot: pins.scheduleRoot,
    verifierVersion: 24, chainId: calls.chainId };
  const selected = { ...row.selected, verifierVersion: 24, continuation: digest("ef") };
  const observation = AbiCoder.defaultAbiCoder().encode([SET_RECORD_OBSERVATION], [{ ...row, selected }]);
  const base = { ...pins, commitment: keccak256(observation), verifierVersion: 24 };
  return { context, base, pin: { ...base, ...snapshot }, proof: { ...evidence, observation } };
}

test("SetRecord V24 requires explicit selection, preserving the V20 API and CLI", () => {
  const { context, pin, proof, base } = mockPair();
  const read = (c, p, e) => verifySetRecordV24(c, p, e, proposalId, payload, destinationSeconds);
  const expected = read(context, pin, proof);
  const args = [AbiCoder.defaultAbiCoder().decode([SET_RECORD_OBSERVATION], proof.observation)[0],
    proposalId, payload, proof.stateProof];
  assert.deepEqual(expected, { ...calls, observationHash: pin.commitment,
    inspectData: setRecordAbi.encodeFunctionData("inspect", args),
    consumeData: setRecordAbi.encodeFunctionData("consume", args) });
  assert.deepEqual(check(first, destinationSeconds), calls);
  const cli = ["set-record", "proof", "pin", proposalId, payload, String(destinationSeconds)];
  for (const verifierVersion of [20, 21, 24, 25]) {
    const legacyPin = { ...base, verifierVersion };
    assert.throws(() => verifySetRecord(legacyPin, proof, proposalId, payload, destinationSeconds));
    assert.throws(() => command(cli, path => decimalJSON({ proof, pin: legacyPin }[path])));
    assert.throws(() => read(context, { ...pin, commitment: pins.commitment, verifierVersion }, evidence));
    if (verifierVersion !== 24) {
      assert.throws(() => read({ ...context, verifierVersion }, pin, proof));
      assert.throws(() => read(context, { ...pin, verifierVersion }, proof));
    }
  }
});

test("SetRecord V24 checks the chosen deployment and one independently authenticated snapshot", () => {
  const { context, pin, proof, base } = mockPair();
  const read = (c, p, e) => verifySetRecordV24(c, p, e, proposalId, payload, destinationSeconds);
  assert.throws(() => read(undefined, pin, proof));
  assert.throws(() => read(context, base, proof));
  assert.throws(() => read(context, pin, { ...proof, context }));
  const receiver = { ...context.receiver, address: changed(context.receiver.address) };
  assert.throws(() => read({ ...context, receiver }, { ...pin, receiver }, proof));
  assert.throws(() => read({ ...context, chainId: 1n }, pin, proof));
  for (const field of ["network", "scheduleRoot", "bootstrap", "ethereumBlock"]) {
    const bad = { [field]: changed(context[field]) };
    assert.throws(() => read({ ...context, ...bad }, pin, proof));
    assert.throws(() => read(context, { ...pin, ...bad }, proof));
    assert.throws(() => read({ ...context, [field]: ZERO }, { ...pin, [field]: ZERO }, proof));
  }
  for (const contract of ["archive", "receiver"]) {
    for (const field of ["address", "runtimeHash"]) {
      const changedPin = { ...pin[contract], [field]: changed(pin[contract][field]) };
      assert.throws(() => read({ ...context, [contract]: changedPin }, pin, proof));
      assert.throws(() => read(context, { ...pin, [contract]: changedPin }, proof));
      changedPin[field] = field === "address" ? "0x" + "00".repeat(20) : ZERO;
      assert.throws(() => read({ ...context, [contract]: changedPin }, { ...pin, [contract]: changedPin }, proof));
    }
  }
  assert.throws(() => read(context, { ...pin, commitment: pins.commitment }, proof));
  assert.throws(() => read(context, { ...pin, blockRoot: again.pins.blockRoot }, proof));
  assert.throws(() => read(context, pin, { ...proof, stateProof: again.evidence.stateProof }));
});
