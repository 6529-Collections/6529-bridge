// Optional offline test driven only by set_record_v27.py. The host verified
// the paths before sending request/value pairs over this private pipe.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdtempSync, readFileSync, rmdirSync, unlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { AbiCoder } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { id } from "ethers/hash";
import { concat, dataLength, toBeHex } from "ethers/utils";
import {
  SET_RECORD_OBSERVATION, STATE_FIELDS, decimalJSON, encodeCheckedPairRecordV27, encodePairRecordPublication,
  inspectSetRecordV27, readSetRecordSnapshotV27, setRecordKey, verifySetRecordV27,
} from "../dist/index.js";

const [directory, wire] = process.argv.slice(2);
const seal = "5d3e94063efebc8ce4f423a0bbf461973698d446a97e6efb7976a5b1d7160ec0";
const sha = raw => createHash("sha256").update(raw).digest("hex");
function read(file, digest) {
  const raw = readFileSync(file);
  assert.equal(sha(raw), digest);
  return JSON.parse(raw.toString("utf8"));
}
const files = read(resolve(directory, "CLOSED.json"), seal).sha256;
const load = name => read(resolve(directory, name), files[name]);
const links = read(wire, "85a72b9b61b9cbfdb1d2eb53ec2e4d5a1c99db64e98fb9bd30a22c0bf7eb3fa5");
assert.equal(links.seal, seal);
const profile = load("profile.json");
const { network, scheduleRoot, actionPlan, activationMs } = profile;
const states = load("history/states.json"), rosters = load("history/rosters.json");
const { proposalId, eventId } = load("history/transactions.json")[0];
const { payload } = actionPlan, key = setRecordKey(network, proposalId);
assert.equal(key, "0x1608" + eventId.slice(2));
const coder = AbiCoder.defaultAbiCoder();
const [tag, genesis] = coder.decode(["bytes32", STATE_FIELDS], profile.anchorState);
assert.equal(tag, id("6529.State.v2"));
const start = [profile.genesisFilesRoot, profile.activationId, profile.anchorRoot, "0x" + profile.releaseSha256,
  profile.schedule.map(s => s.activatedRoot), profile.anchorHeader, genesis];
const bootstrap = keccak256(coder.encode(["(bytes32,bytes32,bytes32,bytes32,bytes32[20],bytes," + STATE_FIELDS + ")"],
  [start]));
assert.equal(bootstrap, "0x425fef9821de7683c09be22acdb0483f43a83a29eeb16c3ddf32984aa45dd90a");
assert.equal(profile.schedule.at(-1).activatedRoot, scheduleRoot);
const day = 20766, previous = states[5736].root;
const roster = d => rosters.find(row => row.day === d);
const weights = d => concat(roster(d).entries.map(({ weight, first, active }) =>
  concat([toBeHex(weight, 8), toBeHex(Number(first) + 2 * Number(active), 1)])));
const proof = (slot, k) => load("history/open-" + slot + ".json")[k];
const endpoints = [5776, 5800].map(slot => {
  const state = states[slot], { proof: stateProof, value } = proof(slot, key);
  const selected = {
    network, blockRoot: state.root, stateRoot: state.stateRoot, epoch: state.epoch, slot,
    height: state.height, nativeTimeMs: activationMs + slot * 300000, rule: state.ruleVersion, scheduleRoot,
    rosterRoot: roster(day).root, continuation: states[slot + 16].root, verifierVersion: 27,
  };
  const observation = coder.encode([SET_RECORD_OBSERVATION], [{
    selected, realizedAt: slot + 16, supportedThrough: slot + 23, votingRoster: roster(day).root,
  }]);
  return { slot, value, root: state.root, evidence: { stateProof, observation } };
});
const roots = endpoints.map(o => o.root);
const candidate = {
  ...endpoints[0].evidence, plan: proof(5736, "0x0c29" + toBeHex(day, 4).slice(2)).proof,
  roster: proof(5736, "0x0c17" + toBeHex(day, 4).slice(2)).proof, weights: weights(day), link: links.bundle,
};

function cli(context, snapshot, root, evidence, expected) {
  const folder = mkdtempSync(join(tmpdir(), "sdk-v27-"));
  const written = [];
  function save(name, data) {
    const path = join(folder, name);
    writeFileSync(path, decimalJSON(data), { flag: "wx" });
    written.push(path);
    return path;
  }
  try {
    const script = fileURLToPath(new URL("../dist/cli.js", import.meta.url));
    const args = [script, "set-record-v27", save("proof", evidence), save("context", context),
      save("snapshot", snapshot), "0x" + sha(decimalJSON(snapshot)), root];
    const output = execFileSync(process.execPath, args, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
    assert.equal(output, decimalJSON(expected) + "\n");
  } finally {
    for (const file of written) unlinkSync(file);
    rmdirSync(folder);
  }
}

function publish(context, snapshot, run, expected) {
  const helper = name => ({ address: run.destination.addresses[name], runtimeHash: run.runtime[name] });
  const request = { previous, selected: roots[0], publisher: helper("CheckedPairRecord"),
    delivery: helper("PairDelivery"), linkHash: keccak256(links.bundle) };
  const encode = (c = context, s = snapshot, r = request, e = candidate) => encodeCheckedPairRecordV27(c, s, r, e);
  const publication = encode();
  assert.equal(publication.value, 0n);
  assert.equal(publication.status, "Candidate only");
  assert.equal(publication.data, expected);
  assert.equal(publication.to, run.destination.addresses.CheckedPairRecord);
  assert.equal(dataLength(publication.data), 37092);
  assert.equal(keccak256(publication.data), run.receipts.find(r => r.tx === run.delivered).calldata);
  assert.throws(() => encode({ ...context, verifierVersion: 24 }));
  assert.throws(() => encode(context, { ...snapshot, latest: roots[0] }), /Stale/);
  assert.throws(() => encode(context, { ...snapshot, stored: payload }), /already recorded/);
  assert.throws(() => encode(context, snapshot, { ...request, delivery: request.publisher }));
  assert.throws(() => encode(context, snapshot, { ...request, previous: roots[1] }));
  assert.throws(() => encode(context, snapshot, { ...request, selected: roots[1] }));
  for (const patch of [{ weights: weights(day - 1) }, { link: links.bundle + "00" }, { roster: candidate.plan },
    { observation: endpoints[1].evidence.observation }, { stateProof: endpoints[1].evidence.stateProof }]) {
    assert.throws(() => encode(context, snapshot, request, { ...candidate, ...patch }));
  }
  assert.throws(() => encodePairRecordPublication({ network, scheduleRoot, previous, selected: roots[0],
    verifierVersion: 27, chainId: 31337n }, candidate, proposalId, payload, BigInt(context.header.timestamp)));
  return request;
}

const sessions = JSON.parse(readFileSync(0, "utf8"));
assert.deepEqual(sessions.map(s => s.pin.mode), ["checked", "direct"]);
const contract = c => ({ address: c.address, runtimeHash: c.codeHash });
let verified = 0;
for (const { pin, run, points, call } of sessions) {
  const direct = pin.mode === "direct";
  assert.equal(run.seal, seal);
  assert.equal(run.profile, files["profile.json"]);
  assert.equal(run.version, 27);
  assert.equal(run.pin, bootstrap);
  assert.equal(pin.event, eventId);
  assert.equal(pin.payload, payload);
  assert.equal(pin.receiver.address, actionPlan.receiver);
  for (const [role, name] of [["archive", "R20Medium"], ["receiver", "RecordReceiver"]]) {
    assert.deepEqual(contract(pin[role]), { address: run.destination.addresses[name], runtimeHash: run.runtime[name] });
  }
  let before, request;
  const counts = [];
  for (const stage of ["before", "after", "header", "expired"]) {
    const { proof, replies } = points[stage];
    const context = {
      network, scheduleRoot, bootstrap, chainId: 31337n, verifierVersion: 27, header: pin[stage],
      archive: contract(pin.archive), receiver: contract(pin.receiver), blockRoots: roots, proposalId, payload,
    };
    let seen = 0;
    const verify = req => {
      const reply = replies[seen++];
      assert.deepEqual(req, reply.request);
      return reply.value;
    };
    const snapshot = await readSetRecordSnapshotV27(context, proof, verify);
    assert.equal(seen, 9);
    verified += seen;
    const count = direct || stage === "header" || stage === "expired" ? 2 : Number(stage === "after");
    counts.push(count);
    assert.equal(snapshot.latest, [previous, ...roots][count]);
    assert.equal(snapshot.key, key);
    assert.equal(snapshot.stored, stage === "before" ? null : payload);
    if (stage === "before") {
      before = snapshot;
      if (!direct) request = publish(context, snapshot, run, call);
      // Changing the source network also changes the receiver's event locator.
      await assert.rejects(readSetRecordSnapshotV27({ ...context, network: roots[0] }, proof, verify), /storage key/);
      for (const patch of [{ bootstrap: roots[0] }, { scheduleRoot: roots[0] }]) {
        seen = 0;
        await assert.rejects(readSetRecordSnapshotV27({ ...context, ...patch }, proof, verify), /configuration/);
      }
    } else {
      assert.throws(() => verifySetRecordV27(context, before, roots[0], endpoints[0].evidence), /header/);
      if (!direct) assert.throws(() => encodeCheckedPairRecordV27(context, snapshot, request, candidate), /Stale/);
    }
    for (const [i, { root, value, evidence }] of endpoints.entries()) {
      const row = run.observations[i];
      assert.equal(row.abi, evidence.observation);
      assert.equal(snapshot.observations[i].commitment, i < count ? keccak256(evidence.observation) : null);
      const read = () => inspectSetRecordV27(context, snapshot, root, evidence);
      const prepare = () => verifySetRecordV27(context, snapshot, root, evidence);
      if (i >= count || stage === "expired") {
        const why = i >= count ? /unavailable/ : /window/;
        assert.throws(read, why);
        assert.throws(prepare, why);
        continue;
      }
      const inspection = read();
      assert.equal(inspection.record, value);
      assert.equal(inspection.eventId, eventId);
      assert.equal(keccak256(inspection.inspectData), row.inspect.keccak);
      assert.equal(inspection.used, stage !== "before");
      if (inspection.used) {
        assert.throws(prepare, /already recorded/);
      } else {
        const action = prepare();
        assert.equal(action.usage, "unused-at-host-block");
        assert.equal(action.value, 0n);
        assert.equal(keccak256(action.consumeData), row.consume.keccak);
        if (i === 1) assert.equal(action.consumeData, call);
        cli(context, snapshot, root, evidence, action);
      }
    }
  }
  console.log(pin.mode, "observations", counts.join("/"), "bytes", dataLength(call), "calldata", keccak256(call));
}
assert.equal(verified, 72);
console.log("8 pinned snapshots, 16 account and 56 storage paths, 2 CLI calls");
