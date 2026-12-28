// Projection helpers for the two gapless local SHS histories. A fixture pin
// checks reproducibility. Only the native verifier can accept a checkpoint.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { AbiCoder, encodeBytes32String } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { dataLength, dataSlice, fromTwos, toUtf8Bytes } from "ethers/utils";
import { STATE_FIELDS, facts, finalizedState, keys, verifyPaths } from "../dist/index.js";

export const coder = AbiCoder.defaultAbiCoder();
export const tag = text => keccak256(toUtf8Bytes("6529." + text));
export const digest = (types, values) => keccak256(coder.encode(types, values));
export const start = "(bytes32,bytes32,bytes32,bytes32,bytes32[18],bytes," + STATE_FIELDS + ")";
export const prior = "(" + STATE_FIELDS + ",bytes32)";
export const frame = "(" + STATE_FIELDS + ",uint32,bytes32,bytes,bytes,uint32,bytes,bytes)";
export const link = "(" + prior + "," + prior + ",bytes32,bytes[4],bytes[],bytes32[]," + frame + "[])";

export function fixture(trial, name, expected) {
  const file = new URL("../../fixtures/r19/shs/" + name + "-" + trial + ".abi", import.meta.url);
  const bytes = readFileSync(file);
  assert.equal(createHash("sha256").update(bytes).digest("hex"), expected);
  return bytes;
}

// Both trials use the transaction history accumulator as their continuation.
// Neither history has a missed slot. Production callers read latest().
export function project([s, fieldsHash], expectedRoot, verifierVersion) {
  const stateRoot = digest(["bytes32", STATE_FIELDS], [tag("State.v2"), s]);
  const blockRoot = digest(["bytes32", "uint16", "bytes32", "bytes32"],
    [tag("BlockRoot.v1"), 1, stateRoot, fieldsHash]);
  assert.equal(blockRoot, expectedRoot);
  return finalizedState({
    network: s[0], blockRoot, stateRoot, epoch: s[4], slot: s[2], height: s[2], nativeTimeMs: s[3],
    rule: s[1], scheduleRoot: s[16], rosterRoot: s[11], continuation: s[15], verifierVersion,
  });
}

// These synthetic rule 2 and 3 records are available only through the generic reader.
export function readNic(target, stateProof) {
  const principal = digest(["bytes32", "bytes32", "uint32", "uint16"],
    [tag("DerivedId.v1"), encodeBytes32String("6529-shs-nic-v01"), 0, 0x0101]);
  const key = keys.rating(principal, { matter: "nic" });
  const row = { key, stateProof, member: true };
  const paths = verifyPaths(target, [row], [key]);
  const value = paths.get(key).value;
  assert.equal(dataLength(value), 28);
  assert.equal(dataSlice(value, 0, 4), "0x07040001");
  const nic = { score: fromTwos(dataSlice(value, 4, 20), 128), raters: BigInt(dataSlice(value, 20, 28)) };
  assert.deepEqual(nic, { score: 36n, raters: 1n });
  return { principal, row, nic, value, query: facts.value(paths, key) };
}
