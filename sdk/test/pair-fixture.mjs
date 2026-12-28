import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { AbiCoder } from "ethers/abi";
import { solidityPacked } from "ethers/hash";
import { keccak256, sha256 } from "ethers/crypto";
import { concat, toBeHex, toUtf8Bytes } from "ethers/utils";
import { STATE_FIELDS, ZERO } from "../dist/index.js";

const abi = AbiCoder.defaultAbiCoder();
const marker = name => keccak256(toUtf8Bytes(name));
const tag = name => marker("6529." + name);
const hash = (types, args) => keccak256(abi.encode(types, args));
const syntheticNetwork = marker("SDK synthetic pair");
const time = (slot, ms) => 20746n * 86400000n + BigInt(ms) * BigInt(slot);

function record(network, height, epoch, slot, history, label, slotMs, override = {}) {
  const stamp = time(slot, slotMs);
  const version = 1 + Math.floor(slot * slotMs / 86400000);
  const fixed = slot * slotMs % 86400000 >= 79200000;
  const next = fixed ? marker("next roster") : ZERO;
  const at = fixed ? version * 86400000 / slotMs : 0;
  const state = [network, version, height, stamp, Math.floor(slot / 8), marker(label), ZERO, ZERO, ZERO, ZERO, ZERO,
    override.roster ?? marker("roster"), override.next ?? next, override.at ?? at, ZERO, history,
    override.schedule ?? marker("schedule")];
  const words = abi.encode(["bytes32", STATE_FIELDS], [tag("State.v2"), state]);
  const digest = keccak256(words);
  const parent = marker("parent"), proposer = marker("proposer"), empty = toBeHex(0, 96);
  const resources = toBeHex(0, 4);
  const header = solidityPacked(["bytes4", "bytes32", "uint32", "uint64", "uint64", "bytes32", "bytes32",
    "bytes", "bytes32", "bytes32", "bytes32", "uint32", "uint16", "bytes", "bytes"],
  ["0x41010001", network, version, slot, height, parent, proposer, empty, digest, ZERO, ZERO, 0, 0, resources, empty]);
  const fields = hash(["bytes32", "bytes32", "uint32", "uint64", "uint64", "bytes32", "bytes32", "bytes32",
    "bytes32", "bytes32", "uint32", "uint16", "bytes32"], [tag("BlockHeaderFields.v1"), network, version, slot,
    height, parent, proposer, keccak256(empty), ZERO, ZERO, 0, 0, keccak256(resources)]);
  const root = hash(["bytes32", "uint16", "bytes32", "bytes32"], [tag("BlockRoot.v1"), 1, digest, fields]);
  return { root, raw: concat([toBeHex(epoch, 8), toBeHex(stamp, 8), root, header, words]) };
}

/** Synthetic framing and list vectors. No validator signed these records. */
export function pairFixture({
  earlierHeight = 47, currentHeight = 54, earlierEpoch = 6, earlierSlot = earlierEpoch * 8,
  currentEpoch = earlierEpoch + 1, currentSlot = currentEpoch * 8,
  label = "earlier", txCount = 0, invalidEmpty = false, successorSlot = earlierSlot + 1, slotMs = 30000,
  successor = {}, atCurrent = {}, network = syntheticNetwork,
} = {}) {
  const earlier = record(network, earlierHeight, earlierEpoch, earlierSlot, marker("old history"), label, slotMs);
  const stamp = time(successorSlot, slotMs);
  const context = solidityPacked(["uint64", "uint64", "uint64", "uint32", "uint32", "bytes32", "bytes32", "bytes32"],
    [successorSlot, stamp, successor.epoch ?? Math.floor(successorSlot / 8),
      successor.day ?? stamp / 86400000n, successor.rule ?? 1 + Math.floor(successorSlot * slotMs / 86400000),
      earlier.root, marker("signer"), marker("mix")]);
  const section = txCount || invalidEmpty ? marker("transaction section")
    : hash(["bytes32", "uint256", "bytes32"], [tag("BodySection.v1"), 0, ZERO]);
  const leaf = hash(["bytes32", "uint64", "uint64", "bytes32", "bytes32", "uint32"],
    [tag("TxHistoryLeaf.v2"), earlierHeight + 1, stamp, keccak256(context), section, txCount]);
  // Construct the whole list separately from the SDK's single-path verifier.
  let layer = Array.from({ length: currentHeight }, (_, i) => marker("other leaf " + i));
  let index = earlierHeight;
  layer[index] = leaf;
  const siblings = [];
  while (layer.length > 1) {
    if (layer[index ^ 1]) siblings.push(layer[index ^ 1]);
    const parent = [];
    for (let i = 0; i < layer.length; i += 2) {
      parent.push(layer[i + 1] === undefined ? layer[i]
        : hash(["bytes32", "bytes32", "bytes32"], [tag("MerkleNode.v1"), layer[i], layer[i + 1]]));
    }
    layer = parent;
    index = Math.floor(index / 2);
  }
  const acc = hash(["bytes32", "uint64", "bytes32"], [tag("TxHistory.v2"), currentHeight, layer[0]]);
  const current = record(network, currentHeight, currentEpoch, currentSlot, acc, "current", slotMs, atCurrent);
  const path = concat(["0x0101", context, section, toBeHex(txCount, 4), toBeHex(siblings.length, 1), ...siblings]);
  const pair = { earlier: earlier.raw, current: current.raw, path };
  const pin = { network, blockRoot: current.root, epoch: BigInt(currentEpoch), slotMs };
  const recordSha256 = { earlier: sha256(earlier.raw), current: sha256(current.raw) };
  return { pair, pin, recordSha256, root: earlier.root, history: acc, stamp };
}

/** The closed proofturn archive has a missing boundary at slot 440. */
export function emptyStart() {
  const data = readFileSync(new URL("../../fixtures/r19/compact/empty-start.json", import.meta.url));
  assert.equal(sha256(data), "0xc5cecfa43ce2c381a584e49e1fa6e466711c5bf70726e475ff05e547e4754a5d");
  return { pair: JSON.parse(data), pin: {
    network: "0xef72f355ca5fb2e91dfa29b59ddbf07b025fc90c0de8a77325918d5b3d4b2fb8",
    blockRoot: "0xc47a7cd1d9242318f1ca4c67c8b53cfdd71eb2a72fd55bcd8d2d8acf3c47df46",
    epoch: 55n, slotMs: 300000,
  } };
}
