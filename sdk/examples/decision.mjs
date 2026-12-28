// This separate test history realizes a Rule 19 NETWORK decision at epoch 221.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { pathToFileURL } from "node:url";
import { AbiCoder } from "ethers/abi";
import { concat, dataSlice, toBeHex } from "ethers/utils";
import { apps, decimalJSON, inspectRecord, keys, verifyBundle } from "../dist/index.js";

export function decision() {
  const bytes = readFileSync(new URL("../../fixtures/r19/state/network-decision.abi", import.meta.url));
  assert.equal(createHash("sha256").update(bytes).digest("hex"),
    "106d7bcfcc66d727d11952b7bd03a4d8fc9f04626ba844d4ffc29b88991dc1a3");
  const [root, proposal, , value, votes, pending, register, header, words] = AbiCoder.defaultAbiCoder().decode(
    ["bytes32", "bytes32", "bytes32", "bytes", "bytes", "bytes", "bytes", "bytes", "bytes"], bytes);
  assert.equal(root, "0xed7f6cb00b844dbd3aed343954f20c1566461e8712354eecc39e1dcb209423e9");
  const record = concat([toBeHex(221, 8), dataSlice(words, 152, 160), root, header, words]);
  const block = inspectRecord(record);
  assert.equal(block.height, 18n);
  assert.equal(block.rule, 19);
  const names = [keys.proposal(proposal), concat(["0x013d", proposal]), "0x0f010000000000000000", "0x0e060002"];
  const proofs = [value, votes, pending, register].map((stateProof, i) => ({ key: names[i], stateProof, member: true }));
  const bundle = verifyBundle(block, { record, proofs }, names);
  return { bundle, proposal, data: apps.open(bundle, proposal) };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { bundle, proposal, data } = decision();
  console.log(decimalJSON({ blockRoot: bundle.block.blockRoot, proposal, data }));
}
