import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import assert from "node:assert/strict";
import { Interface } from "ethers/abi";
import { bridgeAbi, factsAbi, historyAbi, appsAbi, earlierAbi, packedAbi, recoveryAbi, transactionAbi }
  from "../dist/index.js";

const directory = process.argv[2];
assert.ok(directory, "Pass the Foundry output directory");
function contract(file, name = file, root = directory) {
  const path = resolve(root, file + ".sol", name + ".json");
  return new Interface(JSON.parse(readFileSync(path)).abi);
}

function check(typed, ...compiled) {
  for (const fragment of typed.fragments) {
    const read = fragment.type === "event" ? "getEvent" : "getFunction";
    const selector = fragment.format("sighash");
    const actual = compiled.map(abi => abi[read](selector)).find(Boolean);
    assert.ok(actual, "Missing Solidity signature " + selector);
    assert.equal(actual.format("minimal"), fragment.format("minimal"), selector);
  }
  return typed.fragments.length;
}

const count = check(bridgeAbi, contract("IStateBridge"))
  + check(factsAbi, contract("StateFacts"))
  + check(historyAbi, contract("NativeHistory", "NativeHistoryReader"))
  + check(earlierAbi, contract("EarlierFacts"))
  + check(packedAbi, contract("PackedFacts"))
  + check(transactionAbi, contract("NativeTransaction", "NativeTransactionReader"))
  + check(appsAbi, ...["WalletTdhMint", "CategoryRepGate", "NetworkExhibit"]
    .map(name => contract("Examples", name)));
console.log("Matched", count, "SDK signatures, return types, mutability and indexed event fields.");
if (process.argv[3]) {
  for (const name of ["RecoveryLink", "RecoveryClock"]) {
    const actual = contract("RecoveryLink", name, process.argv[3]);
    console.log("Matched", check(bridgeAbi, actual) + check(recoveryAbi, actual), "entries on", name);
  }
}
