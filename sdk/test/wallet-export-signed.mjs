// Match the sealed, signed 256-validator V31 trial offline. Only the last
// observation in the single-publication run was available to applications.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { AbiCoder } from "ethers/abi";
import { keccak256, sha256 } from "ethers/crypto";
import { dataLength } from "ethers/utils";
import { SET_RECORD_OBSERVATION, ZERO, walletAtExport, walletExportAbi } from "../dist/index.js";

const coder = AbiCoder.defaultAbiCoder();
function pinned(path, digest) {
  const raw = readFileSync(path);
  assert.equal(sha256(raw), digest);
  return JSON.parse(raw.toString("utf8"));
}
assert.equal(process.argv.length, 6, "Expected witness, V31 run, local replay and independent replay SHA-256");
const runHash = "0xa48c70cb6bc62003f9190b6c2bf7fb5c852d3eb5a7c4f01e157ef16c91ebaa64";
const witnessHash = "0x795cdc3df9bffdbd5491d0517d0d39c656d243aa738e9614956e47861269c582";
const witness = pinned(process.argv[2], witnessHash);
const run = pinned(process.argv[3], runHash);
assert.equal(witness.runSha256, runHash.slice(2));
assert.equal(witness.selector, "0x47f2d8d8");
assert.equal(witness.signature, walletExportAbi.getFunction("walletAtExport").format("sighash"));
assert.equal(run.version, 31);
assert.equal(run.publications.length, 1);
const [record] = run.publications;
assert.equal(record.to, 6064);
assert.equal(record.root, "0x053f748aca1af1542b131c10a4c1ced2530b75d37bc0b650468d6c21b2c2c7f6");
assert.equal(record.commitment, "0x8ed819ff281ac45e5d881240c60a5e3a53c134619064859a23055d4ea2fb877e");

function evidence(sample, row) {
  const [cycle, tdhRuleId, cutoffNumber, cutoffHash, cutoffTimestamp,
    walletCount, identityCount, totalTDH, tokenRoot, tokenCount] = sample.header;
  const [[cid, identityTDH, walletTDH, members], index, siblings] = row.opening;
  return {
    observation: coder.encode([SET_RECORD_OBSERVATION], [sample.observation]),
    state: sample.state,
    header: { cycle, tdhRuleId, cutoffNumber, cutoffHash, cutoffTimestamp,
      walletCount, identityCount, totalTDH, tokenRoot, tokenCount },
    opening: { standing: { cid, identityTDH, walletTDH, walletCount: members }, index, siblings },
  };
}

const replay = pinned(process.argv[4], process.argv[5]);
assert.equal(replay.run, runHash.slice(2));
assert.equal(replay.witness, witnessHash.slice(2));
assert.equal(replay.controller, witness.archive);
assert.equal(replay.reader, "0x9a676e781a523b5d0c0e43731313a708cb607508");
const row = label => {
  const rows = replay.rows.filter(item => item.label === label);
  assert.equal(rows.length, 1);
  return rows[0];
};
const publish = row("publish");
assert.equal(publish.number, 124);
assert.equal(publish.to, replay.controller);
assert.equal(publish.refusal, null);
assert.equal(row("unpublished").number, publish.number);
assert.notEqual(row("unpublished").block, publish.block);
assert.equal(row("unpublished").refusal, "Unavailable");
const log = publish.logs[2];
assert.equal(log.address, replay.controller);
assert.equal(log.blockHash, publish.block);
assert.equal(log.removed, false);
assert.deepEqual(log.topics, [
  "0x8becff047d2bd3689dc2741d2428e4104fb577a0b314eaf7065524424e81be0f", record.root, record.commitment,
]);
assert.equal(keccak256(log.data), record.commitment);
const pin = {
  chainId: witness.chainId, verifierVersion: run.version, network: witness.network,
  controller: { address: replay.controller, runtimeHash: run.runtime.R20Medium },
  reader: { address: replay.reader, runtimeHash: replay.runtime },
  anchorRoot: "0xc56c7a9abe73b724445a829f30e58f7b822eff4c725935998da14cae9dfc8828",
  bootstrap: witness.bootstrap, scheduleRoot: witness.schedule, ethereumBlock: publish.block,
  publication: { blockRoot: record.root, commitment: record.commitment },
};
const current = witness.samples["6064"];
assert.deepEqual(current.header, witness.samples["6024"].header);
assert.equal(row("expired").refusal, "Stale");
assert.equal(row("aged").refusal, "Stale");
assert.equal(row("historical").refusal, null);
for (const i of [0, 1]) {
  const entry = current.cases[i];
  const wallet = i ? "0xff2f9a9cc2853fa32d1523c840246ef01fc83dcf" : "0x0032b5247848023cb3fa7f791bc167b2052ad626";
  assert.equal(entry.wallet, wallet);
  const query = { ethereumBlock: publish.block, blockRoot: record.root, rule: 20, wallet,
    cycle: 20766, tdhRuleId: "0x1643723500d1479a563d477f68aa04b5ac81acf7a755f4a54ac720807e3c8f91" };
  const proof = evidence(current, entry);
  assert.equal(proof.observation, log.data);
  assert.equal(proof.opening.index, i ? 255 : 0);
  assert.deepEqual(entry.opening, witness.samples["6024"].cases[i].opening);
  const result = walletAtExport(pin, query, proof);
  assert.equal(result.exportHash, current.exportHash);
  assert.equal(result.block.nativeTimeMs, 1794273600000n);
  assert.equal(result.boundarySeconds, 1794182400n);
  assert.equal(result.cutoffSeconds, 1794182399n);
  assert.equal(result.data, entry.calldata);
  assert.equal(dataLength(result.data), 1892);
  assert.equal(sha256(result.data), "0x" + entry.calldataSha256);
  // The archive publication, both later reads and the separately replayed
  // atomic branch have the same controller storage digest in this trial.
  for (const label of ["wallet-" + i, i ? "reuse" : "historical"]) {
    const read = row(label);
    assert.equal(read.to, result.to);
    assert.equal(read.refusal, null);
    assert.equal(read.storageHash, publish.storageHash);
    assert.equal(read.calldataSha256, entry.calldataSha256);
    const value = result.decode(read.result);
    assert.equal(value.walletTDH, i ? 68640n : 236640n);
    assert.equal(value.consolidationTDH, value.walletTDH);
    assert.equal(value.walletCount, 1);
  }
  assert.throws(() => result.decode(row("wallet-" + (1 - i)).result));
  assert.throws(() => walletAtExport(pin, { ...query, cycle: 20767 }, proof));
  assert.throws(() => walletAtExport(pin, { ...query, ethereumBlock: row("unpublished").block }, proof));
  if (i === 0) {
    for (const [index, value] of current.header.entries()) {
      const header = [...current.header];
      header[index] = typeof value === "string" ? keccak256(value) : value + (index === 5 ? -1 : 1);
      const call = walletExportAbi.encodeFunctionData("walletAtExport",
        [current.observation, current.state, entry.wallet, header, entry.opening]);
      const control = row("header-" + index);
      assert.equal(control.refusal, "WrongExport");
      assert.equal(control.calldataSha256, sha256(call).slice(2));
      assert.throws(() => walletAtExport(pin, query, evidence({ ...current, header }, entry)));
    }
  }
  for (const slot of [264, 5736, 6024]) {
    const sample = witness.samples[slot];
    const old = sample.cases[i];
    const refused = row("unpublished-" + slot + "-" + i);
    assert.equal(refused.refusal, "Unavailable");
    assert.equal(refused.calldataSha256, old.calldataSha256);
    // ABI comparison only. The six historical calls cannot pass the pinned helper.
    assert.equal(walletExportAbi.encodeFunctionData("walletAtExport",
      [sample.observation, sample.state, old.wallet, sample.header, old.opening]), old.calldata);
    assert.equal(sha256(old.calldata), "0x" + old.calldataSha256);
    const earlier = evidence(sample, old);
    assert.throws(() => walletAtExport(pin, query, earlier));
    const missing = { blockRoot: sample.blockRoot, commitment: ZERO };
    assert.throws(() => walletAtExport({ ...pin, publication: missing },
      { ...query, blockRoot: sample.blockRoot }, earlier));
    assert.throws(() => walletAtExport(pin, query, { ...proof, state: earlier.state }));
  }
  console.log("V31 trial", proof.opening.index, result.expected.walletTDH, dataLength(result.data), sha256(result.data));
}
