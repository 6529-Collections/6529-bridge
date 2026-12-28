// Optional offline test. The component has no signed blocks, schedule or
// finality. Never manufacture an archive observation from these openings.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { AbiCoder } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { TypedDataEncoder, id } from "ethers/hash";
import { concat, dataLength, dataSlice, getBytes, toBeHex } from "ethers/utils";
import { ZERO, encodeSetRecord, openValue, setRecordKey } from "../dist/index.js";

const digest = "ee3163c1d6b04b947c1794ddebeecab2e7183d38dd7511f8ad5ccc7233171f27";
assert.equal(process.argv.length, 3, "Expected one local component fixture path");
const bytes = readFileSync(process.argv[2]);
assert.equal(createHash("sha256").update(bytes).digest("hex"), digest, "Different action component");
const fixture = JSON.parse(bytes.toString("utf8"));
const [create, approve, execute, repeat] = fixture.tx;
const [before, issued, repeated] = fixture.openings;
const { network } = issued;
const domain = { name: "6529 Network", version: "1", salt: network };
const u16 = n => toBeHex(n, 2);
const u32 = n => toBeHex(n, 4);
const u64 = n => toBeHex(n, 8);
const word = n => toBeHex(n, 32);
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

// This exact test issuer uses an empty principal, a direct wallet key,
// no optional references and fee mode 3. Only this component uses that profile.
function transaction(row, name, schema, extra, body, expectedBody) {
  const header = {
    ruleVersion: 20, principal: ZERO, keyType: 1, keyId: row.actor, authRef: ZERO, nonceLane: 0,
    nonce: row.nonce, notBefore: row.timeMs, expiresAt: row.timeMs + 60000,
    ethRefNumber: 0, ethRefHash: ZERO, feeMode: 3, sponsorRef: ZERO, maxFee: 100n * 10n ** 18n,
    maxWork: 6150000, tipPerRU: 0,
  };
  const types = { TxHeader, [name]: fields("TxHeader header," + name + "Body body"),
    [name + "Body"]: fields(schema), ...extra };
  const txId = TypedDataEncoder.hash(domain, types, { header, body });
  assert.equal(txId, row.eip712Digest);
  assert.equal(txId, row.txId);
  const signature = dataSlice(row.sigCE, 10, 75);
  const sigCE = concat([u32(1), u16(1), u32(65), signature, u32(0)]);
  assert.equal(sigCE, row.sigCE);
  assert.equal(keccak256(sigCE), row.sigHash);
  const signedCE = concat([
    "0x40010001", network, u32(20), ZERO, "0x01", row.actor, "0x00", u32(0), u64(row.nonce),
    u64(row.timeMs), u64(header.expiresAt), "0x000300", toBeHex(header.maxFee, 16), u64(header.maxWork),
    toBeHex(0, 16), u16(row.op), u16(2), expectedBody, sigCE,
  ]);
  assert.equal(signedCE, row.signedCE);
  return keccak256(concat([id("6529.TxLeaf.v1"), txId, row.sigHash]));
}

const proposalId = keccak256(concat([id("6529.ObjectId.v1"), create.txId, word(0), word(0x010b)]));
const start = BigInt(dataSlice(issued.actionCE, 92, 100));
const end = BigInt(dataSlice(issued.actionCE, 100, 108));
const encoded = encodeSetRecord(network, proposalId, fixture.payload, BigInt(execute.timeMs), start, end);
const action = {
  destinationChainId: encoded.chainId, receiver: encoded.to, actionType: encoded.actionType,
  payloadHash: encoded.payloadHash, validFromMs: start, validUntilMs: end,
};
const actionCE = concat([u64(action.destinationChainId), action.receiver, action.actionType, action.payloadHash,
  u64(start), u64(end)]);
assert.equal(TypedDataEncoder.hashStruct("OutboundAuthorizeBody", { OutboundAuthorizeBody }, action), encoded.bodyHash);
const outbound = {
  account: encoded.authorityId, expiresAt: create.timeMs + 604860000, opType: 0x0d20, opVersion: 1, action,
};
const approvalDigest = TypedDataEncoder.hash(domain, {
  ApproveOutbound: fields("bytes32 proposalId,bytes32 account,uint16 opType,uint16 opVersion,"
    + "OutboundAuthorizeBody action,uint64 expiresAt"),
  OutboundAuthorizeBody,
}, { ...outbound, proposalId });
assert.equal(approvalDigest, fixture.approvalDigest);

const proof = dataSlice(approve.signedCE, 262, 327);
const entry = { form: 1, account: approve.actor, indices: [0], proof, coProofs: [] };
assert.deepEqual(fixture.tx.map(t => t.op), [0x0108, 0x0109, 0x010c, 0x010c]);
assert.deepEqual(fixture.tx.map(t => t.nonce), [0, 1, 2, 3]);
assert.deepEqual(fixture.tx.map(t => t.resultCode), [0, 0, 0, 0x2208]);
const leaves = [
  transaction(create, "ProposalCreate2Outbound", "bytes32 account,uint64 expiresAt,uint16 opType,uint16 opVersion,"
    + "OutboundAuthorizeBody action,uint32[] creatorIndices", { OutboundAuthorizeBody },
    { ...outbound, creatorIndices: [0] },
    concat([outbound.account, u64(outbound.expiresAt), "0x0d200001", actionCE, u32(1), u32(0)])),
  transaction(approve, "ProposalApprove2", "bytes32 proposalId,ApprovalEntry[] entries", { ApprovalEntry },
    { proposalId, entries: [entry] },
    concat([proposalId, u32(1), "0x01", entry.account, u32(1), u32(0), u32(65), proof, u32(0)])),
  ...[execute, repeat].map(t => transaction(t, "ProposalExecute2", "bytes32 proposalId", {}, { proposalId }, proposalId)),
];
assert.equal(new Set(leaves).size, 4);
const items = fixture.tx.map((t, i) => [t.signedCE, network, t.txId, t.sigCE, leaves[i]]);
const packet = AbiCoder.defaultAbiCoder().encode(["(bytes,bytes32,bytes32,bytes,bytes32)[]"], [items]);
const packetSha256 = createHash("sha256").update(getBytes(packet)).digest("hex");
assert.equal(packetSha256, "45f2fb37c71948860b1f77eb3a6a94a00d37bbbbe0bcae79d300b020d8bef00f");
assert.equal(repeat.charged, "218560000000000000");
assert.equal(repeat.written, 0);
assert.notEqual(issued.appRoot, repeated.appRoot);
assert.equal(before.value, null);
assert.equal(dataLength(encoded.record), 280);

for (const row of fixture.openings) {
  assert.equal(row.network, network);
  assert.equal(row.proposalId, proposalId);
  assert.equal(row.actionCE, actionCE);
  assert.equal(row.actionHash, encoded.bodyHash);
  assert.equal(row.eventId, encoded.eventId);
  assert.equal(row.key, setRecordKey(network, proposalId));
  assert.equal(row.authority, encoded.authorityId);
  assert.equal(row.policyHash, encoded.policyHash);
  assert.equal(dataSlice(row.stateProof, 38, 458), row.stateCE);
  assert.equal(dataSlice(row.stateCE, 60, 92), row.appRoot);
  // The pinned fixture permits a local byte comparison only.
  const v = openValue(row.blockRoot, row.key, row.stateProof);
  assert.equal(v.network, network);
  assert.equal(v.rule, 20);
  assert.equal(v.stateRoot, row.stateRoot);
  assert.equal(v.height, BigInt(row.height));
  assert.equal(v.nativeTimeMs, BigInt(row.timeMs));
  assert.equal(v.rosterRoot, row.roster);
  assert.equal(v.stateEpoch, 0n);
  assert.equal(v.scheduleRoot, ZERO);
  assert.equal(v.value, row.value);
  assert.equal(v.value, row === before ? null : encoded.record);
}
console.log(JSON.stringify({ scope: fixture.scope, fixtureSha256: digest, packetSha256, proposalId, approvalDigest,
  eventId: encoded.eventId, actionHash: encoded.bodyHash, txLeaves: leaves }, null, 2));
