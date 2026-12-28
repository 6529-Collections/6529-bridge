// Fixed archive examples only. The pins here reproduce the local simulator.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { AbiCoder } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { SET_RECORD_OBSERVATION, decimalJSON, verifySetRecord } from "../dist/index.js";

const origin = {
  network: "0x62acb4e811179fdd14aac510859c81c2d4f49baf1c09f6731edb70b77c6d5c0f",
  scheduleRoot: "0x8db6a2b4551adb8547e1f1231bf087f68584f6790150407b2bc11d09baaf536b",
  verifierVersion: 20,
};
const first = {
  ...origin,
  blockRoot: "0xae3b71a24bd5bf6aa65b219832b3c4f5c8fab51b4daa68ab928061a3e7e93a4c",
  commitment: "0xa69fdc2731cb538475ab28e1aa6decccd0a2b2a6529e593364594fd2ac6720ca",
};
const later = {
  ...origin,
  blockRoot: "0x8b0b7f6faa9479a15a7e9e5ad981fd126fc8f6c040ee1399ac6a214b5e019f70",
  commitment: "0x4ad438e4e2a273fb9550581df77b84a1ede9f6289e6bd773bd7e1dc207ecb034",
};

export function setRecordExample(index = 0) {
  assert.ok([0, 1, 2].includes(index), "Expected a fixed SetRecord example");
  const file = new URL("../../research/r20/examples.json", import.meta.url);
  const fixture = JSON.parse(readFileSync(file, "utf8"));
  assert.equal(fixture.authority, "fixed-examples-only");
  const row = fixture.examples[index];
  const pins = index === 0 ? first : later;
  const evidence = {
    observation: AbiCoder.defaultAbiCoder().encode([SET_RECORD_OBSERVATION], [row]),
    stateProof: row.proof,
  };
  const destinationSeconds = index === 0 ? 1792546500n : 1792546501n;
  const calls = verifySetRecord(pins, evidence, row.proposalId, row.payload, destinationSeconds);
  assert.equal(keccak256(calls.consumeData), row.transactionInputHash);
  return { pins, evidence, calls, destinationSeconds, row, fixture };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [mode = "calls", index = "0"] = process.argv.slice(2);
  assert.ok(["pins", "evidence", "calls"].includes(mode) && /^[012]$/.test(index));
  console.log(decimalJSON(setRecordExample(Number(index))[mode]));
}
