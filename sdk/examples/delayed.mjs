// Read a closed 30-second replay. These checks reconcile the local files.
// Only DelayedClock verifies the native votes and publishes the selected E.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { AbiCoder } from "ethers/abi";
import { keccak256, sha256 } from "ethers/crypto";
import { concat, dataLength, dataSlice, hexlify, toUtf8Bytes, zeroPadValue } from "ethers/utils";
import { FRAME, STATE_FIELDS, decimalJSON, decodeSuccessor, delivery, facts, history, keys, openValue,
  parseOpening, verifyBundle, walletStanding } from "../dist/index.js";
import { checkpoint } from "./compact.mjs";
import { observation } from "./observations.mjs";

const abi = AbiCoder.defaultAbiCoder();
const startType = "(bytes32,bytes32,bytes32,bytes32,bytes32[18],bytes," + STATE_FIELDS + ")";
const point = "(bytes32," + STATE_FIELDS + ")";
const entry = "(bytes32,bool,bool,bytes32,bytes,bytes,uint64)";
export const delayedLink = "(" + point + "," + point + ",bytes[2]," + entry + "[],bytes[],bytes[]," + FRAME + "[])";
export const delayedPair = [startType, point, "bytes", "bytes", "bytes", "bytes"];
const tag = name => keccak256(toUtf8Bytes("6529." + name));
const hash = (types, args) => keccak256(abi.encode(types, args));
const helper = "0xedc23ed5ebd4d5eb4e5b71abf845e1cd855ee61dc61a9d9953133d640ca09688";
const archiveSha256 = "0x10495bbe9e7427fd55d0cc44cce523aaeeebf1e37087440c99c5c1f032f359e6";
const standingSha256 = "0x7e7499d6f80e68320e3e86de4f4811fcdd7d110380761363f57e4b4e6df0c071";

function read(name, expected) {
  const bytes = readFileSync(new URL("../../fixtures/r19/compact/" + name, import.meta.url));
  assert.equal(sha256(bytes), expected);
  return bytes;
}

export function unpack(types, bytes) {
  const fields = abi.decode(types, bytes);
  assert.ok(abi.encode(types, fields) === hexlify(bytes), "Expected canonical delayed encoding");
  return fields;
}

export function pointRoot([fieldsHash, state]) {
  const stateRoot = hash(["bytes32", STATE_FIELDS], [tag("State.v2"), state]);
  return hash(["bytes32", "uint16", "bytes32", "bytes32"], [tag("BlockRoot.v1"), 1, stateRoot, fieldsHash]);
}

function standing(target) {
  const file = JSON.parse(read("delayed-tdh.json", standingSha256));
  const wallet = "0x7a108fa28e2ed10e39fbee919b8a36d829026ebd";
  assert.equal(file.wallet, wallet);
  const auth = concat(["0x0c12", zeroPadValue(wallet, 32)]);
  const bundle = verifyBundle(target, file.snapshot, ["0x0c1a", keys.meta, keys.day(20746), auth]);
  const leaf = parseOpening(file);
  const tdh = walletStanding(bundle, wallet, leaf);
  const query = facts.walletTdh(bundle, wallet, leaf);
  return { wallet, bundle, tdh, query, claim: { ...file.snapshot, leaf } };
}

export function delayedOrigin(start) {
  const genesis = hash([startType], [start]);
  assert.equal(genesis, "0xccc208e178bd1c06a1a02bdfb42ec7fe6aacaf58d0f0e2851b67b8f9e6edb427");
  const bootstrap = hash(["bytes32", "bytes32", "bytes32"], [tag("DelayedClock.v1"), genesis, helper]);
  assert.equal(bootstrap, "0x7a4b5870fdc0db1ec23b5963a2c555a4a08fc63696ade0499c7493b88a708014");
  return { from: checkpoint(start[6], start[2], bootstrap), bootstrap };
}

export function delayed() {
  const file = read("delayed.abi", archiveSha256);
  const [start, evidence] = unpack([startType, "bytes"], file);
  const { from, bootstrap } = delayedOrigin(start);
  const [[selected, parent, paths, , parentProofs, boundaries, frames]] = unpack([delayedLink], evidence);
  const target = checkpoint(selected[1], pointRoot(selected), bootstrap);
  assert.equal(target.blockRoot, "0x64ea170e84b48a243d041b8c5587b810deb188ccd991de7a3c62aad3fd1c3e05");
  assert.equal(target.rosterRoot, from.rosterRoot);
  const opened = standing(target);

  // The selected block has already left the parent's retained checkpoint
  // list. Preserve the two successor paths. DelayedClock checks both trees.
  const parentRoot = pointRoot(parent);
  const before = openValue(parentRoot, "0x0c1a", parentProofs[0]);
  assert.equal(before.network, target.network);
  assert.equal(before.rosterRoot, target.rosterRoot);
  assert.equal(before.height, 707n);
  assert.equal(dataLength(before.value), 149);
  const floor = BigInt(dataSlice(before.value, 141));
  assert.ok(floor > target.epoch);
  assert.equal(parentProofs[8], "0x");
  const successors = paths.map(decodeSuccessor);
  assert.equal(dataSlice(successors[0].context, 32, 64), from.blockRoot);
  assert.equal(dataSlice(successors[1].context, 32, 64), target.blockRoot);
  const provenance = { parentHeight: before.height, parentRoot, retainedFromEpoch: floor,
    successorPathLengths: successors.map(p => p.siblings.length) };
  const ancestry = history.verify(opened.bundle, from, paths[0]);

  const starts = frames.filter(([raw]) => BigInt(dataSlice(raw, 44, 52)) % 8n === 0n);
  assert.equal(dataSlice(frames[0][0], 60, 92), parentRoot);
  assert.equal(starts.length, boundaries.length);
  const steps = starts.map((frame, i) => observation(frame, boundaries[i]));
  assert.deepEqual(steps.map(({ block }) => block.slot), [712n, 720n, 728n]);
  const [realization, first, endorsement] = steps;
  assert.deepEqual(realization.finalized, { epoch: target.epoch, root: target.blockRoot });
  assert.deepEqual(first.finalized, realization.finalized);
  assert.deepEqual(endorsement.finalized, realization.justified);
  assert.deepEqual(endorsement.justified, { epoch: realization.block.epoch, root: realization.block.blockRoot });
  assert.equal(endorsement.block.epoch, realization.block.epoch + 2n);
  return { from, target, bootstrap, evidence, update: delivery(evidence), steps, ancestry, provenance, ...opened };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { from, target, bootstrap, evidence, update, steps, wallet, tdh, claim, provenance } = delayed();
  const [mode] = process.argv.slice(2);
  if (mode === "update") console.log(decimalJSON({ evidence }));
  else if (mode === "claim") console.log(decimalJSON(claim));
  else {
    assert.equal(mode, undefined, "Expected update or claim");
    const point = ({ epoch, height, slot, blockRoot }) => ({ epoch, height, slot, blockRoot });
    console.log(decimalJSON({
      description: "Offline projection. Only height 688 is the proposed update. Height 708 is justified at slot 728.",
      archiveSha256, standingSha256, bootstrap, network: from.network,
      genesis: point(from), selected: point(target), provenance, wallet, tdh,
      ageAtLastBlockMs: steps[2].block.nativeTimeMs - target.nativeTimeMs,
      steps: steps.map(({ block, justified, finalized }) => ({ ...point(block), justified, finalized })),
      calldataBytes: dataLength(update.data), calldataHash: update.digest,
    }));
  }
}
