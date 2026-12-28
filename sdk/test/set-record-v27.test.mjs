// Portable SDK boundaries only. The single leaf is synthetic. The signed
// comparison separately uses the existing Python trie verifier and native CE.
import assert from "node:assert/strict";
import test from "node:test";
import { AbiCoder } from "ethers/abi";
import { keccak256, sha256 } from "ethers/crypto";
import { id, solidityPacked } from "ethers/hash";
import { concat, encodeRlp, toBeHex, toQuantity, toUtf8Bytes } from "ethers/utils";
import {
  SET_RECORD_OBSERVATION, STATE_FIELDS, ZERO, decimalJSON, encodeSetRecord, inspectSetRecordV27,
  readSetRecordSnapshot, readSetRecordSnapshotV27, setRecordAbi, verifySetRecord, verifySetRecordV24,
  verifySetRecordV27,
} from "../dist/index.js";
import { command } from "../dist/commands.js";
import { previewRecordV27 } from "../dist/examples/set-record-v27.js";

const abi = AbiCoder.defaultAbiCoder();
const word = n => toBeHex(n, 32);
const hash = (...parts) => keccak256(concat(parts));
const network = id("test network"), scheduleRoot = id("trial schedule"), rosterRoot = id("trial roster");
const slot = 5776n, time = 20746n * 86400000n + slot * 300000n, seconds = time / 1000n + 7200n;
const action = encodeSetRecord(network, id("proposal"), id("payload"), time - 1000n, time, seconds * 1000n + 1n);
const { key, record, proposalId, payload, eventId } = action;
const leaf = hash(id("6529.StateLeaf.v1"), hash(id("6529.StatePath.v1"), key), keccak256(record));
const app = hash(id("6529.AppStateRoot.v1"), word(1), leaf);
const state = [network, 20, slot, time, slot / 8n, app, ZERO, ZERO, ZERO, ZERO, ZERO,
  rosterRoot, ZERO, 0, ZERO, ZERO, scheduleRoot];
const stateRoot = keccak256(abi.encode(["bytes32", STATE_FIELDS], [id("6529.State.v2"), state]));
const fields = id("synthetic header fields");
const blockRoot = hash(id("6529.BlockRoot.v1"), word(1), stateRoot, fields);
const stateProof = concat(["0x411400010001", fields, solidityPacked(STATE_FIELDS.slice(1, -1).split(","), state),
  "0x01", toBeHex(1, 8), leaf, toBeHex(34, 4), key, "0x01", toBeHex(280, 4), record,
  "0x00000100", ZERO, "0x00000000"]);
const selected = { network, blockRoot, stateRoot, epoch: slot / 8n, slot, height: slot, nativeTimeMs: time, rule: 20,
  scheduleRoot, rosterRoot, continuation: id("continuation"), verifierVersion: 27 };
const observed = { selected, realizedAt: slot + 16n, supportedThrough: slot + 23n, votingRoster: rosterRoot };
const encode = item => abi.encode([SET_RECORD_OBSERVATION], [item]);
const observation = encode(observed);
const evidence = { observation, stateProof };
const commitment = keccak256(observation);
const digest = text => sha256(toUtf8Bytes(text));
const origin = {
  chainId: 31337n, verifierVersion: 27, network, scheduleRoot, bootstrap: id("synthetic start"),
  archive: { address: "0x610178da211fef7d417bc0e6fed39f05609ad788",
    runtimeHash: "0x2be26a649feb475f93f9e6099d4dc6a16452ce2b8c5a890d78715a13f65a9f37" },
  receiver: { address: action.to, runtimeHash: id("test receiver") },
  header: { number: "0x35", hash: id("chosen block"), stateRoot: id("host state"), timestamp: toQuantity(seconds) },
};
const later = id("latest");
const pin = { ...origin, proposalId, payload, blockRoots: [blockRoot, later] };
const observations = [{ blockRoot, commitment }, { blockRoot: later, commitment: id("later observation") }];
const snapshot = { ...origin, latest: later, key, stored: null, observations };
const verify = (c = pin, s = snapshot, e = evidence) => verifySetRecordV27(c, s, blockRoot, e);

function paths(used = false) {
  const answers = [];
  const account = (config, storageHash, words) => {
    const { address, runtimeHash: codeHash } = config;
    const accountProof = [address];
    answers.push({ root: pin.header.stateRoot, keyHash: keccak256(address), nodes: accountProof,
      value: encodeRlp(["0x01", "0x", storageHash, codeHash]) });
    const storageProof = words.map(([slot, value]) => {
      const proof = value ? [slot] : ["0x80"];
      answers.push({ root: storageHash, keyHash: keccak256(slot), nodes: proof,
        value: value ? encodeRlp(toBeHex(BigInt(value))) : null });
      return { key: slot, value: toQuantity(value ?? 0), proof };
    });
    return { address, codeHash, storageHash, nonce: "0x1", balance: "0x0", storageProof, accountProof };
  };
  const archive = account(pin.archive, id("archive storage"), [
    ...observations.map(o => [hash(o.blockRoot, ZERO), o.commitment]),
    [word(2), pin.bootstrap], [word(3), network], [word(23), scheduleRoot], [word(28), later],
  ]);
  const receiver = account(pin.receiver, used ? id("receiver storage") : keccak256("0x80"),
    [[hash(eventId, ZERO), used ? payload : null]]);
  let count = 0;
  return { proof: structuredClone({ header: pin.header, chainId: 31337, archive, receiver }), answers,
    async callback(request) {
      const { value, ...expected } = answers[count++];
      assert.deepEqual(request, expected);
      return value;
    } };
}

test("V27 opens both contracts and all seven storage slots before the TypeScript preview", async () => {
  const { proof, callback } = paths();
  const checked = await readSetRecordSnapshotV27(pin, proof, callback);
  assert.deepEqual(checked, snapshot);
  assert.ok(Object.isFrozen(checked.header) && Object.isFrozen(checked.observations[0]));
  const prepared = verify();
  assert.equal(prepared.key, key);
  assert.equal(prepared.eventId, eventId);
  assert.equal(prepared.value, 0n);
  assert.equal(prepared.usage, "unused-at-host-block");
  assert.equal(prepared.consumeData, setRecordAbi.encodeFunctionData("consume", [observed, proposalId, payload, stateProof]));
  for (const used of [true, false]) {
    const { proof, callback } = paths(used);
    const preview = await previewRecordV27(pin, proof, callback, blockRoot, evidence);
    if (!used) assert.deepEqual(preview, prepared);
    else {
      assert.equal(preview.inspection.used, true);
      assert.equal(preview.inspection.inspectData, prepared.inspectData);
      assert.equal("consumeData" in preview.inspection, false);
      assert.throws(() => verify(pin, { ...snapshot, stored: payload }), /already recorded/);
    }
  }
});

test("V27 refuses an unavailable proof, wrong storage layout, trie failure or stale destination", async () => {
  for (let i = 0; i < 9; ++i) {
    const { proof, answers, callback } = paths();
    answers[i].value = "0x01";
    await assert.rejects(readSetRecordSnapshotV27(pin, proof, callback), /proof disagrees/);
  }
  for (const mutate of [
    p => { p.header.hash = id("stale"); }, p => { p.archive.storageProof.pop(); },
    p => { p.archive.storageProof.reverse(); }, p => { p.receiver.codeHash = ZERO; },
    p => { p.receiver.storageProof[0].key = hash(proposalId, ZERO); },
    p => { p.chainId = 1; }, p => { p.verifierVersion = 24; },
  ]) {
    const { proof, callback } = paths();
    mutate(proof);
    await assert.rejects(readSetRecordSnapshotV27(pin, proof, callback));
  }
  const { proof, callback } = paths();
  await assert.rejects(readSetRecordSnapshotV27(pin, proof), /verifier/);
  await assert.rejects(readSetRecordSnapshotV27(pin, proof, () => { throw new Error("Missing proof"); }), /Missing/);
  await assert.rejects(readSetRecordSnapshot(pin, proof, callback), /Unsupported/);
  assert.throws(() => verify(pin, { ...snapshot, observations: [{ blockRoot, commitment: null }, observations[1]] }),
    /unavailable/);
});

test("V27 checks network, locator, action, archive, receiver, deployment, independent header and exclusive expiry", () => {
  for (const patch of [
    { chainId: 1 }, { network: later }, { scheduleRoot: later }, { bootstrap: later },
    { archive: { ...pin.archive, address: action.to } }, { archive: { ...pin.archive, runtimeHash: later } },
    { receiver: { ...pin.receiver, address: pin.archive.address } }, { receiver: { ...pin.receiver, runtimeHash: later } },
    { header: { ...pin.header, number: "0x34" } }, { header: { ...pin.header, hash: later } },
    { header: { ...pin.header, stateRoot: later } }, { header: { ...pin.header, timestamp: "0x1" } },
  ]) {
    assert.throws(() => verify({ ...pin, ...patch }));
    assert.throws(() => verify(pin, { ...snapshot, ...patch }));
  }
  for (const patch of [{ proposalId: later }, { payload: later }, { blockRoots: [later, blockRoot] }]) {
    assert.throws(() => verify({ ...pin, ...patch }));
  }
  for (const patch of [{ stored: later }, { key: "0x1608" + later.slice(2) }, { latest: ZERO }, { used: false }]) {
    assert.throws(() => verify(pin, { ...snapshot, ...patch }));
  }
  assert.throws(() => verify(pin, snapshot, { observation, stateProof: stateProof + "00" }));
  const at = t => {
    const header = { ...origin.header, timestamp: toQuantity(t) };
    return verify({ ...pin, header }, { ...snapshot, header });
  };
  assert.throws(() => at(seconds + 1n), /window/);
  assert.throws(() => at(time / 1000n - 1n), /future/);
});

test("V27 requires exact native support and the old SDK and CLI still reject it", () => {
  const legacy = { network, blockRoot, scheduleRoot, verifierVersion: 27, commitment };
  const args = [evidence, proposalId, payload, seconds];
  assert.throws(() => verifySetRecord(legacy, ...args));
  const extra = { archive: pin.archive, receiver: pin.receiver, bootstrap: pin.bootstrap, ethereumBlock: pin.header.hash };
  assert.throws(() => verifySetRecordV24({ ...extra, network, scheduleRoot, chainId: 31337n, verifierVersion: 27 },
    { ...legacy, ...extra }, ...args));
  assert.throws(() => command(["set-record", "proof", "pin", proposalId, payload, String(seconds)],
    path => decimalJSON(path === "pin" ? legacy : evidence)));
  for (const verifierVersion of [20, 24, 25, 26, 28]) {
    assert.throws(() => verify({ ...pin, verifierVersion }, { ...snapshot, verifierVersion }));
  }
  for (const patch of [{ realizedAt: slot + 15n }, { supportedThrough: slot + 22n }, { votingRoster: later },
    { selected: { ...selected, continuation: ZERO } }, { selected: { ...selected, verifierVersion: 24 } }]) {
    const raw = encode({ ...observed, ...patch });
    const rows = [{ blockRoot, commitment: keccak256(raw) }, observations[1]];
    assert.throws(() => verify(pin, { ...snapshot, observations: rows }, { observation: raw, stateProof }));
  }
});

test("the V27 command needs separate host bytes, digest and root and cannot deliver a previously used event", () => {
  const files = { proof: decimalJSON(evidence), context: decimalJSON(pin), snapshot: decimalJSON(snapshot) };
  const args = ["set-record-v27", "proof", "context", "snapshot", digest(files.snapshot), blockRoot];
  const run = (a = args, f = files) => command(a, k => f[k]);
  assert.equal(run(), decimalJSON(verify()));
  assert.throws(() => run(args.slice(0, -1)));
  assert.throws(() => run([...args, "extra"]));
  assert.throws(() => run([...args.slice(0, -1), later]));
  assert.throws(() => run(args, { ...files, snapshot: files.snapshot + " " }), /digest/);
  assert.throws(() => run(args, { ...files, proof: decimalJSON({ ...evidence, ...pin }) }));
  const spent = { ...snapshot, stored: payload };
  const consumed = decimalJSON(spent);
  assert.throws(() => run([...args.slice(0, -2), digest(consumed), blockRoot], { ...files, snapshot: consumed }),
    /already recorded/);
  assert.equal(inspectSetRecordV27(pin, spent, blockRoot, evidence).used, true);
});
