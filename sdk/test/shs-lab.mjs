// Local Solidity comparison project, shared by the two registered trials.
import assert from "node:assert/strict";
import { mkdirSync, copyFileSync } from "node:fs";
import { keccak256 } from "ethers/crypto";
import { Bridge, bridgeAbi, facts, factsAbi } from "../dist/index.js";
import { coder } from "../examples/shs.mjs";
import { included } from "./provider.mjs";

export function prepare(lab, name, trial, extra, fixtures) {
  const root = new URL("../../", import.meta.url);
  function copy(source, destination = source) {
    const file = new URL(destination, lab);
    mkdirSync(new URL(".", file), { recursive: true });
    copyFileSync(new URL(source, root), file);
  }
  copy("foundry.toml");
  copy("sdk/test/SdkShs.sol", "test/sdk/SdkShs.sol");
  copy("sdk/test/" + name + ".t.sol", "test/sdk/" + name + ".t.sol");
  for (const source of ["Outbox", "StateV2", "SLH", "r19/ICheckpoints", "r19/IdentityReader",
    "r19/StateProof", "r19/WalletTdhReader"]) copy("src/" + source + ".sol");

  const groups = {
    "": ["CheckedScheduleFixture", "CheckpointBls", "CheckpointFixture", "CheckpointReplay"],
    "state/": ["IStateBridge", "NativeHistory", "StateFacts"],
    "native/": ["NativeBody", "NativeEvidence", "NativeFfg", "NativeRelay", "NativeRoster"],
    "sepolia/": ["CertifiedStanding", "FreshNic", "HashCheckpoint", "SepoliaStream", "SynchronizedStanding"],
    "shs/": ["BlsWindow", "BlsWindow.t", "NativeDuty", "NativeEnrollment", "NativeShs", "NativeShsPieces",
      "ShsLink", "ShsOpenings", "ShsRelay", "ShsRelay.t", "TrialCodec", "TrialDuties",
      "TrialDuties.t", "TrialHistory", ...extra],
  };
  for (const [directory, sources] of Object.entries(groups)) {
    for (const file of sources) copy("test/r19/" + directory + file + ".sol");
  }
  for (const file of fixtures) copy("fixtures/r19/shs/" + file + "-" + trial + ".abi");
  copy("fixtures/r19/lean-xmss/init.bin");
}

export function registration(paths) {
  const names = paths.proofs.map(row => row.key);
  const read = facts.values(paths, names);
  const rows = names.map(key => paths.get(key).value);
  const response = factsAbi.encodeFunctionResult("values", [rows]);
  assert.deepEqual(read.decode(response), rows);
  return [read.data, keccak256(response)];
}

export const sampleType = "(bytes32,bytes32,bytes32,bytes32,address,bytes,bytes,bytes)";

export async function sample(step, claim) {
  const { deployment, fixture, update, provider, hash } = included(step);
  const receipt = await new Bridge(provider, deployment).receipt(hash, update);
  assert.equal(receipt.status, "finalized"); // In-memory RPC fixture only.
  const event = fixture.receipt.logs[0];
  const reply = claim ? factsAbi.encodeFunctionResult("value", [true, claim.value]) : "0x";
  if (claim) assert.equal(claim.query.decode(reply), claim.value);
  const checkpoint = state => keccak256(bridgeAbi.encodeFunctionResult("latest", [state]));
  const eventHash = keccak256(coder.encode(["bytes32[]", "bytes"], [event.topics, event.data]));
  return [
    step.bootstrap, checkpoint(step.from), checkpoint(step.target), eventHash,
    update.operator, fixture.transaction.input, claim?.query.data ?? "0x", reply,
  ];
}
