// Checked synthetic SHS trial 02. Only the local verifier authenticates the transition.
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { keccak256 } from "ethers/crypto";
import { concat, dataLength, dataSlice, hexlify, toBeHex } from "ethers/utils";
import { bridgeAbi, decimalJSON, delivery, verifyPaths, verifyValue } from "../dist/index.js";
import { coder, digest, fixture, frame, link, prior, project, readNic, start, tag } from "./shs.mjs";

const read = (name, expected) => fixture("02", name, expected);
const checkpoint = (value, root) => project(value, root, 3);

// Check the public fixture's old-state openings using the same reader as the target.
// Only the Forge verifier replays the native prefix and authenticates the new duty keys.
function registration(previous, from, target) {
  const prefix = read("prefix", "3ef527996ad968260c5d7a7aae64af41a3ac191fe6f1e00a8b7808e49ffdb91d");
  const [initial] = coder.decode([start], prefix);
  const anchor = digest([start], [initial]);
  assert.equal(anchor, "0x1328754154a63c427ca7858ac5c655fb7a367c5fc7b835c0822b205aa3cb2e9c");
  const proof = read("registration", "69c66634d5c4773440390d0354ec28291ff414e0010b9c31d4dff289269be9da");
  const handover = read("handover", "42fe1ee939200fe039e09a808228eb1c1b014ea0998c9af74b62bcb8b5c69c9f");
  const [next, finality] = coder.decode(["bytes", "bytes"], handover);
  const day = toBeHex(20747, 4);
  const rows = [hexlify(proof), next].map((stateProof, i) => ({
    key: concat([i === 0 ? "0x0c28" : "0x0c17", day]), stateProof, member: true,
  }));
  const claims = verifyPaths(from, rows);
  const record = claims.get(rows[0].key).value;
  const roster = claims.get(rows[1].key).value;
  assert.equal(dataLength(record), 152);
  assert.equal(dataSlice(record, 0, 4), "0x0c280001");
  assert.equal(dataSlice(record, 36, 68), target.rosterRoot);
  assert.equal(dataSlice(roster, 4, 36), target.rosterRoot);
  assert.equal(dataSlice(record, 132), concat([toBeHex(6, 4), toBeHex(288, 8), toBeHex(352, 8)]));
  const observed = checkpoint(previous[2], "0xc020800249594ff89981c16e6d99c3ea347acf3420000a78d030aa03356b5a89");
  const realized = verifyValue(observed, "0x0c1a", finality);
  assert.equal(dataSlice(realized, 85, 125), concat([toBeHex(from.epoch, 8), from.blockRoot]));

  const head = checkpoint(previous[3], "0x33f63820141d0da556b2e48a998e04753891f7349d562844e3ca3c71588c1a1c");
  const config = dataSlice(record, 4, 36);
  const plan = digest(["bytes32", "bytes32", "bytes32"], [tag("RegisteredShsWindow.v1"), anchor, config]);
  const manifest = digest(["bytes32", "bytes32", "bytes32", "bytes32", "bytes32", "uint16"],
    [tag("TrialManifest.v1"), config, dataSlice(record, 68, 100), dataSlice(record, 100, 132), head.blockRoot, 1]);
  const bootstrap = digest(["bytes32", "bytes32", "bytes32"], [tag("ShsLink.v1"), plan, manifest]);
  return { bootstrap, registration: claims, observedAt: observed.height };
}

export function registered() {
  const cases = read("links", "0978c9d2631d01d9b6c37cff341f33af59b82d08bba7ad8eb4941c579b0647bd");
  const suffix = read("suffix", "c0579ca504900bbf84c3f9c76c0e182c05aab1aa279e53b55101db731d2bcf8d");
  const [starts, ends, evidenceRows] = coder.decode(["uint64[]", "uint64[]", "bytes[]"], cases);
  assert.equal(evidenceRows.length, 4);
  assert.deepEqual([starts[1], ends[1]], [264n, 37n]);
  const evidence = evidenceRows[1];
  const [[selected]] = coder.decode([link], evidence);
  const [previous, , , stateProof] = coder.decode([prior + "[4]", "bytes32[]", frame + "[]", "bytes"], suffix);
  const from = checkpoint(previous[0], "0x655e27ed2fd4c153c699db0d2d9c859a2e1d9ebdb006557b6d13fd61e40507b7");
  const target = checkpoint(selected, "0x5500d12879b176d6fe06feb36d5c25b1f8e93f43cda078db56d9692dd3578a0d");
  assert.deepEqual([from.height, target.height, target.rule], [264n, 296n, 2]);
  assert.equal(target.network, from.network);
  assert.equal(target.stateRoot, "0xda5889896c91a68e67c20ef901ed6ad16884738c9d52b75815439f43ed455a59");

  const setup = registration(previous, from, target);
  return { from, target, ...setup, evidence, ...readNic(target, stateProof) };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { from, target, bootstrap, observedAt, evidence, row, nic, value, query } = registered();
  const call = delivery(evidence);
  const mode = process.argv[2];
  if (mode === "latest") console.log(bridgeAbi.encodeFunctionResult("latest", [target]));
  else if (mode === "proof") console.log(decimalJSON(row));
  else if (mode === "update") console.log(decimalJSON({ evidence }));
  else {
    assert.equal(mode, undefined, "Expected latest, proof or update");
    console.log(decimalJSON({
      scope: "Synthetic local trial 02. Finality requires the native verifier.",
      bootstrap, from, registrationFinalityObservedAt: observedAt, target, key: row.key, value, nic,
      advance: { bytes: dataLength(call.data), digest: call.digest },
      read: { bytes: dataLength(query.data), digest: keccak256(query.data) },
    }));
  }
}
