// Portable interface checks. The separate capture test uses py-trie to
// authenticate the actual nodes. This stand-in only exercises host boundaries.
import assert from "node:assert/strict";
import test from "node:test";
import { AbiCoder } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { encodeRlp, toBeHex, toQuantity } from "ethers/utils";
import { ZERO, readSetRecordSnapshot } from "../dist/index.js";
import { setRecordExample } from "../examples/set-record.mjs";

const first = setRecordExample(0), later = setRecordExample(2);
const { calls, evidence } = first;
const digest = n => toBeHex(n, 32);
const slot = key => keccak256(AbiCoder.defaultAbiCoder().encode(["bytes32", "uint256"], [key, 0]));

function fixture({ used = true, published = true, expired = false } = {}) {
  const header = {
    number: "0xb", hash: digest(1), stateRoot: digest(2), timestamp: toQuantity(expired ? 1792551000 : 1792546501),
  };
  const pin = {
    chainId: 31337n, header, bootstrap: digest(3), verifierVersion: 20,
    network: first.pins.network, scheduleRoot: first.pins.scheduleRoot,
    archive: { address: toBeHex(100, 20), runtimeHash: digest(4) },
    receiver: { address: calls.to, runtimeHash: digest(5) },
    blockRoots: [calls.blockRoot, later.calls.blockRoot], proposalId: calls.proposalId, payload: calls.payload,
  };
  const leaves = [];
  function account(contract, storageHash, entries) {
    const { address, runtimeHash: codeHash } = contract;
    const accountProof = [address];
    leaves.push([header.stateRoot, keccak256(address), accountProof, encodeRlp(["0x01", "0x", storageHash, codeHash])]);
    const storageProof = entries.map(([id, word]) => {
      const key = slot(id), proof = storageHash === keccak256("0x80") ? ["0x80"] : [key];
      leaves.push([storageHash, keccak256(key), proof, word === null ? null : encodeRlp(toBeHex(BigInt(word)))]);
      return { key, value: toQuantity(word ?? 0), proof };
    });
    return { address, nonce: "0x1", balance: "0x0", codeHash, accountProof, storageHash, storageProof };
  }
  const proof = structuredClone({
    header, chainId: 31337,
    archive: account(pin.archive, digest(6), [
      [calls.blockRoot, calls.observationHash], [later.calls.blockRoot, published ? later.calls.observationHash : null],
    ]),
    receiver: account(pin.receiver, used ? digest(7) : keccak256("0x80"), [
      [calls.eventId, used ? calls.payload : null],
    ]),
  });
  const verify = ({ root, keyHash, nodes }) => {
    const found = leaves.find(row => row[0] === root && row[1] === keyHash);
    assert.ok(found, "Unexpected trie root or path");
    assert.deepEqual(nodes, found[2]);
    return found[3];
  };
  return { pin, proof, verify };
}

test("pinned storage distinguishes absent roots, unconsumed records, use and expiry", async () => {
  for (const options of [{ used: false, published: false }, {}, { expired: true }]) {
    const { pin, proof, verify } = fixture(options);
    const snapshot = await readSetRecordSnapshot(pin, proof, async request => verify(request));
    assert.equal(snapshot.used, options.used !== false);
    assert.equal(snapshot.stored, snapshot.used ? calls.payload : null);
    assert.equal(snapshot.eventId, calls.eventId);
    assert.equal(snapshot.block.hash, pin.header.hash);
    assert.equal(snapshot.observations[0].commitment, calls.observationHash);
    assert.throws(() => snapshot.authorize(digest(99), evidence), /unavailable/);
    for (const sample of [first, later]) {
      const open = () => snapshot.authorize(sample.calls.blockRoot, sample.evidence);
      if (sample === later && options.published === false) assert.throws(open, /unavailable/);
      else if (options.expired) assert.throws(open, /window/);
      else assert.deepEqual(open(), sample.calls);
    }
  }
});

test("the verifier must authenticate every path and distinguish invalid proof from absence", async () => {
  const { pin, proof, verify } = fixture({ used: false });
  await assert.rejects(readSetRecordSnapshot(pin, proof), /verifier/);
  for (let i = 0; i < 5; ++i) {
    for (const reply of [undefined, "0x", "0x80", null]) {
      if (i === 4 && reply === null) continue;
      let at = 0;
      await assert.rejects(readSetRecordSnapshot(pin, proof, q => at++ === i ? reply : verify(q)));
    }
  }
  await assert.rejects(readSetRecordSnapshot(pin, proof, q => {
    if (q.root === proof.receiver.storageHash) throw new Error("Inconclusive trie read");
    return verify(q);
  }), /Inconclusive/);
  proof.receiver.storageProof[0].proof = ["0x81"];
  await assert.rejects(readSetRecordSnapshot(pin, proof, verify), /empty trie/);
});

test("one pinned block, account code, mapping slot order and canonical RLP values are mandatory", async () => {
  for (const change of [
    p => { p.chainId = 1n; }, p => { p.verifierVersion = 19; }, p => { p.bootstrap = ZERO; },
    p => { p.blockRoots.reverse(); }, p => { p.blockRoots[1] = p.blockRoots[0]; },
    p => { p.proposalId = digest(80); }, p => { p.payload = digest(81); },
    p => { p.receiver.address = p.archive.address; }, p => { p.archive.runtimeHash = digest(50); },
    p => { p.receiver.runtimeHash = digest(51); },
  ]) {
    const { pin, proof, verify } = fixture();
    change(pin);
    await assert.rejects(readSetRecordSnapshot(pin, proof, verify));
  }
  for (const change of [
    p => { p.chainId = 1; }, p => { p.header.number = "0xc"; }, p => { p.header.hash = digest(71); },
    p => { p.header.timestamp = "0x1"; }, p => { p.header.stateRoot = digest(72); },
    p => { p.archive.address = p.receiver.address; }, p => { p.receiver.nonce = "0x2"; },
    p => { p.archive.codeHash = p.receiver.codeHash; }, p => { p.receiver.balance = "0x1"; },
    p => { p.receiver.storageHash = digest(73); }, p => { p.archive.storageProof.reverse(); },
    p => { p.receiver.storageProof.pop(); }, p => { p.receiver.storageProof[0].key = digest(74); },
    p => { p.archive.storageProof[0].value = "0x1"; }, p => { p.receiver.storageProof[0].value = "0x0"; },
    p => { p.receiver.accountProof = []; }, p => { p.archive.accountProof = Array(66).fill("0xab"); },
    p => { p.receiver.storageProof[0].proof = ["0xab"]; }, p => { p.archive.balance = "0x00"; },
  ]) {
    const { pin, proof, verify } = fixture();
    change(proof);
    await assert.rejects(readSetRecordSnapshot(pin, proof, verify));
  }
});

test("all inputs are captured before invoking an asynchronous host verifier", async () => {
  const { pin, proof, verify } = fixture();
  const snapshot = await readSetRecordSnapshot(pin, proof, async request => {
    assert.ok(Object.isFrozen(request.nodes));
    pin.proposalId = ZERO;
    pin.blockRoots[0] = ZERO;
    pin.receiver.address = ZERO;
    proof.header.hash = ZERO;
    proof.receiver.storageProof[0].value = "0x0";
    return verify(request);
  });
  assert.equal(snapshot.stored, calls.payload);
  assert.deepEqual(snapshot.authorize(calls.blockRoot, evidence), calls);
});
