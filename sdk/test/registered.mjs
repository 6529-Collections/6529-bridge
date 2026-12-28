// Build a local Foundry test project from the exact registered verifier and synthetic fixtures.
import { writeFileSync } from "node:fs";
import { getBytes } from "ethers/utils";
import { registered } from "../examples/registered.mjs";
import { coder } from "../examples/shs.mjs";
import { prepare, registration, sample, sampleType } from "./shs-lab.mjs";

const trial = registered();
const payload = coder.encode([sampleType], [await sample(trial, trial)]);
const check = coder.encode(["bytes", "bytes32"], registration(trial.registration));
const lab = new URL("../work/registered/", import.meta.url);
prepare(lab, "SdkRegistered", "02", ["Registered.t"], ["prefix", "registration", "trial", "suffix", "links", "handover"]);
writeFileSync(new URL("fixtures/sdk.abi", lab), getBytes(payload));
writeFileSync(new URL("fixtures/sdk-registration.abi", lab), getBytes(check));
console.log("Prepared registered trial 02, direct call, read and Advanced log in work/registered.");
