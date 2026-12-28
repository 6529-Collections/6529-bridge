// Generate a self-contained Foundry test in sdk/work. No external provider or signing.
import { copyFileSync, mkdirSync, writeFileSync } from "node:fs";
import { AbiCoder } from "ethers/abi";
import { getBytes } from "ethers/utils";
import { compact } from "../examples/compact.mjs";
import { proofnic, prooflive } from "../examples/proofnic.mjs";
import { detached, earlier, transaction } from "./archive.mjs";
import {
  AGGREGATE_REP, FINALIZED, apps, earlierAbi, earlierValue, facts, factsAbi, history, historyAbi, openValue, packedAbi,
  packedValues, transactionAbi, verifyBundle, walletStanding,
} from "../dist/index.js";

const fixture = proofnic();
const { wallet, principal, category, leaf } = fixture;
const { target, bootstrap } = compact();
const bundle = verifyBundle(target, fixture);
const names = bundle.proofs.map(p => p.key);
const values = names.map(k => bundle.get(k).value ?? "0x");
const { cycle, ruleId, standing } = walletStanding(bundle, wallet, leaf);

// Reader indices correspond to the targets array in SdkInterop.t.sol.
const abi = { facts: factsAbi, earlier: earlierAbi, packed: packedAbi, transaction: transactionAbi, history: historyAbi };
const rows = [];
function add(query, fields, separate = false) {
  const codec = abi[query.target];
  const method = codec.getFunction(query.data.slice(0, 10));
  const result = codec.encodeFunctionResult(method, fields);
  query.decode(result);
  rows.push([separate ? 5 : Object.keys(abi).indexOf(query.target), query.data, result]);
}

for (const key of names) {
  const row = bundle.get(key);
  add(facts.value(bundle, key), [row.member, row.value ?? "0x"]);
}
add(facts.values(bundle, names), [values]);
add(packedValues(bundle, names), [values]);
add(facts.identity(bundle, wallet), [principal, true]);
add(facts.walletTdh(bundle, wallet, leaf), [cycle, ruleId, standing]);
add(facts.rating(bundle, principal, { matter: "nic" }), [36n, 1n, true]);
add(facts.rating(bundle, principal, { matter: "rep", category }), [0n, 0n, false]);
for (const { pin, proof, via } of earlier()) {
  const key = pin.stateKeys[0];
  const query = earlierValue(bundle, pin.finalizedRoot, key, proof, via);
  const prior = openValue(pin.finalizedRoot, key, proof);
  add(query, [[pin.finalizedEpoch, pin.finalizedHeight, prior.nativeTimeMs, 7, true, prior.value]]);
}
add(history.verify(bundle, target, "0x0100"), [false]);
const tx = transaction();
for (const paired of [true, false]) {
  const opening = paired ? tx.paired : tx.included;
  const query = history.transaction(bundle, { ...tx, index: 0, opening });
  add(query, [[1867, tx.blockRoot, tx.signaturesHash, paired, 0, 0, paired ? 3315200000000000n : 0n, paired ? 172600n : 0n]]);
}

const d = detached();
add(facts.outcome(d.claims, d.decision, d.atMs), d.result, true);
d.serials.forEach((serial, i) => add(facts.unit(d.claims, d.work, 3, serial), d.units[i], true));
const detachedState = { ...d.claims.block, continuation: "0x" + "01".repeat(32), verifierVersion: 1 };
const rowType = "(uint8,bytes,bytes)[]";
const calls = AbiCoder.defaultAbiCoder().encode([FINALIZED, FINALIZED, "bytes32", rowType],
  [target, detachedState, bootstrap, rows]);

// In the second test the SDK's application call must authenticate the new block first.
const offset = rows.length;
const positive = prooflive();
const update = compact("prooflive");
const actual = verifyBundle(update.target, positive);
const ids = actual.proofs.map(p => p.key);
const stored = ids.map(k => actual.get(k).value ?? "0x");
for (const key of ids) {
  const row = actual.get(key);
  add(facts.value(actual, key), [row.member, row.value ?? "0x"]);
}
add(facts.values(actual, ids), [stored]);
add(packedValues(actual, ids), [stored]);
add(facts.identity(actual, positive.wallet), [positive.principal, true]);
const daily = walletStanding(actual, positive.wallet, positive.leaf);
add(facts.walletTdh(actual, positive.wallet, positive.leaf), [daily.cycle, daily.ruleId, daily.standing]);
add(facts.rating(actual, positive.principal, { matter: "nic" }), [36n, 1n, true]);
for (const id of [AGGREGATE_REP, positive.category]) {
  add(facts.rating(actual, positive.principal, { matter: "rep", category: id }), [17n, 1n, true]);
}
const admission = apps.advanceAndEnter(actual, positive.wallet, positive.category, update.evidence);
const live = AbiCoder.defaultAbiCoder().encode([FINALIZED, "address", "bytes32", "bytes32", "bytes", rowType],
  [update.target, positive.wallet, positive.principal, positive.category, admission, rows.slice(offset)]);

// Keep the project's compiler profile and read permissions.
const root = new URL("../../", import.meta.url);
const lab = new URL("../work/interop/", import.meta.url);
function copy(source, destination = source) {
  const path = new URL(destination, lab);
  mkdirSync(new URL(".", path), { recursive: true });
  copyFileSync(new URL(source, root), path);
}
copy("foundry.toml");
copy("sdk/test/SdkInterop.t.sol", "test/sdk/SdkInterop.t.sol");
for (const file of ["AssetTokens", "Outbox", "StateV2", "r19/ICheckpoints", "r19/StateProof", "r19/WalletTdhReader"]) {
  copy("src/" + file + ".sol");
}
for (const file of ["IStateBridge", "StateFactFixture", "StateFacts", "EarlierFacts", "PackedFacts",
  "NativeTransaction", "NativeHistory", "StateFactLink", "Examples"]) {
  copy("test/r19/state/" + file + ".sol");
}
for (const file of ["CheckpointBls", "compact/CompactLink", "compact/LinkProofs", "native/NativeEvidence",
  "native/NativeBody", "native/NativeFfg", "native/NativeRoster"]) {
  copy("test/r19/" + file + ".sol");
}
copy("fixtures/r19/state/prooflive-link.abi");
writeFileSync(new URL("fixtures/calls.abi", lab), getBytes(calls));
writeFileSync(new URL("fixtures/admission.abi", lab), getBytes(live));
console.log("Prepared the atomic SDK admission and", rows.length, "read calls in work/interop.");
