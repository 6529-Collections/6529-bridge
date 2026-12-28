// Portable encoding tests. The synthetic host and unsigned frame markers
// below cannot establish that any on-chain progress exists.
import assert from "node:assert/strict";
import test from "node:test";
import { AbiCoder, Interface } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { id } from "ethers/hash";
import { concat, dataSlice, toBeHex } from "ethers/utils";
import { STATE_FIELDS, ZERO, decimalJSON, recoveryAbi, resumeRelayV29 } from "../dist/index.js";
import { command } from "../dist/commands.js";

const coder = AbiCoder.defaultAbiCoder();
const abi = new Interface(["function prepare(bytes)", "function advance(bytes)",
  "event Prepared(bytes32 indexed scope,uint8 indexed stop,bytes32 indexed tag,bytes state)"]);
const linkType = recoveryAbi.getFunction("prepare").inputs[1];
const envelope = [linkType, "bytes", "bytes", "uint8", "uint8"];
const hash = (types, args) => keccak256(coder.encode(types, args));
const word = n => toBeHex(n, 32);
const controller = {
  address: "0x0dcd1bf9a1b36ce34237eeafef220932846bcd82",
  runtimeHash: "0xe22414fe6e56d8da298d0d852d50166af1096907646c7ea662c20fb46568cc54",
};
const bootstrap = "0x047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83";
const network = "0x363532392d6272696467652d6f7574626f756e642d6c61622d303032342d3031";
const scheduleRoot = id("synthetic schedule"), authorized = id("roster");
const source = { controller, bootstrap, network, acceptedRoot: id("prior"), verifierVersion: 29, chainId: 31337n };
const slot = 6064, day = 20767;
const state = s => [network, 20, s, 20746 * 86400000 + s * 300000, Math.floor(s / 8),
  id("app"), ZERO, ZERO, ZERO, ZERO, ZERO, authorized, ZERO, 0, ZERO, id("history"), scheduleRoot];
const point = s => [word(s), state(s)];
const root = s => hash(["bytes32", "uint16", "bytes32", "bytes32"], [id("6529.BlockRoot.v1"), 1,
  hash(["bytes32", STATE_FIELDS], [id("6529.State.v2"), state(s)]), word(s)]);
const pins = { ...source, selectedRoot: root(slot), scheduleRoot };
const signed = i => concat([toBeHex(0, 44), toBeHex(slot + 16 + i, 8), toBeHex(slot + 16 + i, 8),
  root(slot + 15 + i), toBeHex(0, 330)]);
const suffix = Array.from({ length: 8 }, (_, i) => [signed(i), state(slot + 16 + i), "0x", "0x", [], []]);
const links = [[point(slot), point(slot + 15), "0x0100", [], [], [], suffix]];
const rows = "0x" + "000000000000000102".repeat(256);
const weightsHash = keccak256(rows), supportedSlot = 6047n;
const scope = hash(["address", "bytes32", "uint32", "bytes32", "uint64", "uint32", "bytes32", "bytes32", "bytes32"],
  [controller.address, bootstrap, 29, source.acceptedRoot, supportedSlot, day, authorized, weightsHash,
    hash([linkType], [links])]);

function work(stop) {
  if (!stop) return "0x";
  // ABI tuple with a 32-byte outer offset, 59 fixed words and two empty byte arrays.
  const epoch = slot / 8 + 2;
  const cursor = slot + 15 + stop;
  const words = [root(slot + 15), ZERO, word(cursor), word(cursor), word(epoch), root(cursor), root(slot + 16),
    ZERO, ZERO, ZERO, ZERO, word(epoch), word(59 * 32), word(60 * 32)];
  return concat([word(32), ...words, ...Array(59 - words.length + 2).fill(ZERO)]);
}

function call(start, stop, data = links, weights = rows, memo = work(start)) {
  const body = coder.encode(envelope, [data, weights, memo, start, stop]);
  return abi.encodeFunctionData(stop === 8 ? "advance" : "prepare", [body]);
}

function fixture(start = 0, through = 4) {
  const tag = hash(["bytes32", "uint8", "bytes32"], [scope, through, keccak256(work(through))]);
  const event = abi.encodeEventLog("Prepared", [scope, through, tag, work(through)]);
  const preparation = { to: controller.address, value: 0n, data: call(start, through),
    event: { address: controller.address, topics: Array.from(event.topics), data: event.data } };
  const initial = { ...source, supportedSlot, day, authorized, weightsHash, tag, prepared: true,
    blockNumber: 50n, ethereumBlock: id("block 50") };
  return structuredClone({ pins, preparation, initial, recheck: { ...initial, blockNumber: 51n,
    ethereumBlock: id("block 51") }, stop: 8 });
}
const run = offer => resumeRelayV29(offer.pins, offer.preparation, offer.initial, () => offer.recheck, offer.stop);

test("each caller reconstructs an exact next step from public prepare calldata, log and fresh host reads", async () => {
  for (const [from, through, stop] of [[0, 1, 3], [0, 4, 8], [3, 5, 8], [5, 6, 7], [6, 7, 8]]) {
    const offer = fixture(from, through);
    let checked = 0;
    const result = await resumeRelayV29(offer.pins, offer.preparation, offer.initial, async query => {
      assert.deepEqual(query, { controller: controller.address, day, tag: offer.initial.tag });
      assert.ok(Object.isFrozen(query));
      checked++;
      return offer.recheck;
    }, stop);
    assert.equal(checked, 1);
    assert.equal(result.status, "candidate");
    assert.equal(result.scope, scope);
    assert.equal(result.tag, offer.initial.tag);
    assert.equal(result.value, 0n);
    assert.equal(result.to, controller.address);
    assert.equal(result.method, stop === 8 ? "advance" : "prepare");
    assert.equal(result.data, call(through, stop));
    assert.equal(result.digest, keccak256(result.data));
    assert.equal(result.ethereumBlock, offer.recheck.ethereumBlock);
    assert.ok(Object.isFrozen(result));
  }
});

test("a confirmed tag cannot survive a change of controller state during handoff", async () => {
  const offer = fixture();
  const read = get => resumeRelayV29(offer.pins, offer.preparation, offer.initial, get, 8);
  await assert.rejects(read(undefined), /recheck/);
  await assert.rejects(read(async () => { throw new Error("No current view"); }), /current view/);
  assert.equal((await read(() => structuredClone(offer.initial))).data, call(4, 8));
  for (const delta of [
    { prepared: false }, { prepared: 1 }, { acceptedRoot: pins.selectedRoot }, { authorized: ZERO },
    { weightsHash: id("other weights") }, { supportedSlot: 6046n }, { tag: word(99) },
    { blockNumber: 49n }, { blockNumber: 50n }, { ethereumBlock: offer.initial.ethereumBlock },
    { network: pins.scheduleRoot }, { bootstrap: source.acceptedRoot }, { chainId: 1n },
    { verifierVersion: 28 }, { day: day + 1 }, { controller: { ...controller, runtimeHash: id("other code") } },
  ]) {
    await assert.rejects(read(() => ({ ...offer.recheck, ...delta })));
  }
  let checked = false;
  await assert.rejects(resumeRelayV29(pins, offer.preparation, { ...offer.initial, prepared: false },
    () => { checked = true; return offer.recheck; }, 8), /Unconfirmed/);
  assert.equal(checked, false);
});

test("the host callback cannot replace the selection or call after the first read", async () => {
  const offer = fixture();
  const result = await resumeRelayV29(offer.pins, offer.preparation, offer.initial, async () => {
    offer.pins.selectedRoot = word(7);
    offer.preparation.data = call(0, 6);
    offer.preparation.event = fixture(0, 6).preparation.event;
    return offer.recheck;
  }, 8);
  assert.equal(result.selected, pins.selectedRoot);
  assert.equal(result.data, call(4, 8));
});

test("the public call, event, link and entire work value must agree with the host", async () => {
  for (const change of [
    o => { o.pins.network = id("different"); }, o => { o.pins.selectedRoot = word(19); },
    o => { o.pins.scheduleRoot = id("wrong"); }, o => { o.pins.verifierVersion = 27; },
    o => { o.preparation.value = 1n; }, o => { o.preparation.to = toBeHex(10, 20); },
    o => { o.preparation.data = call(0, 8); }, o => { o.preparation.data += "00"; },
    o => { o.preparation.data = call(0, 4, links, rows.slice(0, -2) + "01"); },
    o => { o.preparation.data = call(0, 4, links, rows, work(4)); },
    o => { o.preparation.data = call(2, 4, links, rows, work(3)); },
    o => { const other = structuredClone(links); other[0][2] = "0x0101"; o.preparation.data = call(0, 4, other); },
    o => { o.preparation.event.address = toBeHex(20, 20); }, o => { o.preparation.event.topics.pop(); },
    o => { o.preparation.event.data += "00"; }, o => { o.preparation.event.data = fixture(0, 3).preparation.event.data; },
    o => { const e = o.preparation.event; e.data = dataSlice(e.data, 0, 128) + word(2).slice(2) + dataSlice(e.data, 160).slice(2); },
    ...[0, 1, 2, 3].map(i => o => { o.preparation.event.topics[i] = word(3); }),
    ...[0, 3, 4, 9, "08", 4.5].map(n => o => { o.stop = n; }),
  ]) {
    const offer = fixture();
    change(offer);
    await assert.rejects(run(offer));
  }
});

test("the V29 command opens the separate recheck last and never treats progress as acceptance", async () => {
  const offer = fixture();
  const args = ["relay-v29", "preparation", "pins", "initial", "recheck", "8"];
  const visited = [];
  const read = k => { visited.push(k); return decimalJSON(offer[k]); };
  assert.equal(command(args, read), decimalJSON(await run(offer)));
  assert.equal(visited.at(-1), "recheck");
  assert.throws(() => command(args.slice(0, -1), read));
  assert.throws(() => command([...args, "extra"], read));
  assert.throws(() => command([...args.slice(0, -2), "initial", "8"], read));
  offer.recheck.prepared = false;
  assert.throws(() => command(args, read), /Unconfirmed/);
});
