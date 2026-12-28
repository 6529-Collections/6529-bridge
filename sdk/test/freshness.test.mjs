import assert from "node:assert/strict";
import test from "node:test";
import { keccak256, sha256 } from "ethers/crypto";
import { toUtf8Bytes } from "ethers/utils";
import { Bridge, ZERO, bridgeAbi, decimalJSON, finalizedFreshness, quoteFreshness } from "../dist/index.js";
import { command } from "../dist/commands.js";
import { compact } from "../examples/compact.mjs";
import { handover } from "../examples/handover.mjs";
import { prooflive } from "../examples/proofnic.mjs";
import { addr, digest, harness, included } from "./provider.mjs";

const { steps: [old, lagging, current], wallet } = handover();
const { target, claim, nowMs } = current;
const policy = { maxAgeMs: 1800000n, sameUtcDay: true, tdhWallet: wallet };
const wait = 1049743n; // Scenario only. The historical measurement starts at a block timestamp.
const quote = { observedAtMs: nowMs, remainingBudgetMs: wait };
const destination = { chainId: 31337n, bridge: addr("11"), ethereumBlock: digest("55") };
const observed = { ...destination, receiptAtMs: nowMs, observedAtMs: nowMs + wait };
const trusted = { ...destination, ethereumTimeMs: nowMs + 12000n, verifiedAtMs: nowMs + wait, state: target };

test("30-second handover projection spends the budget from the original selected block", () => {
  const atSupport = current.support.nativeTimeMs;
  const first = quoteFreshness(target, claim, policy, { observedAtMs: atSupport, remainingBudgetMs: 60000n + wait });
  assert.equal(first.stage, "advisory");
  assert.equal(first.receipt, null);
  assert.equal(first.observed.ageMs, 960000n);
  assert.equal(first.projected.ageMs, 2069743n);
  assert.equal(first.projected.fresh, false);
  assert.equal(first.ready, false);
  const second = quoteFreshness(target, claim, policy, { ...quote, receiptAtMs: nowMs });
  assert.deepEqual(second.projected, first.projected);
  assert.equal(second.receipt.fresh, true);
  assert.equal(second.receipt.remainingMs, 780000n);
  const immediate = quoteFreshness(target, claim, policy, { ...quote, remainingBudgetMs: 0n });
  assert.equal(immediate.projected.fresh, true);
  assert.equal(immediate.ready, false);
  const onTime = quoteFreshness(target, claim, { ...policy, maxAgeMs: 3600000n }, quote);
  assert.equal(onTime.projected.remainingMs, 1530257n);
  assert.equal(onTime.ready, false);
});

test("only the host's independently authenticated snapshot supports readiness at observation", async () => {
  const { provider, deployment, fixture } = harness(current);
  fixture.state = target;
  const reading = await new Bridge(provider, deployment).snapshot("finalized");
  // Simulate external authentication. The mock provider never establishes Ethereum finality.
  const snapshot = { ...trusted, ethereumBlock: reading.ethereumBlock, state: reading.state };
  const late = finalizedFreshness(target, claim, policy, observed, snapshot);
  assert.equal(late.stage, "host-finalized");
  assert.equal(late.receipt.fresh, true);
  assert.equal(late.verified.fresh, false);
  assert.equal(late.ready, false);
  const exact = { ...policy, maxAgeMs: observed.observedAtMs - target.nativeTimeMs };
  const onTime = finalizedFreshness(target, claim, exact, observed, snapshot);
  assert.equal(onTime.ready, true);
  assert.equal(onTime.observed.remainingMs, 0n);
  assert.equal(onTime.tdhDay, 20747n);
  const later = finalizedFreshness(target, claim, exact,
    { ...destination, observedAtMs: observed.observedAtMs + 1n }, snapshot);
  assert.equal(later.verified.fresh, true);
  assert.equal(later.receipt, null);
  assert.equal(later.ready, false);
  const relay = included(current);
  const bridge = new Bridge(relay.provider, relay.deployment);
  const receipt = await bridge.receipt(relay.hash, relay.update);
  relay.fixture.final = { hash: digest("11"), number: "0x1f" };
  const pending = await bridge.receipt(relay.hash, relay.update);
  assert.deepEqual([pending.status, receipt.status], ["included", "finalized"]);
  for (const unsupported of [reading, relay.hash, pending, receipt, { finalized: true }, { ...trusted, status: "included" }]) {
    assert.throws(() => finalizedFreshness(target, claim, policy, observed, unsupported));
  }
});

test("same UTC day checks the block, the proven wallet cycle and midnight to the millisecond", () => {
  const q = { observedAtMs: lagging.nowMs, remainingBudgetMs: 0n };
  const stale = quoteFreshness(lagging.target, lagging.claim, policy, q);
  assert.equal(stale.sourceDay, 20747n);
  assert.equal(stale.tdhDay, 20746n);
  assert.equal(stale.lastEligibleMs, null);
  assert.equal(stale.observed.fresh, false);
  assert.equal(quoteFreshness(lagging.target, lagging.claim, { ...policy, sameUtcDay: false }, q).observed.fresh, true);
  const noWallet = quoteFreshness(lagging.target, lagging.claim, { maxAgeMs: policy.maxAgeMs, sameUtcDay: true }, q);
  assert.equal(noWallet.tdhDay, null);
  assert.equal(noWallet.observed.fresh, true);
  const midnight = 20747n * 86400000n;
  const both = quoteFreshness(old.target, old.claim, policy, { observedAtMs: midnight - 1n, remainingBudgetMs: 1n });
  assert.equal(both.lastEligibleMs, midnight - 1n);
  assert.equal(both.observed.fresh, true);
  assert.equal(both.projected.fresh, false);
});

test("published Sepolia reading stays historical at both receipt and verification", () => {
  // docs/r19/native-status.md. These timestamps and pins come from the separate offline reader.
  const payload = prooflive(), state = compact("prooflive").target;
  // Reconstruct latest() independently from ethproof.sepolia_status.verified().source_words,
  // unpacking storage slot 25 as four uint64 values in epoch, slot, height, timestamp order.
  assert.equal(keccak256(bridgeAbi.encodeFunctionResult("latest", [state])),
    "0x68321c35d6ee6f60da3cfee60eef3558462eb4406b13c9bf5c8953050e01960b");
  const utc = time => BigInt(Date.parse("2026-12-23T" + time + "Z"));
  const source = { network: "0xbba7d395f170bb143ba61667a68af37dead6985f574efdaeca43d4ded484bd26",
    blockRoot: "0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0", epoch: 232n };
  const dest = { chainId: 11155111n, bridge: "0xece6be5f0968ef4f3d585875b60f3118612406b9",
    ethereumBlock: "0xd957334ebfca8cb732e7b5b147cbd4db1b4071efbf69430aa1876bd67f425593" };
  const receiptAtMs = utc("17:58:48.617"), verifiedAtMs = utc("18:16:41.141");
  assert.equal(receiptAtMs - utc("17:58:40.265"), 8352n);
  assert.equal(utc("18:16:17.743") - utc("17:58:48.000"), wait);
  assert.equal(utc("18:16:17.743") - receiptAtMs, 1049126n);
  const result = finalizedFreshness(source, payload, { ...policy, tdhWallet: payload.wallet },
    { ...dest, receiptAtMs, observedAtMs: verifiedAtMs }, { ...dest, state, ethereumTimeMs: utc("18:03:00"), verifiedAtMs });
  assert.equal(result.block.nativeTimeMs, 1793011200000n);
  assert.equal(result.tdhDay, 20752n);
  assert.equal(result.receipt.fresh, false);
  assert.equal(result.verified.ageMs, verifiedAtMs - 1793011200000n);
  assert.equal(result.ready, false);
});

test("different source pins, state, wallet, deployment and Ethereum block are refused", () => {
  for (const change of [{ network: digest("88") }, { blockRoot: digest("88") }, { epoch: 390n }]) {
    assert.throws(() => quoteFreshness({ ...target, ...change }, claim, policy, quote), /Different source/);
  }
  for (const change of [{ chainId: 1n }, { bridge: addr("66") }, { ethereumBlock: digest("66") },
    { state: old.target }, { state: { ...target, continuation: ZERO } },
    { state: { ...target, nativeTimeMs: nowMs } }, { state: { ...target, stateRoot: digest("66") } }]) {
    assert.throws(() => finalizedFreshness(target, claim, policy, observed, { ...trusted, ...change }));
  }
  const missing = { ...claim, proofs: claim.proofs.slice(1, 2), tdhDay: 20747 };
  assert.throws(() => quoteFreshness(target, missing, policy, quote), /No proof/);
  assert.throws(() => quoteFreshness(target, { ...claim, leaf: old.leaf }, policy, quote), /wallet opening/);
  assert.throws(() => quoteFreshness(target, claim, { ...policy, tdhWallet: addr("66") }, quote), /wallet opening/);
  assert.throws(() => quoteFreshness(target, { ...claim, record: old.claim.record }, policy, quote));
});

test("explicit limits, clock order and unsigned millisecond arithmetic", () => {
  const exact = quoteFreshness(target, claim, { ...policy, maxAgeMs: 0n },
    { observedAtMs: target.nativeTimeMs, remainingBudgetMs: 1n });
  assert.equal(exact.observed.fresh, true);
  assert.equal(exact.projected.fresh, false);
  const max = (1n << 64n) - 1n;
  for (const change of [{ maxAgeMs: undefined }, { sameUtcDay: undefined }, { sameUtcDay: "false" },
    { maxAgeMs: -1 }, { maxAgeMs: max }, { minAgeMs: 0 }, { tdhDay: 20747 }]) {
    assert.throws(() => quoteFreshness(target, claim, { ...policy, ...change }, quote));
  }
  for (const change of [{ observedAtMs: target.nativeTimeMs - 1n }, { receiptAtMs: target.nativeTimeMs - 1n },
    { receiptAtMs: nowMs + 1n }, { observedAtMs: "0123" }, { remainingBudgetMs: 0.5 },
    { remainingBudgetMs: max }, { remainingBudgetMs: undefined }, { finalized: true }]) {
    assert.throws(() => quoteFreshness(target, claim, policy, { ...quote, ...change }));
  }
  for (const change of [{ verifiedAtMs: observed.observedAtMs + 1n }, { ethereumTimeMs: nowMs + 1n },
    { ethereumTimeMs: target.nativeTimeMs - 1000n }, { verifiedAtMs: nowMs }]) {
    assert.throws(() => finalizedFreshness(target, claim, policy, observed, { ...trusted, ...change }), /timeline/);
  }
});

test("offline CLI requires a separate exact digest for a host-authenticated snapshot", () => {
  const run = (mode, clock, ...extra) => {
    const files = { bundle: claim, policy, clock, snapshot: trusted };
    const args = ["freshness", "bundle", target.network, target.blockRoot, String(target.epoch), "policy",
      mode, "clock", ...extra];
    return JSON.parse(command(args, name => decimalJSON(files[name])));
  };
  const hash = sha256(toUtf8Bytes(decimalJSON(trusted)));
  const json = x => JSON.parse(decimalJSON(x));
  assert.deepEqual(run("quote", quote), json(quoteFreshness(target, claim, policy, quote)));
  assert.deepEqual(run("finalized", observed, "snapshot", hash),
    json(finalizedFreshness(target, claim, policy, observed, trusted)));
  assert.throws(() => run("finalized", observed, "snapshot", digest("11")), /Different finalized snapshot/);
  assert.throws(() => run("finalized", observed, "snapshot"));
  assert.throws(() => run("quote", quote, "snapshot", hash));
  assert.throws(() => run("finalized", quote, "snapshot", hash));
  assert.throws(() => run("included", observed, "snapshot", hash));
});
