// Convert the public synthetic, one-root ABI fixture into the SDK's JSON proof format.
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import assert from "node:assert/strict";
import { AbiCoder } from "ethers/abi";
import { dataLength, dataSlice, getBytes, hexlify } from "ethers/utils";
import { STANDING, decimalJSON, inspectRecord, verifyBundle } from "../dist/index.js";
import { pathToFileURL } from "node:url";

const directory = new URL("../../fixtures/r19/state/", import.meta.url);
const sha256 = bytes => createHash("sha256").update(bytes).digest("hex");

export function proofnic() {
  return fixtureFor("proofnic", "04d0f7c2da2112ba8e4c5fbf70e29fd28b5d76a061979739a20c89f01a7b15a3");
}

export function prooflive() {
  return fixtureFor("prooflive", "8461a1aff6c3f8af336d9c78a79a17c6430ada118644b0f766940ee20d9185bb");
}

function fixtureFor(name, hash) {
  const pin = JSON.parse(readFileSync(new URL(name + ".pin.json", directory)));
  const fixture = readFileSync(new URL(name + ".abi", directory));
  assert.equal(sha256(fixture), hash);
  const [record, wallet, principal, category, paths, leaf] = AbiCoder.defaultAbiCoder().decode(
    ["bytes", "address", "bytes32", "bytes32", "bytes[]", "(" + STANDING + ",uint32,bytes32[])"], fixture,
  );
  const block = inspectRecord(record);
  assert.equal(block.blockRoot, pin.finalizedRoot);
  assert.equal(block.epoch, BigInt(pin.finalizedEpoch));
  assert.equal(block.height, BigInt(pin.finalizedHeight));
  assert.equal(sha256(getBytes(record)), pin.recordSha256);
  const all = [...paths];
  if (name === "prooflive") {
    const other = JSON.parse(readFileSync(new URL("prooflive-art-rating.pin.json", directory)));
    const proof = readFileSync(new URL("prooflive-art-rating.bin", directory));
    assert.equal(sha256(proof), "dd59e900c5e2cd552b1b9bca073fa0ff9f6434fed65980b807d9acb8604e1d4b");
    assert.deepEqual({ ...other, stateKeys: pin.stateKeys }, pin);
    assert.equal(other.stateKeys.length, 1);
    pin.stateKeys.push(other.stateKeys[0]);
    all.push(hexlify(proof));
  }
  const proofs = all.map((stateProof, i) => {
    const key = pin.stateKeys[i];
    const offset = 503 + dataLength(key);
    return { key, stateProof, member: dataSlice(stateProof, offset, offset + 1) === "0x01" };
  });
  const verified = verifyBundle(block, { record, proofs }, pin.stateKeys);
  const [standing, index, siblings] = leaf;
  const opening = {
    standing: { cid: standing.cid, identityTDH: standing.identityTDH, walletTDH: standing.walletTDH,
      walletCount: Number(standing.walletCount) },
    index: Number(index), siblings: [...siblings],
  };
  return { version: 1, record, proofs: verified.proofs, wallet: wallet.toLowerCase(), principal, category, leaf: opening };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  console.log(decimalJSON(proofnic()));
}
