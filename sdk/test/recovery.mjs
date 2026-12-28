// Materialize calls, queries and log digests for an isolated Forge project.
import assert from "node:assert/strict";
import { copyFileSync, mkdirSync, writeFileSync } from "node:fs";
import { AbiCoder } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { getBytes } from "ethers/utils";
import { ZERO, bridgeAbi, factsAbi, recoveryAbi } from "../dist/index.js";
import { recovery, recoveryClock } from "../examples/recovery.mjs";
import { interrupted } from "./interrupted.mjs";

const root = new URL("../../", import.meta.url);
const lab = new URL("../work/recovery/", import.meta.url);
function copy(source, destination = source) {
  const file = new URL(destination, lab);
  mkdirSync(new URL(".", file), { recursive: true });
  copyFileSync(new URL(source, root), file);
}
copy("foundry.toml");
copy("sdk/test/SdkRecovery.t.sol", "test/sdk/SdkRecovery.t.sol");
for (const file of ["Outbox", "StateV2", "r19/ICheckpoints", "r19/StateProof", "r19/WalletTdhReader"]) {
  copy("src/" + file + ".sol");
}
for (const file of ["CheckpointBls", "state/IStateBridge", "state/NativeHistory", "state/StateFacts",
  "compact/RecoveryLink", "compact/ClockLink", "compact/CompactLink", "compact/LinkProofs", "native/NativeEvidence",
  "native/NativeBody", "native/NativeFfg", "native/NativeRoster"]) copy("test/r19/" + file + ".sol");
copy("fixtures/r19/compact/recovery/prooflive.abi");
copy("fixtures/r19/native/clock.abi");

const coder = AbiCoder.defaultAbiCoder();
const trial = recovery();
const clock = recoveryClock();
function checks({ scope, published, publishedThrough, days }) {
  const pairs = [];
  const add = (abi, name, args, response) =>
    pairs.push([abi.encodeFunctionData(name, args), abi.encodeFunctionResult(name, response)]);
  add(bridgeAbi, "latest", [], [published]);
  add(recoveryAbi, "scope", [], [scope]);
  add(recoveryAbi, "publishedThrough", [], [publishedThrough]);
  for (const row of days) {
    const { day, installed, authorized, progress } = row;
    add(recoveryAbi, "progress", [day], [progress?.height ?? 0, progress?.root ?? ZERO, progress?.roster ?? ZERO]);
    add(recoveryAbi, "installed", [day], [installed ?? ZERO]);
    add(recoveryAbi, "authorized", [day], [authorized ?? ZERO]);
  }
  return pairs;
}
function digest(abi, name, args) {
  const event = abi.encodeEventLog(abi.getEvent(name), args);
  return keccak256(coder.encode(["bytes32[]", "bytes"], [event.topics, event.data]));
}
const { address, bootstrap, statuses, actions, target, query, value } = trial;
const logs = actions.slice(0, 2).map(a =>
  digest(recoveryAbi, "Prepared", [statuses[0].scope, a.day, a.prior, a.roster]));
logs.push(digest(bridgeAbi, "Advanced", [target.blockRoot, target.height, target.stateRoot, target.nativeTimeMs]));
const answer = factsAbi.encodeFunctionResult("value", [true, value]);
assert.equal(query.decode(answer), value);
const data = coder.encode(["(address,bytes32,(bytes,bytes)[][],bytes[3],bytes32[3],bytes,bytes)"],
  [[address, bootstrap, statuses.map(checks), actions.slice(0, 3).map(a => a.data), logs, query.data, answer]]);
const origin = checks({
  published: clock.from, scope: clock.scope, publishedThrough: 20746,
  days: [{ day: 20746, authorized: clock.from.rosterRoot }, { day: 20747 }],
});
const clockData = coder.encode(["address", "bytes32", "(bytes,bytes)[]"], [clock.address, clock.bootstrap, origin]);
const { current, resumed, calls } = interrupted(trial);
const alternative = coder.encode(["bytes[3]", "(bytes,bytes)[]", "(bytes,bytes)[]"],
  [calls, checks(current), checks(resumed)]);
writeFileSync(new URL("fixtures/sdk-recovery.abi", lab), getBytes(data));
writeFileSync(new URL("fixtures/sdk-clock.abi", lab), getBytes(clockData));
writeFileSync(new URL("fixtures/sdk-resume.abi", lab), getBytes(alternative));
console.log("Prepared two handovers, one publication and a separate clock origin in work/recovery.");
