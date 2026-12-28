import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { keccak256 } from "ethers/crypto";
import { dataLength, dataSlice, getBytes, hexlify } from "ethers/utils";
import { history, historyAbi, transactionAbi, validatorHistory, verifyBundle, ZERO } from "../dist/index.js";
import { compact } from "../examples/compact.mjs";
import { proofnic } from "../examples/proofnic.mjs";
import { transaction } from "./archive.mjs";

// Reconstruct the CLI's JSON from the existing local fixtures. compact() checks
// the archive digest. The second word in its Start tuple pins the activation.
const { from: earlier, target: end } = compact();
const bytes = readFileSync(new URL("../../fixtures/r19/compact/proofnic.abi", import.meta.url));
const start = Number(dataSlice(bytes, 0, 32));
const activationId = dataSlice(bytes, start + 32, start + 64);
const bundle = verifyBundle(end, proofnic());
const { record } = bundle;
const tx = transaction();
const pin = { end, activationId, height: 1867n, root: tx.blockRoot, id: tx.id, index: 0 };
const row = {
  format: "history-proof-v1", networkId: end.network, activationId, scheduleRoot: end.scheduleRoot,
  endRoot: end.blockRoot, endEpoch: Number(end.epoch), endHeight: Number(end.height),
  height: 1867, root: tx.blockRoot, ancestry: tx.ancestry,
  transaction: { id: tx.id, index: 0, header: tx.header, proof: tx.included },
};
const source = readFileSync(new URL("../../test/r19/state/NativeHistory.t.sol", import.meta.url), "utf8");
const fn = source.split("function _successor()")[1].split("}")[0];
const witness = "0x" + [...fn.matchAll(/hex"([0-9a-f]+)"/g)].map(m => m[1]).join("");
const prior = { ...row, root: earlier.blockRoot, height: Number(earlier.height), ancestry: witness, transaction: null };
const priorPin = { end, activationId, earlier };
const output = [1867, tx.blockRoot, tx.signaturesHash, false, 0, 0, 0, 0];
const reply = values => transactionAbi.encodeFunctionResult("transaction", [values]);
const advanced = value => historyAbi.encodeFunctionResult("verify", [value]);

function flip(data, offset) {
  const b = getBytes(data);
  b[offset] ^= 1;
  return hexlify(b);
}

test("Validator history v1 prepares the existing inclusion call at the independently pinned end", () => {
  const query = validatorHistory.transaction(bundle, pin, row);
  assert.equal(query.target, "transaction");
  assert.equal(query.blockRoot, end.blockRoot);
  assert.equal(query.data, history.transaction(bundle, { ...tx, opening: tx.included, index: 0 }).data);
  const endpoint = { block: end, record };
  assert.equal(validatorHistory.transaction(endpoint, pin, row).data, query.data);
  const stale = { block: { ...end, blockRoot: earlier.blockRoot }, record };
  assert.throws(() => validatorHistory.transaction(stale, pin, row));
  assert.throws(() => history.transaction(stale, { ...tx, opening: tx.included, index: 0 }));
  assert.equal(dataLength(query.data), 1892);
  assert.equal(keccak256(query.data), "0xd1c952020d1be4be59df38bb46a266a1ec6be6c42617e62b98cca160f73963ef");
  assert.deepEqual(query.decode(reply(output)), {
    height: pin.height, blockRoot: pin.root, signaturesHash: tx.signaturesHash, result: null,
  });
  for (const [i, value] of [1866, end.blockRoot, end.stateRoot, true, 1, 1, 1, 1].entries()) {
    const changed = [...output];
    changed[i] = value;
    assert.throws(() => query.decode(reply(changed)));
  }
  assert.throws(() => query.decode(reply(output) + "00"));
});

test("CLI source, activation, selected record and historical transaction pins all have to agree", () => {
  const build = (input = row, expected = pin, b = bundle) => validatorHistory.transaction(b, expected, input);
  for (const patch of [{ format: "history-proof-v2" }, { networkId: tx.id }, { activationId: tx.id },
    { scheduleRoot: tx.id }, { endRoot: tx.blockRoot }, { endEpoch: 238 }, { endHeight: 1896 },
    { root: end.blockRoot }, { height: 1868 }, { height: Number.MAX_SAFE_INTEGER + 1 },
    { result: true }, { transaction: null }]) {
    assert.throws(() => build({ ...row, ...patch }));
  }
  for (const patch of [{ activationId: tx.id }, { activationId: ZERO }, { end: earlier },
    { height: 1868n }, { root: end.blockRoot }, { index: 1 }, { id: end.blockRoot }]) {
    assert.throws(() => build(row, { ...pin, ...patch }));
  }
  assert.throws(() => build(row, pin, { ...bundle, block: earlier }));
  assert.throws(() => build(row, pin, { ...bundle, record: flip(record, 55) }));
});

test("the inclusion adapter refuses paired results, wrong headers, parents and trailing bytes", () => {
  const build = (patch, p = pin) =>
    validatorHistory.transaction(bundle, p, { ...row, transaction: { ...row.transaction, ...patch } });
  for (const patch of [{ id: end.blockRoot }, { index: 1 }, { index: -1 }, { proof: tx.paired },
    { proof: tx.included + "00" }, { proof: tx.included.slice(0, -2) }, { proof: flip(tx.included, 38) },
    { proof: flip(tx.included, 40) }, { header: flip(tx.header, 4) }, { header: flip(tx.header, 55) },
    { header: flip(tx.header, 317) }, { header: tx.header + "00" }, { result: 0 }]) {
    assert.throws(() => build(patch));
  }
  assert.throws(() => build({ index: 1 }, { ...pin, index: 1 }));
  for (const ancestry of [witness, "0x0100", row.ancestry + "00"]) {
    assert.throws(() => validatorHistory.transaction(bundle, pin, { ...row, ancestry }));
  }
});

test("a record alone supports ancestry, and only exact identity returns false", () => {
  const endpoint = { block: end, record };
  const query = validatorHistory.ancestry(endpoint, priorPin, prior);
  assert.equal(query.target, "history");
  assert.equal(query.blockRoot, end.blockRoot);
  assert.equal(query.data, history.verify(bundle, earlier, witness).data);
  assert.equal(dataLength(query.data), 1508);
  assert.equal(keccak256(query.data), "0x4d04a809820edaa60f8539cf63a117ae3ee49f44c2fc3cbb0beb576669d2051e");
  assert.equal(query.decode(advanced(true)), true);
  assert.throws(() => query.decode(advanced(false)));
  const identity = { ...prior, root: end.blockRoot, height: Number(end.height), ancestry: "0x0100" };
  const same = validatorHistory.ancestry(endpoint, { ...priorPin, earlier: end }, identity);
  assert.equal(same.decode(advanced(false)), false);
  assert.throws(() => same.decode(advanced(true)));
  assert.throws(() => validatorHistory.ancestry(endpoint, { ...priorPin, earlier: end }, { ...identity, ancestry: witness }));
  for (const patch of [{ ancestry: tx.ancestry }, { ancestry: "0x0100" }, { transaction: row.transaction }]) {
    assert.throws(() => validatorHistory.ancestry(endpoint, priorPin, { ...prior, ...patch }));
  }
  const wrong = { ...earlier, network: tx.id };
  assert.throws(() => validatorHistory.ancestry(endpoint, { ...priorPin, earlier: wrong }, prior));
});
