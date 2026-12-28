// One closed synthetic 30-second replay. All pins below are independent
// local test inputs. They are never received in a relay quote.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { AbiCoder } from "ethers/abi";
import { keccak256, sha256 } from "ethers/crypto";
import { dataLength, hexlify, toUtf8Bytes } from "ethers/utils";
import { decimalJSON, delivery, stateFields, STATE_FIELDS, verifyClockPair, ZERO } from "../dist/index.js";
import { checkpoint } from "./compact.mjs";
import { observations } from "./observations.mjs";
import { recoveryClock } from "./recovery.mjs";

const abi = AbiCoder.defaultAbiCoder();
const startType = "(bytes32,bytes32,bytes32,bytes32,bytes32[18],bytes," + STATE_FIELDS + ")";
const pointType = "(bytes32," + STATE_FIELDS + ")";
const layout = [startType, pointType, "bytes", "bytes", "bytes", "bytes"];
const hash = (types, values) => keccak256(abi.encode(types, values));
const helper = "0x91629e5c966cd64f0108628acf22e0464d9eb5172798bb9fdb36bf563601ea4e";

export function stockPair() {
  const { from, bootstrap } = recoveryClock();
  const file = readFileSync(new URL("../../fixtures/r19/compact/operator.abi", import.meta.url));
  assert.equal(sha256(file), "0x5103d2474d8a07cc3099037fa68cbd29172f3da6cbd2ffc0963a96966ccbb61e");
  const fields = abi.decode(layout, file);
  assert.ok(abi.encode(layout, fields) === hexlify(file));
  const [start, first, evidence, earlier, current, path] = fields;
  const genesisPin = hash([startType], [start]);
  assert.equal(genesisPin, "0xccc208e178bd1c06a1a02bdfb42ec7fe6aacaf58d0f0e2851b67b8f9e6edb427");
  assert.equal(hash(["bytes32", "bytes32", "bytes32", "bytes32"], [
    keccak256(toUtf8Bytes("6529.RealizedLink.v1")), genesisPin, hash([pointType], [first]), helper,
  ]), bootstrap);
  assert.equal(first[0], ZERO);
  assert.deepEqual(checkpoint(first[1], start[2], bootstrap), from);
  const pin = {
    network: from.network, epoch: 7n, slotMs: 30000,
    blockRoot: "0x0fdf65d58f08509a2611c674a4269853843928a14b79a75bfd940f5c387d9b09",
    recordSha256: {
      earlier: "0x5037cb91ee775a69d6e41cb7fba29df13fe93ea0694bbe953e34f562c7c8098d",
      current: "0xb64960f0ddb437dfd372551d229acfdab6d3ac498eb9f76e10b621d5a5b0610c",
    },
  };
  const pair = { earlier, current, path };
  // The replay ends at slot 72. Evaluate the same +60 s instant as the
  // local operator example. The limits are illustrative host policy.
  const window = { nativeMs: from.nativeTimeMs + 72n * 30000n + 60000n, tipSlot: 72n,
    maxLagMs: 240000n, maxSupportAgeMs: 90000n, maxAgeMs: 840000n };
  const result = verifyClockPair(pin, pair, window);
  assert.equal(result.earlier.blockRoot, "0x35bf1a04a6cb595de9f53f4cf2217d5226fc7b1fe89edaf87b07673480016055");
  assert.equal(result.current.slot, 56n);
  assert.equal(result.lagMs, 240000n);
  const target = checkpoint(stateFields({ record: earlier }), result.earlier.blockRoot, bootstrap);
  const { t, h } = observations(evidence, result.earlier, pin.slotMs);
  assert.equal(t.block.slot, result.targetSlot);
  assert.equal(h.block.nativeTimeMs, result.supportMs);
  assert.deepEqual(h.finalized, { epoch: pin.epoch, root: pin.blockRoot });
  return { pin, pair, window, result, t, h, from, target, bootstrap, evidence };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { pair, window, result, t, h, evidence } = stockPair();
  const [mode] = process.argv.slice(2);
  const outputs = { pair, window, direct: { evidence } };
  if (mode) {
    assert.ok(Object.hasOwn(outputs, mode), "Expected pair, window, or direct");
    console.log(decimalJSON(outputs[mode]));
  } else {
    const call = () => {
      const { data, digest, value } = delivery(evidence);
      return { bytes: dataLength(data), digest, value };
    };
    const point = ({ height, slot, epoch, blockRoot }) => ({ height, slot, epoch, blockRoot });
    console.log(decimalJSON({
      description: "Local replay. Only the earlier record is the proposed destination.",
      earlier: point(result.earlier), current: point(result.current),
      observedAt: point(t.block), supportedThrough: point(h.block),
      lagMs: result.lagMs, ageMs: window.nativeMs - result.earlier.nativeTimeMs,
      supportAgeMs: window.nativeMs - result.supportMs, direct: call(),
    }));
  }
}
