// Open the two native Finality records in one compact link. This checks the
// data selected by the sender. ClockLink must separately verify the votes.
import assert from "node:assert/strict";
import { AbiCoder } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { concat, dataLength, dataSlice, toBeHex, toUtf8Bytes } from "ethers/utils";
import { inspectRecord, recoveryAbi, STATE_FIELDS, verifyValue } from "../dist/index.js";

const abi = AbiCoder.defaultAbiCoder();
const tag = name => keccak256(toUtf8Bytes("6529." + name));
const root = (hash, fields) => keccak256(abi.encode(["bytes32", "uint16", "bytes32", "bytes32"],
  [tag("BlockRoot.v1"), 1, hash, fields]));
const words = state => abi.encode(["bytes32", STATE_FIELDS], [tag("State.v2"), state]);

export function observation([raw, state], path) {
  const encoded = words(state);
  const blockRoot = root(keccak256(encoded), dataSlice(path, 6, 38));
  const resources = Number(dataSlice(raw, 322, 326));
  assert.ok(resources <= 8);
  const header = dataSlice(raw, 4, 422 + 25 * resources);
  const record = concat([toBeHex(state[4], 8), toBeHex(state[3], 8), blockRoot, header, encoded]);
  const block = inspectRecord(record);
  const value = verifyValue(block, "0x0c1a", path);
  assert.equal(dataLength(value), 149);
  assert.equal(dataSlice(value, 0, 4), "0x0c1a0001");
  const point = at => ({ epoch: BigInt(dataSlice(value, at, at + 8)), root: dataSlice(value, at + 8, at + 40) });
  return { block, justified: point(45), finalized: point(85) };
}

export function observations(evidence, earlier, slotMs) {
  const links = recoveryAbi.getFunction("prepare").inputs[1];
  const [decoded] = abi.decode([links], evidence);
  assert.equal(decoded.length, 1);
  assert.equal(abi.encode([links], [decoded]), evidence);
  const [[fieldsHash, state], , , , , paths, suffix] = decoded[0];
  const stateRoot = keccak256(words(state));
  assert.equal(stateRoot, earlier.stateRoot);
  assert.equal(root(stateRoot, fieldsHash), earlier.blockRoot);
  assert.ok(suffix.length >= 2 && suffix.length <= 9);
  const t = observation(suffix[0], paths[7]);
  const h = observation(suffix[suffix.length - 1], paths[8]);
  for (const [point, lag] of [[t, 2n], [h, 3n]]) {
    assert.equal(point.block.network, earlier.network);
    assert.equal(point.block.epoch, earlier.epoch + lag);
    assert.equal(point.block.slot, earlier.slot + lag * 8n);
    assert.equal(point.block.nativeTimeMs, earlier.nativeTimeMs + lag * 8n * BigInt(slotMs));
  }
  assert.deepEqual(t.finalized, { epoch: earlier.epoch, root: earlier.blockRoot });
  assert.equal(t.justified.epoch, earlier.epoch + 1n);
  assert.deepEqual(h.finalized, t.justified);
  assert.deepEqual(h.justified, { epoch: t.block.epoch, root: t.block.blockRoot });
  return { t, h };
}
