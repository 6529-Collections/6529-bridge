// Synthetic commitments and unsigned frame markers. No RPC or archive required.
import assert from "node:assert/strict";
import test from "node:test";
import { AbiCoder, Interface } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { id } from "ethers/hash";
import { concat, toBeHex } from "ethers/utils";
import { FRAME, STATE_FIELDS, ZERO, continuation35, planContinuation, recoveryAbi } from "../dist/index.js";

const coder = AbiCoder.defaultAbiCoder();
const abi = new Interface(["function prepare(bytes)", "function advance(bytes)", "function catchUp(bytes,bytes)",
  "function progress(bytes32,uint8) view returns (bytes32)",
  "event Prepared(bytes32 indexed scope,uint8 indexed stop,bytes32 indexed tag,bytes state)"]);
const link = recoveryAbi.getFunction("prepare").inputs[1];
const point = "(bytes32," + STATE_FIELDS + ")";
const envelope = [link, "bytes", "bytes", "uint8", "uint8"];
const hash = (...items) => keccak256(concat(items));
const word = n => toBeHex(n, 32);
const time = slot => 20746 * 86400000 + slot * 300000;
const flip = value => value.slice(0, -1) + (value.endsWith("0") ? "1" : "0");
const deploy = {
  chainId: 31337n, verifierVersion: 35,
  controller: { address: "0x0dcd1bf9a1b36ce34237eeafef220932846bcd82",
    runtimeHash: "0xd733e8c15a9e45f0870a891398866ed84a1669eac6b526eff7bae98ed0fca97f" },
  modules: "0x7865094cb12ac2c2beddbb91b666aa128d454ebb068717c2ca397e29f8bd7b63",
  network: "0x363532392d6272696467652d6f7574626f756e642d6c61622d303032342d3031",
};
const scheduleRoot = "0x9460088f1cf365effafe7a4495ebdef78ff7b521e8b2590743561bc256595b9d";
const host = deploy.controller.address;

// Keep only nodes on the two successor paths. Irrelevant subtrees use opaque dummy commitments.
function history(previous, frontier) {
  const tx = hash(id("6529.BodySection.v1"), ZERO, ZERO);
  const paths = [[264, previous, 1], [6024, frontier, 20]].map(([index, parent, rule]) => {
    const slot = index + 1;
    const context = concat([toBeHex(slot, 8), toBeHex(time(slot), 8), toBeHex(slot >> 3, 8),
      toBeHex(Math.floor(time(slot) / 86400000), 4), toBeHex(rule, 4), parent, ZERO, ZERO]);
    const leaf = hash(id("6529.TxHistoryLeaf.v2"), word(slot), word(time(slot)), keccak256(context), tx, ZERO);
    return { index, context, leaf, siblings: [] };
  });
  let nodes = new Map(paths.map(p => [p.index, p.leaf]));
  for (let width = 6064; width > 1; width = Math.ceil(width / 2)) {
    const next = new Map();
    for (const p of paths) {
      const i = p.index;
      const sibling = nodes.get(i ^ 1) ?? word(width);
      let item = nodes.get(i);
      if ((i ^ 1) < width) {
        p.siblings.push(sibling);
        const pair = i & 1 ? [sibling, item] : [item, sibling];
        item = hash(id("6529.MerkleNode.v1"), ...pair);
      }
      p.index >>= 1;
      next.set(p.index, item);
    }
    nodes = next;
  }
  const [path, embedded] = paths.map(p =>
    concat(["0x0101", p.context, tx, "0x00000000", toBeHex(p.siblings.length, 1), ...p.siblings]));
  return { path, embedded, root: hash(id("6529.TxHistory.v2"), word(6064), nodes.get(0)) };
}

const modules = {
  35: deploy.modules,
  36: "0xb9c32f77ad7fecdefd057e6d2861424e59dffbc7f270be434b22d4eafa3c5fa2",
  37: "0x085319c118077284f1af70bffd88b5f0758556c97bc78e55f98b50c2a104ccfe",
  38: "0x1878f21175f2a0b814bf4f3ba458c0c04ae6209adba8462109a419209f95747c",
  39: "0xefa4865b8442127f7be8c3e0c43aaf019c7a98b12345cf3f41904fd409aa365b",
};

function fixture(seats, version = 35) {
  const previousRoot = seats === 256 ? "0xc7c16382a3636de60e8a113078873fc03da5a44603fc2bbaa27d5432829e1b7e"
    : "0x0ca11e624c9b3a1e9a0682cad51806d0d1a0986d5f823ccf313a7f6f30db446c";
  const frontierRoot = seats === 256 ? "0x9e25ef5685f9b96b26f0235560b4a70a3a94fd975fff058582fb67faa53766b0"
    : "0xeb4fd85c5d32b7ca7646677b02452a698d663241e54f0fcbd3537e3b43996d4f";
  const bootstrap = seats === 256 ? "0x047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83"
    : "0xc6dd73af363bdee03a767c632b7cea9907741b3db889800855c0ae27c9a1c20e";
  const origin = { ...deploy, verifierVersion: version, modules: modules[version], bootstrap, frontierRoot };
  const { path, embedded, root } = history(previousRoot, frontierRoot);
  const authorized = word(seats);
  const state = s => [deploy.network, 20, s, time(s), s >> 3, id("app"), ZERO, ZERO, ZERO, ZERO, ZERO,
    authorized, ZERO, 0, ZERO, root, scheduleRoot];
  const block = s => hash(id("6529.BlockRoot.v1"), word(1),
    keccak256(coder.encode(["bytes32", STATE_FIELDS], [id("6529.State.v2"), state(s)])), word(s));
  const pin = { ...origin, previousRoot, previousHeight: 264, scheduleRoot, seats, operator: toBeHex(91, 20),
    stops: [4, 8], selectedRoot: block(6064) };
  const target = [word(6064), state(6064)], parent = [word(6079), state(6079)];
  const frames = Array.from({ length: 7 }, (_, i) => {
    const s = 6080 + i;
    return [concat([toBeHex(0, 44), toBeHex(s, 8), toBeHex(s, 8), block(s - 1), toBeHex(0, 330)]),
      state(s), "0x01", "0x02", [toBeHex(i, 1)], [[word(i), "0x03"]]];
  });
  const proofs = Array.from({ length: 13 }, (_, i) => toBeHex(i + 1, 2));
  const original = [target, parent, embedded, [], [], proofs, frames];
  const rows = "0x" + "000000000000000102".repeat(seats);
  const source = { fullLink: coder.encode([link], [[original]]), rows };
  const linkHash = keccak256(source.fullLink), weightsHash = keccak256(rows);
  const scope = hash(word(host), bootstrap, word(version), frontierRoot, word(6046), word(20767), authorized,
    weightsHash, linkHash);
  const memos = ["0x"], tags = [ZERO], events = [];
  const hashes = frames.map(frame => keccak256(coder.encode([FRAME], [frame])));
  for (let i = 1; i < 7; i++) {
    const cursor = [word(32), block(6079), ZERO, word(6079 + i), word(6079 + i), word(760), block(6079 + i),
      block(6080), ZERO, ZERO, ZERO, ZERO, word(760), word(59 * 32), word(60 * 32)];
    memos[i] = concat([...cursor, ...Array(62 - cursor.length).fill(ZERO)]);
    const tail = keccak256(coder.encode([point, point, "bytes", "bytes32[]"], [target, parent, proofs[8], hashes.slice(i)]));
    tags[i] = hash(scope, word(i), keccak256(memos[i]), tail);
    const log = abi.encodeEventLog("Prepared", [scope, i, tags[i], memos[i]]);
    events[i] = { address: host, topics: Array.from(log.topics), data: log.data };
  }
  function packet(start, stop) {
    const rest = start ? [target, parent, linkHash, [], [], [proofs[8]], frames.slice(start)] : original;
    return coder.encode(envelope, [[rest], rows, memos[start], start, stop]);
  }
  function prepare(start, stop) {
    return { to: host, value: 0n, data: abi.encodeFunctionData("prepare", [packet(start, stop)]), event: events[stop] };
  }
  function read(stop = 4, number = 101, publishedRoot = previousRoot) {
    return { ...origin, ethereumBlock: word(number), blockNumber: number, supportedSlot: 6046,
      publishedRoot, authorized, weightsHash, scope, stop, progress: tags[stop] };
  }
  return { pin, path, embedded, source, original, scope, read, packet, prepare, tags };
}

const small = fixture(256), large = fixture(1024);

test("both profiles reproduce each absolute stop including the split last frame", async () => {
  for (const f of [small, large]) {
    for (const stops of [[8], [4, 8], [1, 3, 5, 8], [2, 4, 6, 8], [1, 2, 3, 4, 5, 6, 8]]) {
      let start = 0;
      const events = [];
      for (const end of stops) {
        const stop = Math.min(end, 7);
        const pin = { ...f.pin, stops, operator: toBeHex(10 + start, 20) };
        const job = continuation35(pin, events.length ? events : f.source);
        assert.equal(job.tag, f.tags[start]);
        assert.equal(job.query.scope, f.scope);
        assert.equal(job.query.progressData, abi.encodeFunctionData("progress", [f.scope, start]));
        assert.equal(job.query.nextStop, stop);
        const current = f.read(start);
        if (stop < 7) {
          assert.equal(job.query.nextProgressData, abi.encodeFunctionData("progress", [f.scope, stop]));
          current.nextProgress = ZERO;
        } else assert.equal(job.query.nextProgressData, undefined);
        const result = await job.plan(current, q => {
          assert.equal(q, job.query);
          assert.ok(Object.isFrozen(q));
          return current;
        }, f.path);
        assert.equal(result.status, "candidate");
        assert.equal(result.start, start);
        assert.equal(result.stop, stop);
        assert.equal(result.from, pin.operator);
        assert.equal(result.value, 0n);
        const method = stop === 7 ? "catchUp" : "prepare";
        const args = [f.packet(start, stop)];
        if (stop === 7) args.push(f.path);
        assert.equal(result.method, method);
        assert.equal(result.data, abi.encodeFunctionData(method, args));
        if (stop < 7) events.push(f.prepare(start, stop));
        start = stop;
      }
    }
  }
});

const versions = [35, 36, 37, 38, 39];

test("each independently selected verifier accepts its own direct and prepared work", async () => {
  for (const seats of [256, 1024]) {
    const fixtures = versions.map(v => fixture(seats, v));
    assert.equal(new Set(fixtures.map(f => f.scope)).size, versions.length);
    for (const [index, f] of fixtures.entries()) {
      const v = versions[index];
      for (const start of [0, 4]) {
        const job = planContinuation(v, start ? f.pin : { ...f.pin, stops: [8] },
          start ? f.prepare(0, start) : f.source);
        assert.equal(job.query.scope, f.scope);
        const result = await job.plan(f.read(start), () => f.read(start, 102), f.path);
        assert.equal(result.status, "candidate");
        assert.equal(result.data, abi.encodeFunctionData("catchUp", [f.packet(start, 7), f.path]));
      }
    }
  }
});

test("a shared controller cannot substitute another verifier, module set or saved work", async () => {
  for (const v of versions) {
    const f = fixture(1024, v);
    const job = planContinuation(v, f.pin, f.prepare(0, 4));
    for (const other of versions.filter(x => x !== v)) {
      const g = fixture(1024, other);
      assert.throws(() => planContinuation(other, f.pin, f.source));
      assert.throws(() => planContinuation(v, { ...f.pin, modules: g.pin.modules }, f.source));
      assert.throws(() => planContinuation(v, f.pin, g.prepare(0, 4)));
      await assert.rejects(job.plan({ ...f.read(), verifierVersion: other }, () => f.read(), f.path));
      for (const change of [{ modules: g.pin.modules }, { scope: g.scope }, { progress: g.tags[4] }]) {
        await assert.rejects(job.plan(f.read(), () => ({ ...f.read(4, 102), ...change }), f.path));
      }
    }
    if (v !== 35) assert.throws(() => continuation35(f.pin, f.source));
  }
  for (const v of [34, 999, "35", "toString", null]) {
    assert.throws(() => planContinuation(v, small.pin, small.source), /version/);
  }
});

test("a new prepare needs a fresh zero at the requested stop and the exact prior tag", async () => {
  const pin = { ...small.pin, stops: [1, 3, 5, 8] };
  const job = continuation35(pin, small.prepare(0, 1));
  const current = { ...small.read(1), nextProgress: ZERO };
  await assert.rejects(job.plan(current, () => small.read(1)));
  const installed = { ...small.read(1, 103), nextProgress: small.tags[3] };
  const duplicate = await job.plan(current, () => installed);
  assert.equal(duplicate.reason, "already-prepared");
  assert.ok(!("data" in duplicate));
  await assert.rejects(job.plan(current, () => ({ ...current, nextProgress: small.tags[3] })), /conflicting/);
  await assert.rejects(job.plan(current, () => ({ ...current, progress: small.tags[3] })), /progress/);
  const missing = await job.plan(current, () => ({ ...small.read(1, 103), nextProgress: ZERO, progress: ZERO }));
  assert.equal(missing.reason, "missing-progress");
});

test("changing only the publication reuses the exact remaining work and discards the old path", async () => {
  const { pin, prepare, read, path, embedded, packet } = large;
  const job = continuation35(pin, prepare(0, 4));
  const initial = read(), fix = read(4, 105, pin.frontierRoot);
  assert.equal((await job.plan(initial, () => initial)).status, "need-ancestry");
  await assert.rejects(job.plan(initial, () => initial, embedded), /successor/);
  await assert.rejects(job.plan(initial, () => initial, flip(path)), /history/);
  const next = await job.plan(initial, () => fix, path);
  assert.equal(next.data, abi.encodeFunctionData("advance", [packet(4, 7)]));
  const done = { ...read(4, 110, pin.selectedRoot), frontierRoot: pin.selectedRoot, supportedSlot: 6086 };
  const consumed = await job.plan(fix, () => done);
  assert.equal(consumed.reason, "already-published");
  assert.ok(!("data" in consumed));
  await assert.rejects(job.plan(fix, () => read(4, 111)), /conflicting/);
  await assert.rejects(job.plan(initial, () => ({ ...fix, ethereumBlock: initial.ethereumBlock })));
  await assert.rejects(job.plan(initial));
});

test("controller hash alone cannot select a version, deployment or schedule", async () => {
  const { pin, read, prepare } = small;
  const input = prepare(0, 4);
  const job = continuation35(pin, input);
  const oldModules = "0xf26d881efd37ff7b30e6cc96824f660f770ae6227f79dba25c9a8dd10a61b5eb";
  for (const wrong of [{ verifierVersion: 34 }, { chainId: 1 }, { modules: oldModules }, { network: ZERO },
    { bootstrap: large.pin.bootstrap }, { frontierRoot: large.pin.frontierRoot },
    { controller: { ...pin.controller, runtimeHash: flip(pin.controller.runtimeHash) } }]) {
    assert.throws(() => continuation35({ ...pin, ...wrong }, input));
    await assert.rejects(job.plan(read(), () => ({ ...read(), ...wrong })));
  }
  for (const wrong of [{ seats: 1024 }, { previousRoot: large.pin.previousRoot }, { previousHeight: 0 },
    { operator: toBeHex(0, 20) }, { selectedRoot: large.pin.selectedRoot }, { stops: [2, 2, 8] }, { stops: [4, 7] }]) {
    assert.throws(() => continuation35({ ...pin, ...wrong }, input));
  }
  for (const wrong of [{ publishedRoot: id("other") }, { scope: large.scope }, { stop: 1 },
    { progress: large.tags[4] }, { weightsHash: flip(read().weightsHash) }, { supportedSlot: 6047 }]) {
    await assert.rejects(job.plan({ ...read(), ...wrong }, () => read()));
  }
});

test("resumption checks the complete sequence, original link and projected handoff bytes", () => {
  const pin = { ...small.pin, stops: [1, 3, 5, 8] };
  const steps = [small.prepare(0, 1), small.prepare(1, 3), small.prepare(3, 5)];
  for (const missing of [[], [steps[1]], [steps[0], steps[2]], [steps[0], steps[0]], steps.slice().reverse()]) {
    assert.throws(() => continuation35(pin, missing));
  }
  for (const modify of [
    a => { a[0].data += "00"; },
    a => { a[1].value = 1; },
    a => { a[1].event.address = pin.operator; },
    a => { a[2].data = flip(a[2].data); },
    a => { a[0].event.topics[3] = large.tags[1]; },
    a => { a[1].event.topics[2] = word(2); },
    a => { a[2].event.data = a[1].event.data; },
  ]) {
    const copy = structuredClone(steps);
    modify(copy);
    assert.throws(() => continuation35(pin, copy));
  }
  const original = structuredClone(small.original);
  original[6][0][2] = "0xff";
  const altered = [structuredClone(steps[0])];
  const body = coder.encode(envelope, [[original], small.source.rows, "0x", 0, 1]);
  altered[0].data = abi.encodeFunctionData("prepare", [body]);
  assert.throws(() => continuation35(pin, altered), /scope/);
  assert.throws(() => continuation35(pin, { ...small.source, rows: large.source.rows }));
  assert.throws(() => continuation35(pin, { ...small.source, ...steps[0] }));
});
