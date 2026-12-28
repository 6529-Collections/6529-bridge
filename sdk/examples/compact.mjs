// Read fixed devnet histories. The pins here are synthetic test inputs.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { pathToFileURL } from "node:url";
import { AbiCoder } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { toUtf8Bytes } from "ethers/utils";
import { STATE_FIELDS, decimalJSON, finalizedState, inspectRecord } from "../dist/index.js";
import { proofnic, prooflive } from "./proofnic.mjs";

const coder = AbiCoder.defaultAbiCoder();
const startType = "(bytes32,bytes32,bytes32,bytes32,bytes32[18],bytes," + STATE_FIELDS + ")";
const pointType = "(bytes32," + STATE_FIELDS + ")";
const types = [startType, pointType, "bytes"];
const tag = text => keccak256(toUtf8Bytes("6529." + text));
const digest = (types, values) => keccak256(coder.encode(types, values));
const helper = "0x4eab1959c7cd26e854b3f16a03c800fd61edfd69d52793d650a8003cf97baebf";

const pins = {
  prooflive: {
    sha256: "aca550111eddf6d5ca833570c5dfb43aed29b32535875a60a70286ef19782e0c",
    bootstrap: "0xae7ba119e6e681fc0d5568ed6a6c413843d0d28ae1c8e42e8a0e91ccc53e20a1",
    root: "0x197906b575cb4df72db2ad0a2f9140b34f4c95206459a4f49a1757bf69561b2c",
  },
  proofnic: {
    sha256: "918ee29562be6924a0e21bf0a6a78344f95962edfb17a8d97056f3cab6e18784",
    bootstrap: "0x2cc9ea72d7a9d0e039d00555818bf116ac35b5d2657e69b09d4840b184c309a2",
    root: "0x0b473ec7a221f48946b382eaaa4f180ad196da963482cbae085272a91b619d3e",
  },
  cross: {
    sha256: "fbdf64301716c0b44cc4b636d066a1867bf2e74c2d4e1db460796e9f588dedc3",
    bootstrap: "0x94aaf03e6418a19d2ebddd1caf15255e275c02aa74bc899d07692c61bff1af71",
    root: "0x9d04b4c968dd5f805d01713089b231fafffbcfd92094bca69c1bf38bc33e6f4a",
  },
};

// Only the compact devnet verifier defines these profile-specific commitments.
export function checkpoint(s, blockRoot, bootstrap) {
  const stateRoot = digest(["bytes32", STATE_FIELDS], [tag("State.v2"), s]);
  const continuation = digest(["bytes32", "bytes32", "bytes32", "uint64", "bytes32"],
    [bootstrap, s[11], s[12], s[13], s[16]]);
  return finalizedState({
    network: s[0], blockRoot, stateRoot, epoch: s[4], slot: 8n * s[4], height: s[2],
    nativeTimeMs: s[3], rule: s[1], scheduleRoot: s[16], rosterRoot: s[11], continuation, verifierVersion: 1,
  });
}

export function compact(name = "proofnic") {
  assert.ok(Object.hasOwn(pins, name));
  const pin = pins[name];
  const path = name === "prooflive" ? "state/prooflive-link.abi" : "compact/" + name + ".abi";
  const bytes = readFileSync(new URL("../../fixtures/r19/" + path, import.meta.url));
  assert.equal(createHash("sha256").update(bytes).digest("hex"), pin.sha256);
  const [start, initial, evidence] = coder.decode(types, bytes);
  const bootstrap = digest(["bytes32", "bytes32", "bytes32", "bytes32"], [
    tag("RealizedLink.v1"), digest([startType], [start]), digest([pointType], [initial]), helper,
  ]);
  assert.equal(bootstrap, pin.bootstrap);
  const from = checkpoint(initial[1], pin.root, bootstrap);
  const root = from.height === 0n ? start[2] : digest(["bytes32", "uint16", "bytes32", "bytes32"],
    [tag("BlockRoot.v1"), 1, from.stateRoot, initial[0]]);
  assert.equal(root, pin.root);
  if (name === "cross") return { from, evidence, bootstrap };

  // Target is supplied independently of the relay evidence.
  const { record } = name === "prooflive" ? prooflive() : proofnic();
  const block = inspectRecord(record);
  const words = "0x" + record.slice(-17 * 64);
  const [state] = coder.decode([STATE_FIELDS], words);
  return { from, evidence, bootstrap, target: checkpoint(state, block.blockRoot, bootstrap) };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  console.log(decimalJSON({ evidence: compact(process.argv[2]).evidence }));
}
