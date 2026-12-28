// NativeHistoryReader parity. C is a fixed local test state for these reads.
import assert from "node:assert/strict";
import { copyFileSync, mkdirSync, writeFileSync } from "node:fs";
import { AbiCoder } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { getBytes, toUtf8Bytes } from "ethers/utils";
import { FINALIZED, delivery, finalizedState, history, historyAbi, verifyClockPair } from "../dist/index.js";
import { stockPair } from "../examples/clock-pair.mjs";
import { emptyStart, pairFixture } from "./pair-fixture.mjs";

const root = new URL("../../", import.meta.url);
const lab = new URL("../work/clock-pair/", import.meta.url);
function copy(source, destination = source) {
  const file = new URL(destination, lab);
  mkdirSync(new URL(".", file), { recursive: true });
  copyFileSync(new URL(source, root), file);
}
copy("foundry.toml");
copy("fixtures/r19/compact/operator.abi");
copy("sdk/test/SdkClockPair.t.sol", "test/sdk/SdkClockPair.t.sol");
for (const source of ["Outbox", "StateV2", "r19/StateProof"]) copy("src/" + source + ".sol");
for (const source of ["CheckpointBls", "compact/ClockLink", "compact/CompactLink", "compact/LinkProofs",
  "native/NativeBody", "native/NativeEvidence", "native/NativeFfg", "native/NativeRoster",
  "state/IStateBridge", "state/NativeHistory", "state/StateFactFixture"]) {
  copy("test/r19/" + source + ".sol");
}

function sample({ pair, pin, bootstrap, target }) {
  const { earlier, current, proof } = verifyClockPair(pin, pair);
  const end = { record: pair.current, block: current };
  // FixedFactBridge never advances. Its placeholder continuation has no
  // consensus role. Preserve actual record slots at a skipped boundary.
  const fixed = block => finalizedState({ ...block, continuation: bootstrap, verifierVersion: 1 });
  const prior = target ?? fixed(earlier);
  const accepted = fixed(current);
  const wire = history.verify(end, prior, pair.path);
  const explicit = history.ancestry(end, prior, proof);
  assert.equal(wire.decode(historyAbi.encodeFunctionResult("verify", [true])), true);
  assert.equal(explicit.decode(historyAbi.encodeFunctionResult("ancestry", [prior.blockRoot])), prior.blockRoot);
  return [bootstrap, prior, accepted, wire.data, explicit.data];
}

const bootstrap = keccak256(toUtf8Bytes("SDK pair test double"));
const cases = [{}, { earlierHeight: 48, currentHeight: 56, txCount: 3 },
  { earlierHeight: 48, currentHeight: 49, successorSlot: 56 }, { currentSlot: 55 }, { currentSlot: 55, slotMs: 300000 }]
  .map(options => sample({ ...pairFixture(options), bootstrap }));
cases.push(sample({ ...emptyStart(), bootstrap }));
const stock = stockPair();
cases.push(sample(stock));
const samples = "(bytes32," + FINALIZED + "," + FINALIZED + ",bytes,bytes)[]";
const data = AbiCoder.defaultAbiCoder().encode([samples], [cases]);
mkdirSync(new URL("fixtures/", lab), { recursive: true });
writeFileSync(new URL("fixtures/sdk-pairs.abi", lab), getBytes(data));
const trial = "(bytes32," + FINALIZED + "," + FINALIZED + ",bytes32,bytes)";
const encoded = AbiCoder.defaultAbiCoder().encode([trial], [[stock.bootstrap, stock.from, stock.target,
  stock.t.block.blockRoot, delivery(stock.evidence).data]]);
writeFileSync(new URL("fixtures/sdk-trial.abi", lab), getBytes(encoded));
console.log("Prepared", cases.length, "history comparisons in work/clock-pair.");
