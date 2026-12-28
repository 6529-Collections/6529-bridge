// The signed V20 archive records realization and support at the same slot.
// Pin its two commitments independently of the supplied observations and proofs.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { verifySetRecord } from "../dist/index.js";

const rows = JSON.parse(readFileSync(0, "utf8"));
const proposal = "0xfc25ce2bd821c5998b47bffe8edf5d5d69666a1d8a01c3570514db20fb817a5f";
const payload = "0x" + "01".repeat(32);
const pins = [
  [5792n, "0x51d97ac3d3d2a28a966b4925c9c0d9f5a01ee5579c70ad5f185d80778265b17a",
    "0x63011b2db35f77327ab0a21d81bf690802614a5d4ccc7cbc6f5e93305e33c12b"],
  [5816n, "0xd1a1ed60af2339bb8eae902ebd8f08abded0d8703b8b37acdabc45a2adadce31",
    "0xd9a91843c551368b1633301d774de0cbcac9925833c5b0baa2d4b1faff2731dd"],
];
assert.equal(rows.length, pins.length);
const records = pins.map(([through, blockRoot, commitment], i) => {
  const pin = {
    network: "0x363532392d6272696467652d6f7574626f756e642d6c61622d303032342d3031",
    scheduleRoot: "0x9460088f1cf365effafe7a4495ebdef78ff7b521e8b2590743561bc256595b9d",
    verifierVersion: 20, blockRoot, commitment,
  };
  const ready = 20746n * 86400n + through * 300n;
  const deliver = delay => verifySetRecord(pin, rows[i], proposal, payload, ready + delay);
  const record = deliver(0n);
  const expiry = (record.validUntilMs + 999n) / 1000n;
  assert.equal(deliver(300n).record, record.record);
  assert.equal(deliver(expiry - ready - 1n).record, record.record);
  assert.throws(() => deliver(expiry - ready), /validity window/);
  assert.throws(() => verifySetRecord(pin, rows[1 - i], proposal, payload, ready));
  console.log("Support slot", String(through), "milliseconds to expiry", String(record.validUntilMs - ready * 1000n));
  return record.record;
});
assert.equal(records[0], records[1]);
