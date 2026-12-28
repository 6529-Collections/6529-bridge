import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import assert from "node:assert/strict";
import { AbiCoder } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { concat, dataSlice, toBeHex, toUtf8Bytes } from "ethers/utils";
import { FRAME, STATE_FIELDS, STANDING, inspectRecord, verifyBundle, referenceEvidence } from "../dist/index.js";

const abi = AbiCoder.defaultAbiCoder();
const start = "(bytes32,bytes32,bytes32,bytes32,bytes32[18],bytes," + STATE_FIELDS + ")";
const roster = "(bytes32,bool,bool,bytes32,bytes,bytes,uint64)[]";
const claim = "(address,bytes[3],(" + STANDING + ",uint32,bytes32[]))[]";
const tag = name => keccak256(toUtf8Bytes(name));

/** Recreate the exact native evidence that ReferenceBridge.t.sol uses to advance A to E. */
export function reference() {
  const bytes = readFileSync(new URL("../../fixtures/r19/native-votes.abi", import.meta.url));
  assert.equal(createHash("sha256").update(bytes).digest("hex"),
    "b8fbc7a668416ce7a44808b53bbcc96b32b85e11ba142556dc62dabb2e4077e2");
  const [anchor, , , frames, claims] = abi.decode([start, roster, roster, FRAME + "[]", claim], bytes);
  const bootstrap = keccak256(abi.encode([start], [anchor]));
  function checkpoint(height, epoch, index, expectedRoot) {
    const [raw, fields] = frames[height - 1];
    const words = abi.encode(["bytes32", STATE_FIELDS], [tag("6529.State.v2"), fields]);
    const stateRoot = keccak256(words);
    const paths = claims[index][1];
    const fieldsHash = dataSlice(paths[0], 6, 38);
    const root = keccak256(abi.encode(["bytes32", "uint16", "bytes32", "bytes32"],
      [tag("6529.BlockRoot.v1"), 1, stateRoot, fieldsHash]));
    assert.equal(root, expectedRoot);
    const resources = Number(BigInt(dataSlice(raw, 322, 326)));
    const header = dataSlice(raw, 4, 4 + 418 + 25 * resources);
    const record = concat([toBeHex(epoch, 8), toBeHex(fields[3], 8), root, header, words]);
    const block = inspectRecord(record);
    const continuation = keccak256(abi.encode(["bytes32", "bytes32", "bytes32", "uint64", "bytes32", "bytes32"],
      [bootstrap, root, stateRoot, epoch, block.rosterRoot, block.scheduleRoot]));
    const state = { ...block, continuation, verifierVersion: 1 };
    const proofs = paths.map(stateProof => {
      const length = Number(BigInt(dataSlice(stateProof, 499, 503)));
      const key = dataSlice(stateProof, 503, 503 + length);
      return { key, stateProof, member: dataSlice(stateProof, 503 + length, 504 + length) === "0x01" };
    });
    return { state, bundle: verifyBundle(state, { record, proofs }) };
  }
  const a = checkpoint(24, 3, 0, "0x018c3f9c77323f45e7ecc8b59f88ccded3baeee4ff1eae35e20899e68219351c");
  const e = checkpoint(311, 39, 3, "0xabf398b21720513fa71a461ef78824adfc1b00a15b1066f2ff0d7a3cb78a0768");
  const evidence = referenceEvidence(a.state.blockRoot, e.bundle, frames.slice(316, 327));
  return { from: a.state, target: e.state, evidence, bootstrap };
}
