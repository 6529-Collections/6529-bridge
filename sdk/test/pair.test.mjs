import assert from "node:assert/strict";
import test from "node:test";
import { concat, dataLength, dataSlice, getBytes, hexlify, toBeHex } from "ethers/utils";
import { Bridge, decodeSuccessor, decimalJSON, delivery, stateFields, verifyClockPair, ZERO } from "../dist/index.js";
import { command } from "../dist/commands.js";
import { previewClockPair } from "../dist/examples/client.js";
import { compact } from "../examples/compact.mjs";
import { stockPair } from "../examples/clock-pair.mjs";
import { observations } from "../examples/observations.mjs";
import { emptyStart, pairFixture } from "./pair-fixture.mjs";
import { caps, digest, harness, operator } from "./provider.mjs";

function changed(value, offset) {
  const bytes = getBytes(value);
  bytes[offset] ^= 1;
  return hexlify(bytes);
}
const { pin, pair, root, stamp, recordSha256 } = pairFixture();

test("the 30-second archive opens both records and uses the earlier one for either route", async () => {
  const x = stockPair();
  const { earlier, current, lagMs, supportMs, proof } = x.result;
  assert.deepEqual([earlier.slot, current.slot, x.t.block.slot, x.h.block.slot], [48n, 56n, 64n, 72n]);
  assert.deepEqual([earlier.height, current.height, x.t.block.height, x.h.block.height], [48n, 56n, 64n, 72n]);
  assert.equal(proof.siblings.length, 5);
  assert.equal(lagMs, 240000n);
  assert.equal(x.window.nativeMs - supportMs, 60000n);
  assert.equal(x.window.nativeMs - earlier.nativeTimeMs, 780000n);
  const limits = { gasLimit: 16_000_000n, maxFeePerGas: 3_000_000_000n, maxPriorityFeePerGas: 1_000_000_000n,
    maxTotalFeeWei: 48_000_000_000_000_000n };
  const { provider, fixture, deployment } = harness(x);
  const bridge = new Bridge(provider, deployment);
  const hash = "0x3b6ccf1c6385210eed215503870977de01de6a301cba8b9d810a2e8386eef18f";
  const expected = delivery(x.evidence);
  assert.equal(expected.digest, hash);
  assert.equal(dataLength(expected.data), 33668);
  const response = await previewClockPair(bridge, operator, x.pin, x.pair, x.window, x.evidence, limits);
  assert.equal(response.digest, hash);
  assert.deepEqual(response.next, x.target);
  const request = decimalJSON({ evidence: x.evidence });
  const call = JSON.parse(command(["update", "INPUT"], () => request));
  assert.equal(call.digest, hash);
  assert.equal(call.value, "0");
  assert.equal(fixture.transferred.length, 0);
});

test("a changed archive, wrong support record or stale observation does not qualify", () => {
  const x = stockPair();
  const { pair, pin, window } = x;
  for (const name of ["earlier", "current", "path"]) {
    const altered = { ...pair, [name]: changed(pair[name], dataLength(pair[name]) - 1) };
    assert.throws(() => verifyClockPair(pin, altered, window));
  }
  assert.throws(() => verifyClockPair({ ...pin, blockRoot: x.h.block.blockRoot }, pair, window), /pinned current/);
  assert.throws(() => verifyClockPair(pin, pair, { ...window, tipSlot: 71n }), /support/);
  assert.throws(() => verifyClockPair(pin, pair, { ...window, nativeMs: window.nativeMs + 30001n }), /support/);
  assert.throws(() => verifyClockPair(pin, pair, { ...window, maxAgeMs: 779999n }), /too old/);
  const args = ["pair", "FILE", pin.network, pin.blockRoot, "7", "30000", "WINDOW"];
  const report = JSON.parse(command(args, name => decimalJSON(name === "FILE" ? pair : window)));
  assert.equal(report.earlier.blockRoot, x.target.blockRoot);
  assert.equal(report.current.blockRoot, pin.blockRoot);
  assert.equal(report.supportMs, String(x.h.block.nativeTimeMs));
  assert.deepEqual(report.freshness, { tipSlot: "72", recordAgeMs: "780000", supportAgeMs: "60000" });
});

test("a compact link's two native Finality openings distinguish E from C", () => {
  const trials = [["proofnic", "0xce077131db3fad50be15dd1104c5f4c14a759afdecbbc9db98864300a2f30a83"],
    ["prooflive", "0x338487814d7e2691eb7175406e81610caa8d059d968a0ac8cf70074e4c81e8d9"]];
  for (const [name, root] of trials) {
    const { evidence, target } = compact(name);
    const { t, h } = observations(evidence, target, 300000);
    assert.deepEqual(t.finalized, { epoch: target.epoch, root: target.blockRoot });
    assert.deepEqual(h.finalized, { epoch: target.epoch + 1n, root });
    assert.equal(t.block.height, target.height + 16n);
    assert.equal(h.block.height, target.height + 24n);
    assert.throws(() => observations(evidence, { ...target, blockRoot: root }, 300000));
    assert.throws(() => observations(evidence, target, 30000));
  }
});

test("prior records open at the successor leaf for dense, sparse and odd-width histories", () => {
  const prior = verifyClockPair({ ...pin, recordSha256 }, pair);
  assert.equal(prior.earlier.blockRoot, root);
  assert.equal(prior.current.blockRoot, pin.blockRoot);
  assert.equal(prior.successorTimeMs, stamp);
  assert.equal(prior.current.nativeTimeMs - prior.earlier.nativeTimeMs, 240000n);
  assert.deepEqual([prior.earlier.slot, prior.earlier.height, prior.current.slot, prior.current.height],
    [48n, 47n, 56n, 54n]);
  assert.equal(prior.proof.txCount, 0);
  assert.equal(dataLength(prior.proof.context), 128);
  const dense = pairFixture({ earlierHeight: 48, currentHeight: 56, txCount: 3 });
  assert.equal(verifyClockPair(dense.pin, dense.pair).proof.txCount, 3);
  const odd = pairFixture({ earlierHeight: 48, currentHeight: 49, successorSlot: 56 });
  const opened = verifyClockPair(odd.pin, odd.pair);
  assert.equal(opened.proof.siblings.length, 2);
  assert.equal(opened.successorTimeMs, opened.current.nativeTimeMs);
});

test("only the caller's current root, network, epoch and matching prior history work", () => {
  const other = pairFixture({ label: "other branch" });
  const reserved = pairFixture({ network: "0xf2da16732d8b1807cf341522824d9942be9c3d21def66ac1ee79610191c7dedf" });
  assert.throws(() => verifyClockPair(reserved.pin, reserved.pair), /Synthetic network/);
  assert.throws(() => verifyClockPair({ ...pin, slotMs: 12000 }, pair), /Unsupported native clock/);
  assert.throws(() => verifyClockPair(pin, other.pair), /pinned current/);
  assert.throws(() => verifyClockPair({ ...pin, epoch: 8n }, pair), /pinned current/);
  assert.throws(() => verifyClockPair({ ...pin, network: root }, pair), /pinned current/);
  assert.throws(() => verifyClockPair(pin, { ...pair, earlier: other.pair.earlier }), /successor parent/);
  assert.throws(() => verifyClockPair(pin, { ...pair, path: other.pair.path }), /successor parent/);
  assert.throws(() => verifyClockPair(pin, { ...pair, current: pair.earlier, earlier: pair.current }));
  assert.throws(() => verifyClockPair(pin, { ...pair, earlier: changed(pair.earlier, 48 + 216) }));
  assert.throws(() => verifyClockPair(pin, { ...pair, current: changed(pair.current, dataLength(pair.current) - 64) }));
  assert.throws(() => verifyClockPair(pin, { ...pair, pin }), /Expected earlier/);
});

test("the archive digest covers proposal bytes outside the block-root commitment", () => {
  for (const key of ["earlier", "current"]) {
    const copy = { ...pair, [key]: changed(pair[key], dataLength(pair[key]) - 577) };
    assert.equal(verifyClockPair(pin, copy).earlier.blockRoot, root);
    assert.throws(() => verifyClockPair({ ...pin, recordSha256 }, copy), /Changed archived record/);
  }
});

test("a successor witness requires exact framing, path length, parent and transaction section", () => {
  const { path } = pair;
  for (const bad of ["0x0100", changed(path, 0), path + "00", dataSlice(path, 0, dataLength(path) - 32),
    changed(path, 166), concat([dataSlice(path, 0, 166), "0x41", "0x" + "00".repeat(65 * 32)])]) {
    assert.throws(() => decodeSuccessor(bad));
  }
  for (const position of [34, 66, 130, 165, 167, dataLength(path) - 1]) {
    assert.throws(() => verifyClockPair(pin, { ...pair, path: changed(path, position) }));
  }
  const n = Number(dataSlice(path, 166, 167));
  const longer = concat([dataSlice(path, 0, 166), toBeHex(n + 1, 1), dataSlice(path, 167), ZERO]);
  const shorter = concat([dataSlice(path, 0, 166), toBeHex(n - 1, 1), dataSlice(path, 167, dataLength(path) - 32)]);
  assert.throws(() => verifyClockPair(pin, { ...pair, path: longer }), /Different transaction history/);
  assert.throws(() => verifyClockPair(pin, { ...pair, path: shorter }), /Missing history sibling/);
  const malformed = pairFixture({ invalidEmpty: true });
  assert.throws(() => verifyClockPair(malformed.pin, malformed.pair), /empty transaction section/);
});

test("a missing C boundary keeps the checkpoint epoch but uses the block's actual slot", () => {
  const missed = pairFixture({ currentSlot: 55 });
  const check = verifyClockPair(missed.pin, missed.pair);
  assert.deepEqual([check.current.epoch, check.current.slot, check.lagMs], [7n, 55n, 210000n]);
  assert.equal(stateFields({ record: missed.pair.current })[4], 6n);
  const replay = { nativeMs: check.supportMs, tipSlot: 72n, maxLagMs: 240000n, maxSupportAgeMs: 90000n };
  assert.equal(verifyClockPair(missed.pin, missed.pair, replay).earlier.height, 47n);
  assert.throws(() => verifyClockPair(missed.pin, missed.pair, { ...replay, maxLagMs: 210000n }), /window/);
  const oneSlot = pairFixture({ currentSlot: 49, currentHeight: 48 });
  assert.equal(verifyClockPair(oneSlot.pin, oneSlot.pair).lagMs, 30000n);
});

test("a preview requires the exact earlier record even when C is ahead of it", async () => {
  const { earlier, current, supportMs } = verifyClockPair(pin, pair);
  const window = { nativeMs: supportMs, tipSlot: 72n, maxLagMs: 240000n, maxSupportAgeMs: 60000n };
  const target = { ...earlier, verifierVersion: 1, continuation: digest("11") };
  const from = { ...target, height: 0n, slot: 0n, epoch: 0n, blockRoot: digest("22"), stateRoot: digest("33"),
    nativeTimeMs: earlier.nativeTimeMs - earlier.slot * 30000n };
  const evidence = "0x01"; // The provider is a test double. No vote verification happens here.
  const { provider, fixture, deployment } = harness({ from, target, bootstrap: digest("44"), evidence });
  const client = new Bridge(provider, deployment);
  const preview = () => previewClockPair(client, operator, pin, pair, window, evidence, caps);
  assert.deepEqual((await preview()).next, target);
  fixture.next = { ...target, ...current };
  await assert.rejects(preview(), /Checkpoint mismatch/);
  const count = fixture.calls.length;
  window.nativeMs += 60001n;
  await assert.rejects(preview(), /stale proof support/);
  assert.equal(fixture.calls.length, count);
  assert.equal(fixture.transferred.length, 0);
});

test("the archived 300 second pair has seven blocks and nine siblings before empty slot 440", () => {
  const archive = emptyStart();
  const result = verifyClockPair(archive.pin, archive.pair);
  assert.equal(result.earlier.blockRoot, "0xc314a4fc580bf871bd593af776524958956799d5f0e8cd47b9c1eec2d1c16732");
  assert.deepEqual([result.earlier.height, result.earlier.slot, result.earlier.epoch], [379n, 432n, 54n]);
  assert.deepEqual([result.current.height, result.current.slot, result.current.epoch], [386n, 439n, 55n]);
  assert.equal(stateFields({ record: archive.pair.current })[4], 54n);
  assert.equal(result.proof.siblings.length, 9);
  assert.equal(result.lagMs, 2100000n);
  assert.equal(result.supportMs - result.earlier.nativeTimeMs, 7200000n);
  assert.throws(() => verifyClockPair({ ...archive.pin, slotMs: 30000 }, archive.pair), /clock or rule/);
  const window = { nativeMs: result.supportMs, tipSlot: 456n, maxLagMs: result.lagMs, maxSupportAgeMs: 90000n };
  assert.throws(() => verifyClockPair(archive.pin, archive.pair, window), /window/);
  assert.equal(verifyClockPair(archive.pin, archive.pair, { ...window, maxLagMs: 2400000n }).lagMs, 2100000n);
});

test("native adjacency, tip freshness, support age and application age use separate bounds", () => {
  for (const options of [{ currentEpoch: 8 }, { currentSlot: 48, currentHeight: 48 }, { currentSlot: 57 },
    { earlierSlot: 47 }, { successorSlot: 48 }, { successorSlot: 57 }, { earlierHeight: 46, currentHeight: 56 },
    { earlierEpoch: 1, earlierHeight: 8, currentHeight: 16 }, { earlierEpoch: 34, slotMs: 300000 }]) {
    const invalid = pairFixture(options);
    assert.throws(() => verifyClockPair(invalid.pin, invalid.pair));
  }
  const { earlier, supportMs } = verifyClockPair(pin, pair);
  const age = { nativeMs: supportMs + 60000n, tipSlot: 72n, maxLagMs: 240000n,
    maxSupportAgeMs: 60000n, maxAgeMs: 780000n };
  assert.equal(verifyClockPair(pin, pair, age).earlier.height, 47n);
  assert.equal(supportMs, earlier.nativeTimeMs + 720000n);
  for (const edit of [{ maxSupportAgeMs: 0n }, { maxSupportAgeMs: 240000n }, { maxLagMs: 239999n },
    { tipSlot: 71n }, { tipSlot: 75n }, { tipSlot: 80n }, { nativeMs: supportMs - 1n },
    { maxSupportAgeMs: 59999n }, { nativeMs: age.nativeMs + 1n }, { maxAgeMs: 779999n }]) {
    assert.throws(() => verifyClockPair(pin, pair, { ...age, ...edit }));
  }
  assert.equal(verifyClockPair(pin, pair, { nativeMs: supportMs + 239999n, tipSlot: 79n,
    maxLagMs: 240000n, maxSupportAgeMs: 239999n }).supportSlot, 72n);
});

test("a valid history hash cannot change the expected successor clock or the roster fix slot", () => {
  for (const successor of [{ epoch: 7 }, { day: 20745 }, { rule: 2 }]) {
    const invalid = pairFixture({ successor });
    assert.throws(() => verifyClockPair(invalid.pin, invalid.pair), /successor context/);
  }
  for (const slotMs of [30000, 300000]) {
    const midnight = 86400000 / slotMs;
    const epoch = midnight / 8 - 3;
    const fixed = { earlierEpoch: epoch, slotMs };
    const sample = pairFixture(fixed);
    const accepted = verifyClockPair(sample.pin, sample.pair);
    assert.equal(accepted.supportSlot, BigInt(midnight));
    const invalid = [{ next: ZERO }, { next: root }, { at: 55 }, { roster: root }, { schedule: root }];
    for (const atCurrent of invalid) {
      const other = pairFixture({ ...fixed, atCurrent });
      assert.throws(() => verifyClockPair(other.pin, other.pair), /roster commitment|adjacent/);
    }
    const atFix = pairFixture({ earlierEpoch: 79200000 / slotMs / 8 - 1, slotMs });
    assert.equal(verifyClockPair(atFix.pin, atFix.pair).current.slot, BigInt(79200000 / slotMs));
    const last = pairFixture({ earlierEpoch: midnight / 8 * 18 - 4, slotMs });
    assert.equal(verifyClockPair(last.pin, last.pair).supportSlot, BigInt(midnight * 18 - 8));
    const noSupport = pairFixture({ earlierEpoch: midnight / 8 * 18 - 3, slotMs });
    assert.throws(() => verifyClockPair(noSupport.pin, noSupport.pair), /adjacent/);
    const beyond = pairFixture({ earlierEpoch: midnight / 8 * 18, slotMs });
    assert.throws(() => verifyClockPair(beyond.pin, beyond.pair), /clock or rule/);
  }
});

test("the offline CLI requires independently supplied pins and reports a local history check", () => {
  const window = { nativeMs: 20746n * 86400000n + 74n * 30000n, tipSlot: 72n, maxLagMs: 240000n,
    maxSupportAgeMs: 60000n, maxAgeMs: 780000n };
  const read = name => decimalJSON(name === "FILE" ? pair : window);
  const args = ["pair", "FILE", pin.network, pin.blockRoot, String(pin.epoch), String(pin.slotMs)];
  const report = JSON.parse(command(args, read));
  assert.equal(report.earlier.blockRoot, root);
  assert.equal(report.current.blockRoot, pin.blockRoot);
  assert.equal(report.successorTimeMs, String(stamp));
  assert.equal(report.freshness, null);
  const fresh = JSON.parse(command([...args, "WINDOW"], read));
  assert.deepEqual(fresh, { ...report, freshness: { tipSlot: "72", recordAgeMs: "780000", supportAgeMs: "60000" } });
  window.maxAgeMs--;
  assert.throws(() => command([...args, "WINDOW"], read), /too old/);
  assert.throws(() => command([...args, "WINDOW", "EXTRA"], read));
  assert.throws(() => command([...args, "WINDOW"], name => name === "FILE" ? read(name)
    : decimalJSON({ ...window, override: true })), /Unexpected window field/);
  assert.throws(() => command(["pair", "FILE"], read));
  assert.throws(() => command(args, () => decimalJSON({ ...pair, root })));
});
