// Fixed synthetic archives only. Both verify native Rule 20. Their observation
// commitments differ, even where the earlier and later source roots agree.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { AbiCoder, Interface } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { TypedDataEncoder, id } from "ethers/hash";
import { recoverAddress } from "ethers/transaction";
import { concat, dataLength, dataSlice, getBytes, toBeHex } from "ethers/utils";
import {
  SET_RECORD_OBSERVATION, STATE_FIELDS, ZERO, decimalJSON, encodeSetRecord, finalizedState, history, inspectRecord,
  openValue, setRecordAbi, setRecordKey, transactionAbi, verifySetRecord, verifySetRecordV24, verifyValue,
} from "../dist/index.js";
import { command } from "../dist/commands.js";

const PROFILE = "3045bb81f9bb9db110156b6f875d477fa5f8a97af3d8a91282ffc892f5f79f1a";
const BOOTSTRAP = "0x425fef9821de7683c09be22acdb0483f43a83a29eeb16c3ddf32984aa45dd90a";
const CLOSED = "5d3e94063efebc8ce4f423a0bbf461973698d446a97e6efb7976a5b1d7160ec0";
const TXS = "5411a7c4888d7f488e3600f5b149a904074b2e77cbf44c43e6328b3cf5de4187";
const PAIR = "a3f7ec1686809f96f73cf8fb016dd22243a125b19b7a282e43e874eb21314239";
const FULL = "926f99d10fcef4d6c3e8678110d39fa949d031bf0283b46356761cdbc7dbd3f7";
const WIRE = "85a72b9b61b9cbfdb1d2eb53ec2e4d5a1c99db64e98fb9bd30a22c0bf7eb3fa5";
const ARCHIVE = {
  address: "0xcf7ed3acca5a467e9e704c703e8d87f634fb0fc9",
  runtimeHash: "0x6bd8bebbb635d90aad637a2035b7a2fdae668ce5d09022be3f857d9e28d9d64e",
};
const RECEIVER = {
  address: "0x700b6a60ce7eaaea56f065753d8dcb9653dbad35",
  runtimeHash: "0xa58291a82f032e900b6ea7ebc26ba882f03fc35b9fff023667d4f0f2663fab08",
};
const SNAPSHOTS = {
  direct: "0xe7c703ae5b50b815ee3a0e76a942ecf6bce93005511c0ec5158831e45e9c14ed",
  bundle: "0x59865689e103fed6a1afb13423bbf0b3fbfeed414ffa74f7a22443cfd2307cfd",
  full: "0x190d1414016810d686e4ed69445fc6662eab3c4df2b4f6a93cc21239f4ca832c",
};
const EVENT = "0x79e5bb0a10422ec1f229fd8116a0c5d210cb17a18ef18ec2d79091f40b2285f5";
const PACKET = "4bf55197d6105ef7a121af00aea07e15fba1d6561f6b42f12648368be6b6cd0c";
const accepted = [
  {
    slot: 5776, root: "0x51d97ac3d3d2a28a966b4925c9c0d9f5a01ee5579c70ad5f185d80778265b17a",
    stored: "0xb80a7eb6d7f5b1f1cf8b170820752a399a69278a3eb4083d51240c7049e2ea68",
    fullStored: "0x63011b2db35f77327ab0a21d81bf690802614a5d4ccc7cbc6f5e93305e33c12b",
  },
  {
    slot: 5800, root: "0xd1a1ed60af2339bb8eae902ebd8f08abded0d8703b8b37acdabc45a2adadce31",
    stored: "0x050eb58b8f7ec96b22dc01d50b314171c0e79d12834474788a685a2074758913",
    fullStored: "0xd9a91843c551368b1633301d774de0cbcac9925833c5b0baa2d4b1faff2731dd",
  },
];

const sha256 = bytes => createHash("sha256").update(bytes).digest("hex");
const coder = AbiCoder.defaultAbiCoder();
const u16 = n => toBeHex(n, 2);
const u32 = n => toBeHex(n, 4);
const u64 = n => toBeHex(n, 8);
const word = n => toBeHex(n, 32);
const hash = (name, ...words) => keccak256(concat([id("6529." + name), ...words]));
function bytesAt(file, pin) {
  const bytes = readFileSync(file);
  assert.equal(sha256(bytes), pin, "Different fixture bytes");
  return bytes;
}
const read = (file, pin) => JSON.parse(bytesAt(file, pin).toString("utf8"));

assert.equal(process.argv.length, 6, "Expected sealed directory, openings, pair delivery and full delivery");
const [directory, openings, pairPath, fullPath] = process.argv.slice(2);
const { sha256: pins } = read(resolve(directory, "CLOSED.json"), CLOSED);
assert.equal(Object.keys(pins).length, 6714);
assert.equal(pins["profile.json"], PROFILE);
assert.equal(pins["history/transactions.json"], TXS);
const load = name => read(resolve(directory, name), pins[name]);
const fixture = load("profile.json");
const rows = load("history/transactions.json");
const states = load("history/states.json");
const wire = read(openings, WIRE);
assert.equal(wire.seal, CLOSED);
assert.equal(wire.transactions.length, rows.length);
const pair = read(pairPath, PAIR), full = read(fullPath, FULL);
for (const run of [pair, full]) {
  assert.equal(run.sourceProfile, PROFILE);
  assert.equal(run.sourceSeal, CLOSED);
  assert.equal(run.pin, BOOTSTRAP);
  assert.equal(run.event, EVENT);
}
const { network, scheduleRoot, actionPlan: plan } = fixture;
const [tag, genesis] = coder.decode(["bytes32", STATE_FIELDS], fixture.anchorState);
assert.equal(tag, id("6529.State.v2"));
const start = [fixture.genesisFilesRoot, fixture.activationId, fixture.anchorRoot, "0x" + fixture.releaseSha256,
  fixture.schedule.map(s => s.activatedRoot), fixture.anchorHeader, genesis];
const bootstrap = coder.encode(["(bytes32,bytes32,bytes32,bytes32,bytes32[20],bytes," + STATE_FIELDS + ")"], [start]);
assert.equal(keccak256(bootstrap), BOOTSTRAP);
assert.equal(dataLength(bootstrap), 1888);
assert.equal(fixture.schedule.at(-1).activatedRoot, scheduleRoot);

const proposalId = hash("ObjectId.v1", rows[0].txId, word(0), word(0x010b));
const record = encodeSetRecord(network, proposalId, plan.payload, BigInt(plan.issueMs),
  BigInt(plan.validFromMs), BigInt(plan.validUntilMs));
assert.equal(record.eventId, EVENT);
assert.equal(record.key, setRecordKey(network, proposalId));
assert.equal(record.policyHash, plan.policyHash);
assert.equal(record.authorityId, plan.account);
assert.equal(record.bodyHash, plan.actionHash);
assert.equal(record.to, plan.receiver);
assert.equal(record.chainId, BigInt(plan.destinationChainId));
const fields = text => text.split(",").map(pair => {
  const [type, name] = pair.split(" ");
  return { type, name };
});
const TxHeader = fields("uint32 ruleVersion,bytes32 principal,uint8 keyType,bytes32 keyId,bytes32 authRef,"
  + "uint32 nonceLane,uint64 nonce,uint64 notBefore,uint64 expiresAt,uint64 ethRefNumber,bytes32 ethRefHash,"
  + "uint8 feeMode,bytes32 sponsorRef,uint128 maxFee,uint64 maxWork,uint128 tipPerRU");
const OutboundAuthorizeBody = fields("uint64 destinationChainId,address receiver,bytes32 actionType,"
  + "bytes32 payloadHash,uint64 validFromMs,uint64 validUntilMs");
const ApprovalEntry = fields("uint8 form,bytes32 account,uint32[] indices,bytes proof,bytes[] coProofs");
const action = {
  destinationChainId: record.chainId, receiver: record.to, actionType: record.actionType,
  payloadHash: record.payloadHash, validFromMs: record.validFromMs, validUntilMs: record.validUntilMs,
};
const actionCE = concat([u64(record.chainId), record.to, record.actionType, record.payloadHash,
  u64(record.validFromMs), u64(record.validUntilMs)]);
assert.equal(actionCE, plan.actionCE);
assert.equal(TypedDataEncoder.hashStruct("OutboundAuthorizeBody", { OutboundAuthorizeBody }, action), plan.actionHash);
const operation = { account: record.authorityId, expiresAt: plan.expiresAt, opType: 0x0d20, opVersion: 1, action };
const domain = { name: "6529 Network", version: "1", salt: network };
const approvalDigest = TypedDataEncoder.hash(domain, {
  ApproveOutbound: fields("bytes32 proposalId,bytes32 account,uint16 opType,uint16 opVersion,"
    + "OutboundAuthorizeBody action,uint64 expiresAt"),
  OutboundAuthorizeBody,
}, { ...operation, proposalId });
assert.deepEqual(rows.map(t => t.approvalDigest), [null, approvalDigest, null, null]);
const roster = load("history/rosters.json").find(r => r.day === 20766);
const creator = roster.entries.findIndex(e => e.account === plan.submittedBy);
assert.equal(creator, 3);
assert.equal(roster.entries.length, 6);
const entries = roster.entries.map(({ account, active, index }, i) => {
  assert.ok(active && i === index);
  const start = 181 + 36 + 114 * i + 45;
  const proof = dataSlice(rows[1].signedCE, start, start + 65);
  assert.equal(word(recoverAddress(approvalDigest, proof)), account);
  return { form: 1, account, indices: [index], proof, coProofs: [] };
});

// Only these four signed, byte-pinned rows use this exact synthetic admission profile.
function transaction(t, name, schema, types, body, encoded) {
  const time = fixture.activationMs + t.slot * 300000;
  const header = {
    ruleVersion: 20, principal: ZERO, keyType: 1, keyId: plan.submittedBy, authRef: ZERO, nonceLane: 0,
    nonce: t.nonce, notBefore: time, expiresAt: time + 60000, ethRefNumber: 0, ethRefHash: ZERO,
    feeMode: 3, sponsorRef: ZERO, maxFee: 10n ** 19n, maxWork: 3000000, tipPerRU: 1000000000,
  };
  const txId = TypedDataEncoder.hash(domain, { TxHeader, [name]: fields("TxHeader header," + name + "Body body"),
    [name + "Body"]: fields(schema), ...types }, { header, body });
  assert.equal(txId, t.txId);
  assert.equal(proposalId, t.proposalId);
  assert.equal(record.eventId, t.eventId);
  const signature = dataSlice(t.sigCE, 10, 75);
  assert.equal(word(recoverAddress(txId, signature)), plan.submittedBy);
  const sigs = concat([u32(1), u16(1), u32(65), signature, u32(0)]);
  assert.equal(sigs, t.sigCE);
  assert.equal(keccak256(sigs), t.signaturesHash);
  const signed = concat(["0x40010001", network, u32(20), ZERO, "0x01", header.keyId, "0x00", u32(0),
    u64(t.nonce), u64(time), u64(header.expiresAt), "0x000300", toBeHex(header.maxFee, 16), u64(header.maxWork),
    toBeHex(header.tipPerRU, 16), u16(t.operation), u16(2), encoded, sigs]);
  assert.equal(signed, t.signedCE);
  const leaf = hash("TxLeaf.v1", txId, t.signaturesHash);
  assert.equal(leaf, t.txLeaf);
  assert.equal(hash("BodySection.v1", word(1), leaf), t.txSectionRoot);
  const fee = BigInt(t.feePaid);
  assert.equal(concat([txId, u16(t.code), u32(t.detail), toBeHex(fee, 16), u64(t.ruUsed)]), t.resultCE);
  const result = hash("TxResult.v1", txId, word(t.code), word(t.detail), word(fee), word(t.ruUsed));
  assert.equal(result, t.resultLeaf);
  assert.equal(hash("TxResults.v1", word(1), result), t.resultsRoot);
  return [signed, network, txId, sigs, leaf];
}

assert.deepEqual(rows.map(t => t.slot), [5768, 5769, 5770, 5771]);
assert.deepEqual(rows.map(t => t.nonce), [0, 1, 2, 3]);
assert.deepEqual(rows.map(t => t.operation), [0x0108, 0x0109, 0x010c, 0x010c]);
assert.deepEqual(rows.map(t => t.code), [0, 0, 0, 0x2208]);
assert.equal(rows[3].detail, 65536);
assert.equal(rows[3].feePaid, "2293000000000000");
const items = [
  transaction(rows[0], "ProposalCreate2Outbound", "bytes32 account,uint64 expiresAt,uint16 opType,uint16 opVersion,"
    + "OutboundAuthorizeBody action,uint32[] creatorIndices", { OutboundAuthorizeBody },
    { ...operation, creatorIndices: [creator] },
    concat([operation.account, u64(operation.expiresAt), "0x0d200001", actionCE, u32(1), u32(creator)])),
  transaction(rows[1], "ProposalApprove2", "bytes32 proposalId,ApprovalEntry[] entries", { ApprovalEntry },
    { proposalId, entries }, concat([proposalId, u32(entries.length), ...entries.map(e =>
      concat(["0x01", e.account, u32(1), u32(e.indices[0]), u32(65), e.proof, u32(0)]))])),
  ...rows.slice(2).map(t => transaction(t, "ProposalExecute2", "bytes32 proposalId", {}, { proposalId }, proposalId)),
];
const packet = coder.encode(["(bytes,bytes32,bytes32,bytes,bytes32)[]"], [items]);
assert.equal(sha256(getBytes(packet)), PACKET);

const path = slot => load("history/open-" + slot + ".json")[record.key];
// These four direct comparisons cover native commitments only. They have no independent archive authority.
for (const t of rows) {
  const opening = path(t.slot);
  const actual = openValue(t.root, record.key, opening.proof);
  assert.equal(actual.height, BigInt(t.height));
  assert.equal(actual.value, opening.value);
  assert.equal(actual.value, t.slot < plan.execute ? null : record.record);
}

function calls(pin, observation, proof, payload, nowSeconds) {
  assert.equal(keccak256(observation), pin.stored);
  const [o] = coder.decode([SET_RECORD_OBSERVATION], observation);
  assert.equal(coder.encode([SET_RECORD_OBSERVATION], [o]), observation);
  const block = finalizedState(o.selected.toObject());
  assert.equal(block.network, network);
  assert.equal(block.rule, 20);
  assert.equal(block.verifierVersion, 24);
  assert.equal(block.scheduleRoot, scheduleRoot);
  assert.equal(block.blockRoot, pin.root);
  assert.equal(block.slot, BigInt(pin.slot));
  assert.equal(block.rosterRoot, roster.root);
  assert.equal(o.votingRoster, roster.root);
  assert.ok(o.realizedAt > block.slot && o.supportedThrough >= o.realizedAt);
  const value = verifyValue(block, record.key, proof);
  assert.equal(value, record.record);
  assert.equal(keccak256(payload), record.payloadHash);
  const now = nowSeconds * 1000n;
  assert.ok(record.issuedAtMs <= block.nativeTimeMs && block.nativeTimeMs <= now);
  assert.ok(record.validFromMs <= now && now < record.validUntilMs);
  const args = [o, proposalId, payload, proof];
  return {
    inspect: setRecordAbi.encodeFunctionData("inspect", args),
    consume: setRecordAbi.encodeFunctionData("consume", args),
  };
}

const observations = pair.sessions.direct.history.slice(-2);
const checks = accepted.map((pin, i) => {
  const o = observations[i];
  const opening = path(pin.slot);
  assert.equal(o.stored, pin.stored);
  assert.equal(o.source, pin.root);
  assert.equal(opening.value, record.record);
  const seconds = BigInt(fixture.activationMs + o.supportedThrough * 300000) / 1000n;
  const run = now => calls(pin, o.abi, opening.proof, plan.payload, now);
  const data = run(seconds);
  assert.deepEqual(data, run((record.validUntilMs - 1n) / 1000n));
  assert.throws(() => run((record.validUntilMs + 999n) / 1000n));
  assert.throws(() => run(BigInt(fixture.activationMs + pin.slot * 300000) / 1000n - 1n));
  assert.throws(() => calls(pin, o.abi, opening.proof, ZERO, seconds));
  assert.throws(() => calls(pin, observations[1 - i].abi, opening.proof, plan.payload, seconds));
  assert.throws(() => calls(pin, o.abi, path(accepted[1 - i].slot).proof, plan.payload, seconds));
  // Keep the older SDK profile strict. This separate comparison preserves all V24 bytes.
  assert.throws(() => verifySetRecord({
    network, blockRoot: pin.root, scheduleRoot, verifierVersion: 24, commitment: pin.stored,
  }, { observation: o.abi, stateProof: opening.proof }, proposalId, plan.payload, seconds),
  /Different SetRecord source or rule/);
  return { slot: pin.slot, root: pin.root, stored: pin.stored, atSeconds: seconds, receiver: record.to,
    value: 0n, usage: "unknown", bytes: dataLength(data.consume), consumeHash: keccak256(data.consume),
    inspectHash: keccak256(data.inspect) };
});
assert.notEqual(checks[0].consumeHash, checks[1].consumeHash);

// ArchivedTransaction takes the exact same arguments as the SDK transaction
// reader after the authenticated observation. The return schema is unchanged.
const archived = new Interface([
  "function transaction(" + SET_RECORD_OBSERVATION + "," + STATE_FIELDS + ",bytes,bytes,uint32,bytes32,bytes)",
]);
const atomic = new Interface([
  "function advanceAndConsume(bytes," + SET_RECORD_OBSERVATION + ",bytes32,bytes32,bytes)",
]);

function endpoint(o) {
  const [observed] = coder.decode([SET_RECORD_OBSERVATION], o.abi);
  const b = finalizedState(observed.selected.toObject());
  const name = "history/block-" + o.slot + ".ce";
  const frame = bytesAt(resolve(directory, name), pins[name]);
  const header = dataSlice(frame, 4, 422 + 25 * Number(dataSlice(frame, 322, 326)));
  const state = states[o.slot];
  assert.equal(state.root, b.blockRoot);
  assert.equal(state.epoch, Number(b.epoch));
  const raw = concat([u64(b.epoch), u64(b.nativeTimeMs), b.blockRoot, header, state.state]);
  const block = inspectRecord(raw);
  for (const [field, value] of Object.entries(block)) assert.equal(value, b[field]);
  return { observed, block, record: raw };
}

function queryFor(end, i, opening) {
  const t = rows[i], w = wire.transactions[i];
  assert.equal(w.height, t.height);
  return history.transaction(end, {
    ancestry: w.ancestry[end.block.slot], header: w.header, index: t.index, id: t.txId, opening,
  });
}

function archivedInput(observation, query) {
  return archived.encodeFunctionData("transaction", [
    observation, ...transactionAbi.decodeFunctionData("transaction", query.data),
  ]);
}

function checkQueries(group, end, useArchive) {
  assert.equal(group.length, rows.length);
  for (const [i, tx] of group.entries()) {
    const t = rows[i];
    const w = wire.transactions[i];
    assert.deepEqual([tx.id, tx.height, tx.code, tx.detail, tx.sourceFee, tx.work],
      [t.txId, t.height, t.code, t.detail, t.feePaid, t.ruUsed]);
    assert.deepEqual(tx.calls.map(c => c.schema), ["0x0102", "0x0103"]);
    for (const c of tx.calls) {
      const paired = c.schema === "0x0103";
      const query = queryFor(end, i, paired ? w.paired : w.inclusion);
      const data = useArchive ? archivedInput(end.observed, query) : query.data;
      assert.deepEqual(measure(data), { size: c.inputBytes, keccak: c.dataHash });
      assert.deepEqual(query.decode(c.result), {
        height: BigInt(t.height), blockRoot: t.root, signaturesHash: t.signaturesHash,
        result: paired ? { code: t.code, detail: t.detail, feePaid: BigInt(t.feePaid), ruUsed: BigInt(t.ruUsed) } : null,
      });
      assert.equal(c.result, transactionAbi.encodeFunctionResult("transaction", [[
        t.height, t.root, t.signaturesHash, paired, paired ? t.code : 0, paired ? t.detail : 0,
        paired ? t.feePaid : 0, paired ? t.ruUsed : 0,
      ]]));
    }
  }
}

function historyChecks(s, pairMode) {
  const [first, later] = s.observations.map(endpoint);
  if (pairMode) checkQueries(s.transactions, first, false);
  checkQueries(pairMode ? s.archivedTransactions : s.transactions, first, true);
  checkQueries(s.laterTransactions, later, true);

  // The archived reader refused these three queries for the charged repeat.
  const changed = first.observed.toObject(true);
  changed.selected.verifierVersion += 1n;
  const { inclusion, paired } = wire.transactions[3];
  const tail = dataLength(inclusion);
  assert.equal(dataSlice(paired, tail, tail + 2), "0x2208");
  const changedResult = concat([dataSlice(paired, 0, tail), "0x0000", dataSlice(paired, tail + 2)]);
  const inputs = [
    archivedInput(changed, queryFor(first, 3, paired)),
    archivedInput(later.observed, queryFor(first, 3, inclusion)),
    archivedInput(first.observed, queryFor(first, 3, changedResult)),
  ];
  const failures = s.receipts.filter(r => r.action === "ArchivedTransaction.transaction" && !r.accepted);
  assert.deepEqual(failures.map(r => r.refused), ["Unavailable()", "WrongState()", "WrongResult()"]);
  assert.deepEqual(failures.map(receiptInput), inputs.map(measure));
}

function measure(bytes) {
  return { size: dataLength(bytes), keccak: keccak256(bytes) };
}

function receiptInput(row) {
  return { size: row.size, keccak: row.calldata };
}

function checkBundle(s) {
  const [first] = s.observations;
  const [o] = coder.decode([SET_RECORD_OBSERVATION], first.abi);
  const proof = path(first.slot).proof;
  assert.equal(keccak256(wire.bundle), s.history.at(-2).proofDigest);
  const input = (checkpoint, payload) => measure(atomic.encodeFunctionData("advanceAndConsume",
    [wire.bundle, checkpoint, proposalId, payload, proof]));
  const standard = input(o, plan.payload);
  const wrong = o.toObject(true);
  wrong.selected.blockRoot = ZERO;
  const attempts = s.receipts.filter(r => r.action === "RecordReceiver.advanceAndConsume");
  assert.deepEqual(attempts.map(r => r.refused),
    ["NotUsable()", "WrongAction()", "WrongCheckpoint()", null, "BadSequence()"]);
  assert.deepEqual(attempts.map(receiptInput),
    [standard, input(o, "0x" + "02".repeat(32)), input(wrong, plan.payload), standard, standard]);
  assert.deepEqual(attempts.map(r => r.accepted), [false, false, false, true, false]);
  assert.notEqual(attempts[0].sender, attempts[3].sender);
}

function checkSession(mode) {
  const isPair = mode !== "full";
  const s = (isPair ? pair : full).sessions[mode];
  const acceptedIndex = isPair ? 0 : 1;
  const { chainId, header, addresses } = s.destination;
  const seconds = BigInt(header.timestamp);
  assert.equal(chainId, 31337);
  assert.equal(header.hash, SNAPSHOTS[mode]);
  assert.equal(seconds, (record.validUntilMs - 1n) / 1000n);
  const context = isPair && {
    archive: ARCHIVE, receiver: RECEIVER, bootstrap: BOOTSTRAP, network, scheduleRoot,
    chainId: 31337n, verifierVersion: 24, ethereumBlock: SNAPSHOTS[mode],
  };
  const contract = key => ({ address: addresses[key], runtimeHash: s.runtime[key] });
  assert.deepEqual(contract("ArchivedTransaction"), isPair ? {
    address: "0x5fc8d32690cc91d4c39d9d3abcbd16989f875707",
    runtimeHash: "0x1c85a2070fe7074c83c74b1fc51b06da68bbaefcf094f8f1e0d417803b8c4c35",
  } : {
    address: "0x9fe46736679d2d9a65f0992f2272de9f3c7fa6e0",
    runtimeHash: "0x01f9903d1b93a251afbef624ae83255b24ffa7e52f4fcf08cb8f3edd61df7851",
  });
  if (isPair) assert.deepEqual(contract("NativeTransactionReader"), {
    address: "0xdc64a140aa3e981100a9beca4e685f962f0cf6c9",
    runtimeHash: "0xfe44af88004072667226da79cd99dba7ec1960c1c74a6251b2ac13d067deccef",
  });
  if (!isPair) {
    // The reference reader uses the existing V20 API. Its host authenticates
    // the deployment and older observation independently of the six-field tip.
    assert.deepEqual(contract("R20Relay"), {
      address: "0xe7f1725e7734ce288f8367e1bb143e90bb3f0512",
      runtimeHash: "0xc097b684290d410af767869022bfdca78b55677a881c3bb7fa25cbf6cccc1cfa",
    });
    assert.deepEqual(contract("RecordReceiver"), {
      address: record.to, runtimeHash: "0xc8dd3f5563162b41b73e414ac9e050f99d83a0a3b813b3cdbc296865eb8123b7",
    });
    assert.equal(s.history.latest, 5824);
  }
  const receipts = s.receipts.filter(r => r.action === "RecordReceiver.consume");
  assert.equal(s.observations.length, 2);
  for (const [i, o] of s.observations.entries()) {
    const expected = accepted[i];
    const commitment = isPair ? expected.stored : expected.fullStored;
    assert.deepEqual([o.slot, o.source, o.stored, o.deliveredHere],
      [expected.slot, expected.root, commitment, i === acceptedIndex]);
    const [o24] = coder.decode([SET_RECORD_OBSERVATION], observations[i].abi);
    const [actual] = coder.decode([SET_RECORD_OBSERVATION], o.abi);
    assert.deepEqual(actual.selected.slice(0, 11), o24.selected.slice(0, 11));
    assert.equal(actual.votingRoster, o24.votingRoster);
    assert.equal(actual.realizedAt, o24.realizedAt);
    assert.equal(actual.supportedThrough, isPair ? o24.supportedThrough : o24.realizedAt);
    const base = { network, scheduleRoot, verifierVersion: isPair ? 24 : 20, blockRoot: expected.root, commitment };
    const snapshot = isPair && {
      archive: contract("R20Pair"), receiver: contract("RecordReceiver"), bootstrap: pair.pin, ethereumBlock: header.hash,
    };
    const p = isPair ? { ...base, ...snapshot } : base;
    const e = { observation: o.abi, stateProof: path(o.slot).proof };
    const run = (pin, evidence, when) => isPair
      ? verifySetRecordV24(context, pin, evidence, proposalId, plan.payload, when)
      : verifySetRecord(pin, evidence, proposalId, plan.payload, when);
    const a = run(p, e, seconds);
    const cli = () => command(["set-record", "proof", "pin", proposalId, plan.payload, String(seconds)],
      name => decimalJSON({ proof: e, pin: base }[name]));
    if (isPair) assert.throws(cli, /source or rule/);
    else assert.equal(cli(), decimalJSON(a));
    assert.deepEqual(measure(a.inspectData), o.inspect);
    assert.deepEqual(measure(a.consumeData), o.consume);
    assert.equal(a.record, record.record);
    assert.equal(a.eventId, EVENT);
    assert.equal(a.observationHash, o.stored);
    assert.equal(a.usage, "unknown");
    assert.equal(a.value, 0n);
    assert.throws(() => run(p, e, seconds + 1n), /window/);
    assert.throws(() => run({ ...p, verifierVersion: isPair ? 20 : 24 }, e, seconds), /source or rule/);
    const other = isPair ? full.sessions.full.observations[i] : observations[i];
    assert.throws(() => run({ ...p, commitment: other.stored }, { ...e, observation: other.abi }, seconds),
      /source or rule/);
    if (isPair) {
      assert.throws(() => run({ ...p, ethereumBlock: SNAPSHOTS[mode === "direct" ? "bundle" : "direct"] },
        e, seconds), /snapshot/);
    }
    assert.throws(() => run(p, { ...e, stateProof: path(accepted[1 - i].slot).proof }, seconds));
    const replay = receipts.filter(r => r.calldata === o.consume.keccak && r.refused === "AlreadyRecorded()");
    assert.equal(replay.length, 1);
    assert.equal(replay[0].accepted, false);
  }
  historyChecks(s, isPair);
  const [first, later] = s.observations;
  assert.ok(receipts.some(r => !r.accepted && r.refused === "NotUsable()" && r.calldata === later.consume.keccak));
  const acceptedReceipts = s.receipts.filter(r => r.accepted &&
    ["RecordReceiver.consume", "RecordReceiver.advanceAndConsume"].includes(r.action));
  assert.equal(acceptedReceipts.length, 1);
  const [saved] = acceptedReceipts;
  assert.equal(saved.tx, s.delivered);
  assert.ok(saved.accepted && BigInt(saved.number) < BigInt(header.number));
  if (mode !== "bundle") {
    assert.equal(saved.action, "RecordReceiver.consume");
    assert.equal(saved.calldata, s.observations[acceptedIndex].consume.keccak);
  } else {
    assert.equal(saved.action, "RecordReceiver.advanceAndConsume");
    checkBundle(s);
    const events = saved.events.filter(event => event.address === RECEIVER.address);
    assert.deepEqual(events, [{
      address: record.to, topics: [id("Recorded(bytes32,bytes32,bytes32,bytes32)"), EVENT, proposalId, first.source],
      data: record.payload,
    }]);
    assert.ok(saved.events.some(event => event.address === ARCHIVE.address && event.topics[1] === first.source
      && event.topics[2] === first.stored && event.data === first.abi));
  }
  return { mode, snapshot: header.hash, atSeconds: seconds, delivered: saved.tx, gas: saved.gas,
    acceptedSlot: s.observations[acceptedIndex].slot, transactionQueries: isPair ? 24 : 16 };
}

const sessions = ["direct", "bundle", "full"].map(checkSession);
console.log(decimalJSON({ scope: "Pinned synthetic Rule 20 delivery readouts. No RPC or submission.",
  profile: PROFILE, manifest: CLOSED, packet: PACKET, pair: PAIR, full: FULL, openings: WIRE,
  proposalId, eventId: record.eventId, checks, sessions }));
