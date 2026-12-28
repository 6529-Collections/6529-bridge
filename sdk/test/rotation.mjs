// Prepare, compile, then bind the SDK fixture to the exact local helper runtimes.
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { keccak256 } from "ethers/crypto";
import { getBytes } from "ethers/utils";
import { rotation, rotationPin } from "../examples/rotation.mjs";
import { coder } from "../examples/shs.mjs";
import { addr } from "./provider.mjs";
import { prepare, registration, sample, sampleType } from "./shs-lab.mjs";

const lab = new URL("../work/rotation/", import.meta.url);
function runtime(name) {
  const path = new URL("work/foundry-out/" + name + ".sol/" + name + ".json", lab);
  const { deployedBytecode: code } = JSON.parse(readFileSync(path, "utf8"));
  assert.deepEqual(code.immutableReferences ?? {}, {});
  assert.deepEqual(code.linkReferences ?? {}, {});
  return code.object;
}

if (process.argv.length === 2) {
  prepare(lab, "SdkRotation", "03", ["RotationDuties", "RotationFixture", "RotationLink",
    "RotationOpenings", "RotationRoster"], ["prefix", "prior", "day1", "day2", "suffix", "links"]);
  console.log("Prepared trial 03. Compile work/rotation, then run this script with --pin.");
} else {
  assert.deepEqual(process.argv.slice(2), ["--pin"]);
  const { config, plan, steps } = rotation();
  const roster = runtime("RotationRoster"), openings = runtime("RotationOpenings");
  const bootstrap = rotationPin(plan, roster, openings);
  const pins = [config, plan, keccak256(roster), keccak256(openings), bootstrap];
  const samples = [];
  for (const [i, step] of steps.entries()) {
    const operator = addr(["b2", "c3", "a1"][i]);
    samples.push(await sample({ ...step, bootstrap, operator }, step.claim));
  }
  const reads = steps.slice(0, 2).map(step => registration(step.duty.paths));
  const data = coder.encode(["bytes32[5]", sampleType + "[3]", "(bytes,bytes32)[2]"], [pins, samples, reads]);
  writeFileSync(new URL("fixtures/sdk-rotation.abi", lab), getBytes(data));
  console.log("Prepared three SDK calls and both raw NIC proofs at bootstrap", bootstrap);
}
