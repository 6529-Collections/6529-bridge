// Opt-in private receipts. Event bytes absent from an archive are reconstructed
// from the next public input and checked against the preceding receipt's log hash.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { AbiCoder, Interface } from "ethers/abi";
import { keccak256, sha256 } from "ethers/crypto";
import { concat, dataSlice, encodeRlp, hexlify, toBeHex } from "ethers/utils";
import { FRAME, STATE_FIELDS, ZERO, continuation35, recoveryAbi } from "../dist/index.js";

const [dir, seats, observationFile, observationHash, buildFile] = process.argv.slice(2);
const archives = {
  256: {
    build: ["s35", "74548608dedf9e67942ac8ac0f85861e36d941194150acc8e19fc67924f5be05"],
    suites: {
      race35: "6715e228b07da0a9cc2d3de6ab8d56d3381e53ccfff47e1c30d564ee69a7089a",
      split35: "d30ad7c9010215758b5d6c8fa498ab314428147b50377eb312c226cdf1cd9350",
      four35: "c09c2b4615ca8e88debe2e54c382d383f24ad4a5325727c7df143902d06b4480",
      direct35: "2bafa277e73ed8bcedaab5b2ab032c21cfba688c32b9a01ea65e93ee8f21be12",
    },
  },
  1024: {
    build: ["s35big", "37f2b0b5e0c9191456b85f1932466930af4a781b373f28a87b0fbd88e2a81b25"],
    suites: {
      race35: "7dbba0c75f07a0f3963e67290aac65c82774df76a98b89b8da4200e0e39603f8",
      split35: "08e97d766e18ffdfea2e3315def1bae4b961eab95d1f67693f14cde6ed291418",
      four35: "edca821509a0bba8fc60f90cf9301a03f9b1af1337dbae4193a00bb6caf7820e",
      smallsteps35: "f91da47bbc811ef662b8fb210f735c0885cbfe46823e7b0b0187bf068e3fe24a",
    },
  },
};
const archive = archives[seats];
assert.ok(dir && archive, "Expected a pinned V35 archive and number of seats");
function json(file, hash) {
  const data = readFileSync(file);
  assert.equal(sha256(data), "0x" + hash);
  return JSON.parse(data);
}
const [buildFolder, buildSha] = archive.build;
const build = json(buildFile ?? join(dir, buildFolder, "build.json"), buildSha);
assert.equal(build.seats, Number(seats));
assert.equal(build.version, 35);
const abi = new Interface(["function prepare(bytes)", "function advance(bytes)",
  "function handover(bytes)", "function catchUp(bytes,bytes)",
  "event Prepared(bytes32 indexed scope,uint8 indexed stop,bytes32 indexed tag,bytes state)"]);
const coder = AbiCoder.defaultAbiCoder();
const point = "(bytes32," + STATE_FIELDS + ")";
const linkType = recoveryAbi.getFunction("prepare").inputs[1];
const packetType = [linkType, "bytes", "bytes", "uint8", "uint8"];
const word = n => toBeHex(n, 32);
const hash = (...values) => keccak256(concat(values));

function describe(folder, run, receiptHash) {
  const actors = run.receipts.slice(0, 14);
  const names = actors.map(r => r.action.split(".")[0]);
  assert.equal(names[13], "R20Medium");
  assert.equal(new Set(names).size, 14);
  for (const name of names) assert.equal(run.runtime[name], "0x" + build.sizes[name].runtime);
  const modules = hash(...names.slice(0, 13).map(name => run.runtime[name]));
  assert.equal(modules, "0x" + build.modules);
  const controller = { address: actors[13].contract, runtimeHash: run.runtime.R20Medium };
  const inputs = run.receipts.filter(r => r.accepted && /\.(prepare|advance|catchUp|handover)$/.test(r.action));
  assert.equal(inputs.length, run.frontiers.length * run.stops.length);
  const last = inputs.slice(-run.stops.length);
  function input(row) {
    assert.equal(row.dataFile, row.number + ".bin");
    const data = readFileSync(join(folder, row.dataFile));
    assert.equal(sha256(data), "0x" + row.sha256);
    assert.equal(keccak256(data), row.calldata);
    assert.equal(row.size, data.length);
    assert.equal(row.to, controller.address);
    return hexlify(data);
  }
  function decode(row) {
    const method = row.action.split(".")[1];
    const data = input(row);
    const [packet, path] = abi.decodeFunctionData(method, data);
    const [[link], rows, memo, start, stop] = coder.decode(packetType, packet);
    return { method, data, link, rows, memo, start: Number(start), stop: Number(stop), path, row };
  }
  const previous = run.frontiers.at(-2), selected = run.frontiers.at(-1);
  const prior = decode(inputs.at(-2 * run.stops.length));
  assert.equal(previous.slot, 6024);
  assert.equal(selected.slot, 6064);
  const through = previous.slot + 15 + prior.link[6].length;
  const previousHeight = previous.published;
  const previousRoot = previousHeight ? run.frontiers.find(f => f.slot === previousHeight).root
    : dataSlice(decode(inputs[0]).link[2], 34, 66);
  const calls = last.map(decode);
  const { link, rows } = calls[0];
  assert.equal(calls[0].start, 0);
  const [target, parent, , , , proofs, frames] = link;
  const origin = { chainId: 31337n, verifierVersion: 35, controller, modules, bootstrap: "0x" + build.bootstrap,
    network: target[1][0], frontierRoot: previous.root };
  const pin = { ...origin, seats: build.seats, operator: calls.at(-1).row.sender, previousHeight, previousRoot,
    selectedRoot: selected.root, scheduleRoot: target[1][16], stops: run.stops };
  const source = { fullLink: coder.encode([linkType], [[link]]), rows };
  const authorized = target[1][11], weightsHash = keccak256(rows);
  const scope = hash(word(controller.address), pin.bootstrap, word(35), pin.frontierRoot, word(through),
    word(20767), authorized, weightsHash, keccak256(source.fullLink));
  const preparation = [];
  const tags = new Map([[0, ZERO]]);
  for (let i = 0; i < calls.length - 1; i++) {
    const { row, data, stop, method } = calls[i];
    assert.equal(method, "prepare");
    const work = calls[i + 1].memo;
    const digests = frames.slice(stop).map(f => keccak256(coder.encode([FRAME], [f])));
    const tail = keccak256(coder.encode([point, point, "bytes", "bytes32[]"], [target, parent, proofs[8], digests]));
    const tag = hash(scope, word(stop), keccak256(work), tail);
    const log = abi.encodeEventLog("Prepared", [scope, stop, tag, work]);
    assert.equal(keccak256(encodeRlp([[controller.address, log.topics, log.data]])), row.logsHash);
    tags.set(stop, tag);
    preparation.push({ to: controller.address, value: 0n, data, event: { address: controller.address, ...log } });
  }
  // Archive comparison only. These projected reads do not authenticate Ethereum state.
  const snapshot = (call, row, publishedRoot = previousRoot) => ({ ...origin, supportedSlot: through,
    publishedRoot, authorized, weightsHash, ethereumBlock: row.block, blockNumber: row.number,
    scope, stop: call.start, progress: tags.get(call.start), ...(call.method === "prepare" ? { nextProgress: ZERO } : {}) });
  const fix = run.receipts.find(r => r.action === "R20Medium.publishFix" && r.accepted
    && r.number > calls[0].row.number);
  return { run, receiptHash, input, pin, source, preparation, tags, snapshot, fix, calls, end: frames.length,
    prior: inputs.at(-run.stops.length - 1) };
}


// For the race, use actual independent reads when supplied. Reconstruct without
// reading any candidate or continuation bytes from the race or the other runs.
function checkObservation() {
  assert.equal(Boolean(observationFile), Boolean(observationHash));
  if (!observationFile) return undefined;
  const capture = json(observationFile, observationHash);
  const race = json(join(dir, "race35", "summary.json"), archive.suites.race35);
  assert.equal(capture.run, race.cases.race.receipts);
  const run = json(join(dir, "race35", "race", "run.json"), capture.run);
  const { preparation, before, afterFix, afterAdvance } = capture;
  const { address, topics, data } = preparation.event;
  const receipt = number => run.receipts.find(r => r.number === number);
  const prep = receipt(before.blockNumber);
  assert.equal(prep.accepted, true);
  assert.equal(prep.action, "R20Medium.prepare");
  assert.equal(prep.calldata, keccak256(preparation.data));
  assert.equal(prep.logsHash, keccak256(encodeRlp([[address, topics, data]])));
  assert.equal(receipt(afterFix.blockNumber).action, "R20Medium.publishFix");
  assert.ok(receipt(afterFix.blockNumber).accepted);
  const pin = {
    chainId: 31337n, verifierVersion: 35, seats: build.seats, stops: run.stops,
    controller: { address: run.receipts[13].contract, runtimeHash: "0x" + build.sizes.R20Medium.runtime },
    network: "0x363532392d6272696467652d6f7574626f756e642d6c61622d303032342d3031",
    scheduleRoot: "0x9460088f1cf365effafe7a4495ebdef78ff7b521e8b2590743561bc256595b9d",
    bootstrap: "0x" + build.bootstrap, modules: "0x" + build.modules, previousHeight: 264,
    operator: "0x3c44cdddb6a900fa2b585dd299e03d12fa4293bc", previousRoot: run.publications[0].root,
    frontierRoot: run.publications[1].root, selectedRoot: run.publications[2].root,
  };
  return { job: continuation35(pin, preparation), before, afterFix, afterAdvance, last: receipt(afterAdvance.blockNumber) };
}
const live = checkObservation();
if (live) {
  const { job, before, afterFix, afterAdvance, last } = live;
  assert.equal((await job.plan(before, () => before)).status, "need-ancestry");
  const result = await job.plan(before, () => afterFix);
  assert.equal(result.status, "candidate");
  assert.equal(result.method, "advance");
  assert.equal(result.from, last.sender);
  assert.equal(last.accepted, true);
  assert.equal(last.seat, 2);
  assert.equal(result.digest, last.calldata);
  assert.equal(result.data, hexlify(readFileSync(join(dir, "race35", "race", last.number + ".bin"))));
  assert.equal((await job.plan(afterFix, () => afterAdvance)).reason, "already-published");
  assert.equal((await job.plan(afterAdvance, () => afterAdvance)).reason, "already-published");
  assert.equal(before.progress, afterAdvance.progress);
  console.log(seats, "observed handoff", last.number, last.size, result.digest);
}

const cases = [];
for (const [suite, digest] of Object.entries(archive.suites)) {
  const summary = json(join(dir, suite, "summary.json"), digest);
  assert.deepEqual(summary.build, build);
  for (const [mode, ref] of Object.entries(summary.cases)) {
    const folder = join(dir, suite, mode);
    const run = json(join(folder, "run.json"), ref.receipts);
    assert.equal(run.version, 35);
    assert.deepEqual(summary.stops, run.stops);
    assert.deepEqual(ref.publications, run.publications);
    cases.push({ name: suite + "/" + mode, ...describe(folder, run, ref.receipts) });
  }
}
const source = cases[0].source;
let callsChecked = 0, events = 0;
for (const scenario of cases) {
  const { name, run, pin, preparation, tags, calls, snapshot, fix, end, input } = scenario;
  // The same original link and weights must work across all schedules.
  assert.deepEqual(scenario.source, source);
  const last = calls.at(-1);
  const expected = calls.map(c => c.row.size);
  for (let i = 0; i < calls.length; i++) {
    const call = calls[i];
    const operator = call.row.sender;
    const job = continuation35({ ...pin, operator }, i ? preparation.slice(0, i) : source);
    const from = i === 0 ? scenario.prior : calls[i - 1].row;
    const first = snapshot(call, from);
    const published = call.method === "advance" ? pin.frontierRoot : pin.previousRoot;
    const initial = snapshot(call, from, published);
    const recheck = fix && call.method === "advance" ? snapshot(call, fix, pin.frontierRoot) : initial;
    const path = call.path;
    assert.equal(job.tag, tags.get(call.start));
    assert.equal(job.query.scope, first.scope);
    assert.equal(job.query.stop, call.start);
    assert.equal(job.query.nextStop, call.stop);
    if (call.method === "catchUp") {
      assert.equal((await job.plan(initial, () => recheck)).status, "need-ancestry");
      await assert.rejects(job.plan(initial, () => recheck, path.slice(0, -2)));
    }
    const result = await job.plan(first, () => recheck, path);
    assert.equal(result.status, "candidate");
    assert.equal(result.method, call.method);
    assert.equal(result.start, call.start);
    assert.equal(result.stop, call.stop);
    assert.equal(result.digest, call.row.calldata);
    assert.equal(result.data, call.data);
    assert.equal(result.from, operator);
    assert.equal(result.to, call.row.to);
    assert.equal(result.value, 0n);
    callsChecked++;
    if (call.method === "prepare") {
      const installed = { ...snapshot(call, call.row), nextProgress: tags.get(call.stop) };
      assert.equal((await job.plan(first, () => installed)).reason, "already-prepared");
      events++;
    } else {
      assert.equal(call.stop, end);
      const completed = { ...snapshot(call, call.row, pin.selectedRoot),
        supportedSlot: 6079 + end, frontierRoot: pin.selectedRoot };
      assert.equal((await job.plan(first, () => completed)).reason, "already-published");
      if (fix) {
        const obsolete = run.receipts.find(r => r.number > fix.number && r.action === "R20Medium.catchUp");
        assert.equal(obsolete.refused, "BadSequence()");
        const old = input(obsolete);
        const oldPath = abi.decodeFunctionData("catchUp", old)[1];
        assert.equal((await job.plan(first, () => first, oldPath)).data, old);
        assert.equal((await job.plan(first, () => recheck, oldPath)).data, call.data);
      }
    }
  }
  const replay = run.receipts.find(r => r.number === last.row.number + 1);
  assert.equal(replay.refused, "BadSequence()");
  assert.equal(input(replay), last.data);
  console.log(seats, name, expected.join("/"), last.method, last.row.gas);
}
console.log("V35 recorded byte comparisons passed", cases.length, "routes", callsChecked, "calls", events, "logs");
