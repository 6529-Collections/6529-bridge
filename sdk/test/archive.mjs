import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { hexlify } from "ethers/utils";
import { keys, verifyPaths } from "../dist/index.js";

const base = new URL("../../fixtures/r19/state/", import.meta.url);
const bytes = path => hexlify(readFileSync(new URL(path, base)));
const pin = path => JSON.parse(readFileSync(new URL(path, base)));

/** Detached native schema vectors. No native consensus ran for this synthetic block. */
export function detached() {
  const { decision, work, outcome, unitProofs, unitSerials, blockRoot, stateRoot } = pin("records.json");
  const atMs = 1795086400000n;
  const block = {
    blockRoot, stateRoot, network: "0x" + "07".repeat(32), rule: 19,
    height: 123n, slot: 128n, epoch: 16n, nativeTimeMs: atMs + 30000n,
    rosterRoot: "0x" + "00".repeat(32), scheduleRoot: "0x" + "00".repeat(32),
  };
  assert.equal(blockRoot, "0x8dc692f6b7b4d1f1cfa0b05c1d586397a3963d31cdd6f8110f98da9685ae1917");
  assert.equal(stateRoot, "0xed277632bcf1e3d763fc56c839e049d5135932dcd4bde1c91a7e4222b7c57339");
  const proofs = [{ key: keys.outcome(decision, atMs), stateProof: outcome, member: true },
    ...unitProofs.map((stateProof, i) => ({
      key: keys.unit(work, 3, BigInt(unitSerials[i])), stateProof, member: i !== 3,
    }))];
  const claims = verifyPaths(block, proofs);
  const winners = [
    ["0x0bc8f9651a66844dd5bb24b77c2580e521e481478398e802ffcb5665f666924f", 1, 53n],
    ["0x20d6963292d8044fea27cda790f145f8a8657a5bdec23ec110fbb8ec0dcae536", 2, 46n],
    ["0x08d4da2cca2c9591eeeb5dd02f066d3bb3f870805ea8d2b9a5dd50594a47d7f2", 3, 40n],
  ];
  const result = ["0x93d0ad59156b2db1d149fcf7c7cc8104d8def71931ddbe889e9b3381087a5d09", 123n, winners, true];
  const zero = "0x" + "00".repeat(20);
  const units = [[zero, 3, 0, true], ["0x" + "a4".repeat(20), 1, 0, true], [zero, 2, 1, true], [zero, 0, 0, false]];
  return { claims, work, serials: unitSerials.map(BigInt), units, decision, atMs, result };
}

export function earlier() {
  const direct = pin("prior-nic.pin.json");
  const older = pin("prior-older-nic.pin.json");
  assert.equal(direct.finalizedRoot, older.head);
  return [
    { pin: direct, score: 27n, proof: bytes("prior-nic.bin") },
    { pin: older, score: 31n, proof: bytes("prior-older-nic.bin"), via: {
      observer: direct.finalizedRoot, history: bytes("prior-history.bin"), finality: bytes("prior-finality.bin"),
    } },
  ];
}

// Share the synthetic transaction vectors with Forge. No private Validator data is needed.
export function transaction() {
  const path = new URL("../../test/r19/state/NativeTransaction.t.sol", import.meta.url);
  const source = readFileSync(path, "utf8");
  const bytes = name => {
    const body = source.split("function _" + name + "()")[1].split("}")[0];
    return "0x" + [...body.matchAll(/hex"([0-9a-f]+)"/g)].map(m => m[1]).join("");
  };
  return {
    ancestry: bytes("ancestry"), header: bytes("header"), included: bytes("included"), paired: bytes("paired"),
    id: "0xf9ed0225f7fdcc78f988c58ff7cb4e6463c8ee953b61eb22441e9ba886c8059d",
    blockRoot: "0xdb097319ab9a00b21ad5ff3a2a61a9883fb4b3816f558bd016823b93b742eb52",
    signaturesHash: "0xcc0b5653bb9cdb0558b02e135bce76ae4419e36bc8cc5632a76fd8bb7e187898",
  };
}
