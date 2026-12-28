// Optional integration driven by set_record_snapshots.py. Only its in-memory,
// independently verified replies are used. Never use a proof supplier's answers.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { keccak256 } from "ethers/crypto";
import { readSetRecordSnapshot, setRecordKey } from "../dist/index.js";

const seal = "5d3e94063efebc8ce4f423a0bbf461973698d446a97e6efb7976a5b1d7160ec0";
const bootstrap = "0x425fef9821de7683c09be22acdb0483f43a83a29eeb16c3ddf32984aa45dd90a";
const proposalId = "0xfc25ce2bd821c5998b47bffe8edf5d5d69666a1d8a01c3570514db20fb817a5f";
function read(name, expected) {
  const bytes = readFileSync(resolve(process.argv[2], name));
  assert.equal(createHash("sha256").update(bytes).digest("hex"), expected);
  return JSON.parse(bytes.toString("utf8"));
}
const pins = read("CLOSED.json", seal).sha256;
const load = name => read(name, pins[name]);
const { network, scheduleRoot, actionPlan } = load("profile.json");
const states = load("history/states.json");
const key = setRecordKey(network, proposalId);
const endpoints = [5776, 5800].map(slot => ({
  slot, root: states[slot].root, ...load("history/open-" + slot + ".json")[key],
}));
const sessions = JSON.parse(readFileSync(0, "utf8"));
assert.deepEqual(sessions.map(s => s.pin.mode), ["direct", "bundle", "single", "ready", "published", "full"]);
const contract = c => ({ address: c.address, runtimeHash: c.codeHash });
const milestones = ["before", "after", "header", "expired"];
const lastSecond = (BigInt(actionPlan.validUntilMs) - 1n) / 1000n;
let requests = 0;

for (const { pin, points, observations } of sessions) {
  const full = pin.mode === "full";
  const expected = full ? [2, 2, 2, 2] : [["direct", "published"].includes(pin.mode) ? 1 : 0, 1, 2, 2];
  assert.equal(pin.payload, actionPlan.payload);
  assert.equal(pin.event, "0x" + key.slice(6));
  assert.equal(observations.length, 2);
  const counts = [];
  for (const [index, stage] of milestones.entries()) {
    const { proof, replies } = points[stage];
    const context = {
      network, bootstrap, scheduleRoot, proposalId, payload: pin.payload, blockRoots: endpoints.map(o => o.root),
      chainId: BigInt(pin.chainId), verifierVersion: full ? 20 : 24, header: pin[stage],
      archive: contract(pin.archive), receiver: contract(pin.receiver),
    };
    let seen = 0;
    const snapshot = await readSetRecordSnapshot(context, proof, request => {
      const { request: expectedRequest, value } = replies[seen++];
      assert.deepEqual(request, expectedRequest);
      return value;
    });
    assert.equal(seen, 5);
    requests += seen;
    assert.equal(snapshot.block.hash, pin[stage].hash);
    assert.equal(snapshot.eventId, pin.event);
    assert.equal(snapshot.stored, stage === "before" ? null : pin.payload);
    assert.equal(snapshot.used, stage !== "before");
    if (stage === "header") assert.equal(snapshot.block.timestamp, lastSecond);
    if (stage === "expired") assert.equal(snapshot.block.timestamp, lastSecond + 1n);
    counts.push(snapshot.observations.filter(o => o.commitment !== null).length);
    for (const [i, { root, proof: stateProof, value }] of endpoints.entries()) {
      const row = observations[i];
      assert.equal(root, row.source);
      const available = i < expected[index];
      assert.equal(snapshot.observations[i].commitment, available ? keccak256(row.abi) : null);
      const readAtRoot = () => snapshot.authorize(root, { observation: row.abi, stateProof });
      if (!available) assert.throws(readAtRoot, /unavailable/);
      else if (stage === "expired") assert.throws(readAtRoot, /window/);
      else {
        const a = readAtRoot();
        assert.equal(a.eventId, snapshot.eventId);
        assert.equal(a.record, value);
        assert.equal(keccak256(a.inspectData), row.inspect.keccak);
        assert.equal(keccak256(a.consumeData), row.consume.keccak);
      }
    }
  }
  assert.deepEqual(counts, expected);
  console.log(pin.mode, "available observations", counts.join("/"), "record absent then persistent");
}
assert.equal(requests, 120);
console.log("24 local snapshots, 48 accounts and 72 storage paths checked");
