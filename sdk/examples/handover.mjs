// Three local advances on a closed replay. The contract authenticates
// validator votes and the roster. These file pins reproduce its inputs.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { sha256 } from "ethers/crypto";
import { concat, dataLength, dataSlice, hexlify, zeroPadValue } from "ethers/utils";
import { apps, decimalJSON, decodeSuccessor, delivery, facts, history, keys, parseOpening, verifyBundle,
  verifyClockPair, walletStanding } from "../dist/index.js";
import { checkpoint } from "./compact.mjs";
import { delayedLink, delayedOrigin, delayedPair, pointRoot, unpack } from "./delayed.mjs";
import { observation } from "./observations.mjs";

const wallet = "0x7a108fa28e2ed10e39fbee919b8a36d829026ebd";
const files = [
  [354, 20746, "e1599d2a7234fba16d04533ae63bc3b0658fb3f6ef4e0b05303d6f81dfdb9826"],
  [362, 20746, "aa651342749413092eed513aebec0040b850d4dc05a1a758ce0021aef2cb00fc"],
  [391, 20747, "ac7fb24c286724ec293d14f11acbf3e4c627c9081f7cd1a48a77d0c5f79c9a09"],
];
const policy = {
  ruleId: "0x772d61ed465c80ed3a801927d81183895e4d1f37b069bb9ceaef959a7418ab3f",
  minWalletTdh: 26000n, maxAgeMs: 1500000n, maxDayLag: 0,
};

function read(name, digest) {
  const data = readFileSync(new URL(name, import.meta.url));
  assert.equal(sha256(data), "0x" + digest);
  return data;
}

// Mirror the local mint's TDH and time policy before its one-use check.
// Every caller must still prove its own wallet to the application.
export function decision(target, tdh, nowMs) {
  const lag = Number(target.nativeTimeMs / 86400000n) - tdh.cycle;
  if (nowMs < target.nativeTimeMs || nowMs - target.nativeTimeMs > policy.maxAgeMs) return "outside time limit";
  if (tdh.ruleId !== policy.ruleId || lag < 0 || lag > policy.maxDayLag) return "wrong TDH day or rule";
  return tdh.standing.walletTDH < policy.minWalletTdh ? "below minimum" : "eligible";
}

function step(from, bootstrap, evidence, [epoch, day, digest]) {
  const [[selected, , paths, roster, , boundaries, frames]] = unpack([delayedLink], evidence);
  const target = checkpoint(selected[1], pointRoot(selected), bootstrap);
  assert.equal(target.epoch, BigInt(epoch));
  assert.equal(dataSlice(decodeSuccessor(paths[0]).context, 32, 64), from.blockRoot);
  const starts = frames.filter(([, state], i) => !i || state[4] !== frames[i - 1][1][4]);
  assert.equal(starts.length, boundaries.length);
  const observations = starts.map((frame, i) => observation(frame, boundaries[i]));
  assert.deepEqual(observations[0].finalized, { epoch: BigInt(epoch), root: target.blockRoot });
  const support = observations.at(-1).block;
  const nowMs = support.nativeTimeMs + 60000n;

  const claim = JSON.parse(read("../fixtures/handover/" + epoch + ".json", digest));
  const auth = concat(["0x0c12", zeroPadValue(wallet, 32)]);
  const bundle = verifyBundle(target, claim, ["0x0c1a", keys.meta, keys.day(day), auth]);
  const leaf = parseOpening(claim.leaf);
  const tdh = walletStanding(bundle, wallet, leaf);
  const query = facts.walletTdh(bundle, wallet, leaf);
  const mint = apps.mint(bundle, wallet, leaf);
  const ancestry = history.verify(bundle, from, paths[0]);
  return { from, bootstrap, target, evidence, update: delivery(evidence), support, roster, nowMs,
    claim, bundle, leaf, tdh, query, mint, ancestry, decision: decision(target, tdh, nowMs) };
}

export function handover() {
  const root = "../../fixtures/r19/compact/";
  const first = hexlify(read(root + "delay-predecessor-354.abi",
    "72293f189b6ef4799a124c1b5b068285d45052b40cf6624b0d664c487bb4800f"));
  const [start, previous, second, earlier, current, path] = unpack(delayedPair,
    read(root + "delay-pair-362.abi", "b15d0404602a0fd06179bdc57c4c0418bf4ad7cd7bf77fcd5453e7d52b4bbabb"));
  const last = hexlify(read("../fixtures/handover/391.abi",
    "016ab9ceae60de0449e843f26071d4dd3ca3fef015d15d61fa00dfe0f5c899c9"));
  const { from, bootstrap } = delayedOrigin(start);
  const old = step(from, bootstrap, first, files[0]);
  const next = step(old.target, bootstrap, second, files[1]);
  const changed = step(next.target, bootstrap, last, files[2]);

  assert.deepEqual(checkpoint(previous[1], pointRoot(previous), bootstrap), old.target);
  assert.equal(old.target.rosterRoot, from.rosterRoot);
  assert.equal(previous[1][12], next.target.rosterRoot);
  assert.equal(previous[1][13], 2880n); // First slot, independent of produced height.
  assert.equal(next.target.rosterRoot, changed.target.rosterRoot);
  assert.notEqual(old.target.rosterRoot, next.target.rosterRoot);
  assert.deepEqual(old.roster.map(row => row[3]), next.roster.map(row => row[3]));
  assert.equal(changed.roster.length, 0); // Reuse the installed day.
  const pair = verifyClockPair({
    network: from.network, epoch: 363n, slotMs: 30000,
    blockRoot: "0xb3074029eeeaea0321ec73055af50817a2a9df4665ed19874559e73d0de99267",
  }, { earlier, current, path });
  assert.equal(pair.earlier.blockRoot, next.target.blockRoot);
  assert.equal(earlier, next.claim.record);
  return { wallet, policy, steps: [old, next, changed] };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { wallet, policy, steps } = handover();
  const [mode, epoch] = process.argv.slice(2);
  if (mode) {
    const selected = steps.find(s => String(s.target.epoch) === epoch);
    assert.ok(mode === "update" && selected, "Expected update 354, 362 or 391");
    console.log(decimalJSON({ evidence: selected.evidence }));
  } else {
    console.log(decimalJSON({
      description: "Offline projections at one minute after support. The local verifier checks all three advances.",
      wallet, policy,
      steps: steps.map(({ from, target, update, support, roster, tdh, decision }) => ({
        from: from.height, height: target.height, epoch: target.epoch, blockRoot: target.blockRoot,
        rosterDay: target.nativeTimeMs / 86400000n, rosterRoot: target.rosterRoot,
        suppliedWeights: roster.map(row => row[6]), supportSlot: support.slot,
        appliedDay: tdh.cycle, walletTDH: tdh.standing.walletTDH, decision,
        updateBytes: dataLength(update.data), digest: update.digest,
      })),
    }));
  }
}
