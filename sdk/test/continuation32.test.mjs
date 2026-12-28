// Portable ABI and decision tests with synthetic state, paths, frames and host reads.
import assert from "node:assert/strict";
import test from "node:test";
import { AbiCoder, Interface } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { id } from "ethers/hash";
import { concat, toBeHex } from "ethers/utils";
import { STATE_FIELDS, ZERO, continuation32, recoveryAbi } from "../dist/index.js";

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
  chainId: 31337n, verifierVersion: 32, controller: { address: host,
    runtimeHash: "0x335fe35191d0d1988c977c7a2e83bbdecbc6004a7fa24676cd9acc1d25cf123e" },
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
  modules: "0x9b8a1ee56a9738b43b92e58d97d4cd3f943d6104ee5f3333420c8ead763e32a5" };
const signed = s => concat([toBeHex(0, 44), toBeHex(s, 8), toBeHex(s, 8), root(s - 1), toBeHex(0, 330)]);
const suffix = Array.from({ length: 8 }, (_, i) => [signed(6080 + i), state(6080 + i), "0x", "0x", [], []]);
const links = [[point(6064), point(6079), embedded, [], [], [], suffix]];
const rows = "0x" + "000000000000000102".repeat(256), weightsHash = keccak256(rows);
const scope = joinHash(word(host), origin.bootstrap, word(32), origin.frontierRoot, word(6047), word(20767),
  authorized, weightsHash, keccak256(coder.encode([linkType], [links])));
const cursor = [word(32), root(6079), ZERO, word(6083), word(6083), word(760), root(6083), root(6080),
  ZERO, ZERO, ZERO, ZERO, word(760), word(59 * 32), word(60 * 32)];
const memo = concat([...cursor, ...Array(62 - cursor.length).fill(ZERO)]);
const tag = joinHash(scope, word(4), keccak256(memo));
const event = abi.encodeEventLog("Prepared", [scope, 4, tag, memo]);
const call = (list, weights = rows, start = 0, stop = 4) => abi.encodeFunctionData("prepare",
  [coder.encode(envelope, [list, weights, "0x", start, stop])]);
const prepare = { to: host, value: 0n, data: call(links),
  event: { address: host, data: event.data, topics: Array.from(event.topics) } };
const before = { ...origin, blockNumber: 7n, ethereumBlock: id("seven"), supportedSlot: 6047n,
  publishedRoot: previousRoot, authorized, weightsHash, scope, stop: 4, progress: tag };
const fixed = { ...before, blockNumber: 8n, ethereumBlock: id("eight"), publishedRoot: origin.frontierRoot };
const done = { ...fixed, blockNumber: 9n, ethereumBlock: id("nine"), frontierRoot: pin.selectedRoot,
  publishedRoot: pin.selectedRoot, supportedSlot: 6087n };
const job = continuation32(pin, prepare);
const packet = coder.encode(envelope, [links, rows, memo, 4, 8]);

test("request ancestry for the actual publication, then reuse the identical suffix", async () => {
  assert.deepEqual(job.query, { day: 20767, controller: host, scope, stop: 4,
    progressData: abi.encodeFunctionData("progress", [scope, 4]) });
  assert.equal(job.tag, tag);
  assert.ok(Object.isFrozen(job.query));
  const missing = await job.plan(before, () => before);
  assert.equal(missing.status, "need-ancestry");
  assert.ok(!("data" in missing));
  let reads = 0;
  const catchUp = await job.plan(before, async query => {
    assert.equal(query, job.query);
    ++reads;
    return before;
  }, external);
  assert.equal(reads, 1);
  assert.equal(catchUp.method, "catchUp");
  assert.equal(catchUp.data, abi.encodeFunctionData("catchUp", [packet, external]));
  assert.equal(catchUp.to, host);
  assert.equal(catchUp.value, 0n);
  assert.equal(catchUp.from, pin.operator);
  for (const [first, path] of [[before, external], [before, undefined], [fixed, "0x0100"]]) {
    const next = await job.plan(first, () => fixed, path);
    assert.equal(next.method, "advance");
    assert.equal(next.status, "candidate");
    assert.equal(next.ethereumBlock, fixed.ethereumBlock);
    assert.equal(next.publishedRoot, origin.frontierRoot);
    assert.equal(next.data, abi.encodeFunctionData("advance", [packet]));
    assert.equal(next.digest, keccak256(next.data));
    assert.ok(Object.isFrozen(next));
  }
});

test("a host-selected replacement needs no old sender and cannot change the envelope", async () => {
  const alternate = { ...pin, operator: toBeHex(101, 20) };
  const replacement = continuation32(alternate, prepare);
  const result = await replacement.plan(before, () => {
    alternate.operator = pin.operator;
    return fixed;
  });
  assert.equal(result.from, toBeHex(101, 20));
  assert.equal(result.data, (await job.plan(before, () => fixed)).data);
});

test("suppress duplicates and unconfirmed progress with no outgoing call", async () => {
  for (const initial of [before, fixed, done]) {
    const result = await job.plan(initial, () => done, external);
    assert.equal(result.status, "suppressed");
    assert.equal(result.reason, "already-published");
    assert.ok(!("data" in result));
  }
  for (const [one, two] of [[before, { ...fixed, progress: ZERO }], [{ ...before, progress: ZERO }, fixed]]) {
    const result = await job.plan(one, () => two);
    assert.equal(result.reason, "missing-progress");
    assert.ok(!("data" in result));
  }
});

test("the host recheck must be consistent and must not regress", async () => {
  await assert.rejects(job.plan(before), /recheck/);
  await assert.rejects(job.plan(before, () => { throw Error("unavailable"); }), /unavailable/);
  for (const [one, two] of [[fixed, before], [before, { ...fixed, blockNumber: 7n }],
    [before, { ...fixed, ethereumBlock: before.ethereumBlock }], [before, { ...before, progress: ZERO }],
    [before, { ...before, publishedRoot: fixed.publishedRoot }], [fixed, { ...before, blockNumber: 9n }],
    [done, { ...fixed, blockNumber: 10n }]]) {
    await assert.rejects(job.plan(one, () => two), /conflicting/);
  }
});

test("unknown publication or changed frontier, progress and roster refuse", async () => {
  for (const changed of [{ publishedRoot: id("unknown") }, { frontierRoot: id("unknown") },
    { supportedSlot: 6048n }, { chainId: 1 }, { network: ZERO }, { bootstrap: id("wrong") },
    { controller: { ...origin.controller, runtimeHash: id("wrong") } }, { verifierVersion: 31 },
    { stop: 3 }, { authorized: id("other") }, { weightsHash: id("other") }, { scope: flip(scope) },
    { progress: flip(tag) }, { ethereumBlock: ZERO }, { blockNumber: 0 }, { publishedRoot: pin.selectedRoot }]) {
    await assert.rejects(job.plan({ ...before, ...changed }, () => fixed));
    await assert.rejects(job.plan(before, () => ({ ...fixed, ...changed })));
  }
});

test("strict predecessor paths bind the parent and the selected accumulator", async () => {
  for (const path of [embedded, "0x0100", flip(external), external + "00", external.slice(0, -2),
    external.replace(previousRoot.slice(2), ZERO.slice(2))]) {
    await assert.rejects(job.plan(before, () => before, path));
  }
  for (const [path, failure] of [[external, /successor/], [flip(embedded), /history/], ["0x0100", /hex length/]]) {
    const copy = structuredClone(links);
    copy[0][2] = path;
    assert.throws(() => continuation32(pin, { ...prepare, data: call(copy) }), failure);
  }
});

test("pin deployment, expected destination, membership and exact preparation", () => {
  for (const changed of [{ chainId: 1n }, { verifierVersion: 31 }, { modules: id("other") }, { selectedRoot: id("wrong") },
    { controller: { ...pin.controller, address: pin.operator } }, { scheduleRoot: id("wrong") }, { bootstrap: ZERO },
    { operator: toBeHex(0, 20) }, { previousRoot: id("unknown") }, { frontierRoot: id("unknown") }]) {
    assert.throws(() => continuation32({ ...pin, ...changed }, prepare));
  }
  for (const changed of [{ to: pin.operator }, { value: 1 }, { data: prepare.data + "00" },
    { data: call(links, flip(rows)) }, { data: call(links, rows, 1) }, { data: call(links, rows, 0, 5) },
    { event: { ...prepare.event, address: pin.operator } }, { event: { ...prepare.event, data: prepare.event.data + "00" } }]) {
    assert.throws(() => continuation32(pin, { ...prepare, ...changed }));
  }
  for (let i = 0; i < 4; ++i) {
    const changed = structuredClone(prepare);
    changed.event.topics[i] = flip(changed.event.topics[i]);
    assert.throws(() => continuation32(pin, changed));
  }
  const moved = memo.replace(word(6083).slice(2), word(6084).slice(2));
  const replacement = abi.encodeEventLog("Prepared", [scope, 4, joinHash(scope, word(4), keccak256(moved)), moved]);
  assert.throws(() => continuation32(pin, { ...prepare, event: { ...replacement, address: host } }), /position/);
});
