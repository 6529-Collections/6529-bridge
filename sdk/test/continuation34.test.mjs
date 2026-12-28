// Portable ABI and decision tests with synthetic state, paths, frames and host reads.
import assert from "node:assert/strict";
import test from "node:test";
import { AbiCoder, Interface } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { id } from "ethers/hash";
import { concat, toBeHex } from "ethers/utils";
import { STATE_FIELDS, ZERO, recoveryAbi } from "../dist/index.js";
import { continuation34 } from "../dist/continuation34.js";

const coder = AbiCoder.defaultAbiCoder();
const abi = new Interface(["function prepare(bytes)", "function advance(bytes)", "function catchUp(bytes,bytes)",
  "function progress(bytes32,uint8) view returns (bytes32)",
  "event Prepared(bytes32 indexed scope,uint8 indexed stop,bytes32 indexed tag,bytes state)"]);
const linkType = recoveryAbi.getFunction("prepare").inputs[1];
const envelope = [linkType, "bytes", "bytes", "uint8", "uint8"];
const joinHash = (...values) => keccak256(concat(values));
const word = n => toBeHex(n, 32);
const stamp = slot => 20746 * 86400000 + slot * 300000;
const flip = value => value.slice(0, -1) + (value.endsWith("0") ? "1" : "0");
const host = "0x0dcd1bf9a1b36ce34237eeafef220932846bcd82";
const origin = {
  chainId: 31337n, verifierVersion: 34, controller: { address: host,
    runtimeHash: "0xd733e8c15a9e45f0870a891398866ed84a1669eac6b526eff7bae98ed0fca97f" },
  bootstrap: "0x047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83",
  network: "0x363532392d6272696467652d6f7574626f756e642d6c61622d303032342d3031",
  frontierRoot: "0x9e25ef5685f9b96b26f0235560b4a70a3a94fd975fff058582fb67faa53766b0",
};
const scheduleRoot = "0x9460088f1cf365effafe7a4495ebdef78ff7b521e8b2590743561bc256595b9d";
const previousRoot = "0xc7c16382a3636de60e8a113078873fc03da5a44603fc2bbaa27d5432829e1b7e";

// One shared accumulator. Each path records a different parent, context and sibling sequence.
function history() {
  const tx = joinHash(id("6529.BodySection.v1"), ZERO, ZERO);
  const paths = [[264, previousRoot, 1], [6024, origin.frontierRoot, 20]].map(([index, root, rule]) => {
    const slot = index + 1;
    const context = concat([toBeHex(slot, 8), toBeHex(stamp(slot), 8), toBeHex(slot >> 3, 8),
      toBeHex(Math.floor(stamp(slot) / 86400000), 4), toBeHex(rule, 4), root, ZERO, ZERO]);
    const leaf = joinHash(id("6529.TxHistoryLeaf.v2"), word(slot), word(stamp(slot)), keccak256(context), tx, ZERO);
    return { index, context, leaf, siblings: [] };
  });
  let level = Array(6064).fill(ZERO);
  for (const path of paths) level[path.index] = path.leaf;
  while (level.length > 1) {
    for (const path of paths) {
      const sibling = level[path.index ^ 1];
      if (sibling) path.siblings.push(sibling);
      path.index >>= 1;
    }
    const next = [];
    for (let i = 0; i < level.length; i += 2) {
      next.push(i + 1 < level.length ? joinHash(id("6529.MerkleNode.v1"), level[i], level[i + 1]) : level[i]);
    }
    level = next;
  }
  return { accumulator: joinHash(id("6529.TxHistory.v2"), word(6064), level[0]),
    witnesses: paths.map(p => concat(["0x0101", p.context, tx, "0x00000000", toBeHex(p.siblings.length, 1), ...p.siblings])) };
}
const { accumulator, witnesses: [external, embedded] } = history();
const authorized = id("daily roster");
const state = s => [origin.network, 20, s, stamp(s), s >> 3, id("app"), ZERO, ZERO, ZERO, ZERO, ZERO,
  authorized, ZERO, 0, ZERO, accumulator, scheduleRoot];
const point = s => [word(s), state(s)];
const root = s => joinHash(id("6529.BlockRoot.v1"), word(1),
  keccak256(coder.encode(["bytes32", STATE_FIELDS], [id("6529.State.v2"), state(s)])), word(s));
const pin = { ...origin, previousRoot, scheduleRoot, operator: toBeHex(91, 20), selectedRoot: root(6064),
  modules: "0xf26d881efd37ff7b30e6cc96824f660f770ae6227f79dba25c9a8dd10a61b5eb" };
const signed = s => concat([toBeHex(0, 44), toBeHex(s, 8), toBeHex(s, 8), root(s - 1), toBeHex(0, 330)]);
const suffix = Array.from({ length: 7 }, (_, i) => [signed(6080 + i), state(6080 + i), "0x01", "0x02",
  [toBeHex(i, 1)], [[word(i), "0x03"]]]);
const proofs = Array.from({ length: 13 }, (_, i) => toBeHex(i + 1, 2));
const original = [point(6064), point(6079), embedded, [], [], proofs, suffix];
const rows = "0x" + "000000000000000102".repeat(256), weightsHash = keccak256(rows);

const cursor = [word(32), root(6079), ZERO, word(6083), word(6083), word(760), root(6083), root(6080),
  ZERO, ZERO, ZERO, ZERO, word(760), word(59 * 32), word(60 * 32)];
const memo = concat([...cursor, ...Array(62 - cursor.length).fill(ZERO)]);
const initial = { ...origin, blockNumber: 7n, ethereumBlock: id("seven"), supportedSlot: 6046n,
  publishedRoot: previousRoot, authorized, weightsHash, stop: 4 };
const prepareCall = (link, start = 0, end = 4) => abi.encodeFunctionData("prepare",
  [coder.encode(envelope, [[link], rows, "0x", start, end])]);

// Derive the pair and frame types from the wire and check both independent commitments.
function fixture(link = original) {
  const [selected, parent, , , , openings, frames] = link;
  const full = keccak256(coder.encode([linkType], [[link]]));
  const scope = joinHash(word(host), origin.bootstrap, word(34), origin.frontierRoot, word(6046), word(20767),
    authorized, weightsHash, full);
  const [pointType, , , , , , array] = linkType.arrayChildren.components;
  const remaining = frames.slice(4);
  const digests = remaining.map(f => keccak256(coder.encode([array.arrayChildren], [f])));
  const tail = keccak256(coder.encode([pointType, pointType, "bytes", "bytes32[]"],
    [selected, parent, openings[8], digests]));
  const tag = joinHash(scope, word(4), keccak256(memo), tail);
  const log = abi.encodeEventLog("Prepared", [scope, 4, tag, memo]);
  const input = { to: host, value: 0n, data: prepareCall(link),
    event: { address: host, topics: Array.from(log.topics), data: log.data } };
  const before = { ...initial, scope, progress: tag };
  const fixed = { ...before, blockNumber: 8n, ethereumBlock: id("eight"), publishedRoot: origin.frontierRoot };
  const done = { ...fixed, blockNumber: 9n, ethereumBlock: id("nine"), frontierRoot: pin.selectedRoot,
    publishedRoot: pin.selectedRoot, supportedSlot: 6086n };
  const projected = [selected, parent, full, [], [], [openings[8]], remaining];
  const packet = coder.encode(envelope, [[projected], rows, memo, 4, 7]);
  return { input, scope, tag, full, tail, before, fixed, done, packet };
}
const { input, scope, tag, full, tail, before, fixed, done, packet } = fixture();
const job = continuation34(pin, input);

test("the remaining three frames and only opening eight follow the original digest", async () => {
  for (const count of [9, 13]) {
    const link = structuredClone(original);
    link[5].length = count;
    const f = fixture(link);
    const step = continuation34(pin, f.input);
    assert.equal(step.linkHash, f.full);
    assert.equal(step.tail, tail);
    assert.equal(step.tag, f.tag);
    assert.equal(step.query.scope, f.scope);
    assert.equal(step.query.progressData, abi.encodeFunctionData("progress", [f.scope, 4]));
    const result = await step.plan(f.before, q => {
      assert.equal(q, step.query);
      assert.ok(Object.isFrozen(q));
      return f.fixed;
    });
    assert.equal(result.status, "candidate");
    assert.equal(result.method, "advance");
    assert.equal(result.from, pin.operator);
    assert.equal(result.to, host);
    assert.equal(result.value, 0n);
    assert.equal(result.ethereumBlock, f.fixed.ethereumBlock);
    assert.equal(result.data, abi.encodeFunctionData("advance", [f.packet]));
    assert.equal(result.digest, keccak256(result.data));
  }
});

test("the original link digest binds omitted frames and proofs even when the remaining tail is identical", () => {
  for (const mutate of [a => { a[6][2][2] = "0x10"; }, a => { a[5][0] = "0x21"; }]) {
    const link = structuredClone(original);
    mutate(link);
    const f = fixture(link);
    assert.notEqual(f.full, full);
    assert.notEqual(f.scope, scope);
    assert.equal(f.tail, tail);
    assert.notEqual(f.tag, tag);
    assert.throws(() => continuation34(pin, { ...input, data: f.input.data }), /scope/);
  }
});

test("the tail binds terminal opening, signed bytes, frame state, votes and transaction metadata", () => {
  for (const mutate of [a => { a[5][8] = flip(a[5][8]); }, a => { a[6][6][0] = flip(a[6][6][0]); },
    a => { a[6][5][1][5] = word(12); }, a => { a[6][4][4][0] = "0xcc"; },
    a => { a[6][6][5][0][1] = "0xaa"; }]) {
    const link = structuredClone(original);
    mutate(link);
    const f = fixture(link);
    assert.notEqual(f.tail, tail);
    assert.notEqual(f.full, full);
    const fresh = structuredClone(f.input);
    fresh.event.topics[3] = joinHash(f.scope, word(4), keccak256(memo), tail);
    assert.throws(() => continuation34(pin, fresh), /tag/);
  }
  const legacy = structuredClone(input);
  legacy.event.topics[3] = joinHash(scope, word(4), keccak256(memo));
  assert.throws(() => continuation34(pin, legacy), /tag/);
});

test("the current publication selects the branch, an unconfirmed or consumed job yields no calldata", async () => {
  const wait = await job.plan(before, () => before);
  assert.equal(wait.status, "need-ancestry");
  assert.ok(!("data" in wait));
  const withPath = await job.plan(before, () => before, external);
  assert.equal(withPath.data, abi.encodeFunctionData("catchUp", [packet, external]));
  assert.equal((await job.plan(before, () => fixed, external)).data, abi.encodeFunctionData("advance", [packet]));
  await assert.rejects(job.plan(before, () => before, embedded), /successor/);
  await assert.rejects(job.plan(before, () => before, flip(external)), /history/);
  for (const [a, b, reason] of [[before, done, "already-published"], [done, done, "already-published"],
    [{ ...before, progress: ZERO }, fixed, "missing-progress"], [before, { ...fixed, progress: ZERO }, "missing-progress"]]) {
    const result = await job.plan(a, () => b);
    assert.equal(result.status, "suppressed");
    assert.equal(result.reason, reason);
    assert.ok(!("data" in result));
  }
});

test("unknown roots, untrusted deployment inputs and stale progress stop the relay", async () => {
  for (const changed of [{ chainId: 1n }, { verifierVersion: 32 }, { modules: flip(pin.modules) },
    { operator: toBeHex(0, 20) }, { previousRoot: flip(previousRoot) }, { frontierRoot: flip(pin.frontierRoot) },
    { scheduleRoot: flip(scheduleRoot) }, { selectedRoot: flip(pin.selectedRoot) }]) {
    assert.throws(() => continuation34({ ...pin, ...changed }, input));
  }
  for (const changed of [{ publishedRoot: id("unknown") }, { frontierRoot: pin.selectedRoot }, { scope: flip(scope) },
    { controller: { ...origin.controller, runtimeHash: id("wrong") } }, { network: flip(pin.network) },
    { bootstrap: flip(pin.bootstrap) }, { verifierVersion: 33 }, { weightsHash: flip(weightsHash) },
    { authorized: flip(authorized) }, { stop: 3 }, { progress: flip(tag) }, { supportedSlot: 6047n }]) {
    await assert.rejects(job.plan({ ...before, ...changed }, () => fixed));
    await assert.rejects(job.plan(before, () => ({ ...fixed, ...changed })));
  }
  await assert.rejects(job.plan(before), /recheck/);
  await assert.rejects(job.plan(fixed, () => before), /conflicting/);
  await assert.rejects(job.plan(before, () => ({ ...fixed, ethereumBlock: before.ethereumBlock })), /conflicting/);
  await assert.rejects(job.plan(fixed, () => ({ ...before, blockNumber: 9 })), /conflicting/);
});

test("require a complete preparation and exact event positions before considering a replacement", () => {
  for (const mutate of [a => { a[2] = full; }, a => { a[2] = flip(embedded); }, a => { a[5] = [proofs[8]]; },
    a => { a[5].pop(); }, a => { a[5][8] = "0x"; }, a => { a[6].reverse(); },
    a => { a[6].pop(); }, a => { a[6].push(a[6][6]); }]) {
    const link = structuredClone(original);
    mutate(link);
    assert.throws(() => continuation34(pin, { ...input, data: prepareCall(link) }));
  }
  for (const changed of [{ value: 1 }, { to: pin.operator }, { data: input.data + "00" },
    { data: prepareCall(original, 1, 4) }, { data: prepareCall(original, 0, 5) },
    { event: { ...input.event, address: pin.operator } }, { event: { ...input.event, data: input.event.data + "00" } }]) {
    assert.throws(() => continuation34(pin, { ...input, ...changed }));
  }
  const moved = memo.replace(word(6083).slice(2), word(6084).slice(2));
  const event = abi.encodeEventLog("Prepared", [scope, 4, joinHash(scope, word(4), keccak256(moved), tail), moved]);
  assert.throws(() => continuation34(pin, { ...input, event: { ...event, address: host } }), /position/);
});
