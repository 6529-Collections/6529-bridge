import { AbiCoder, Interface, type Result } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { concat, dataLength, dataSlice, toBeHex, toUtf8Bytes } from "ethers/utils";
import { FINALIZED, decode, encode } from "./abi.js";
import type { ContractPin } from "./client.js";
import { openValue, verifyValue } from "./proof.js";
import { splitRecoveryLinks } from "./recovery.js";
import { check, finalizedState, hex, identifier, object, uint, type Hex } from "./types.js";

const coder = AbiCoder.defaultAbiCoder();
const hash = (text: string) => keccak256(toUtf8Bytes(text)) as Hex;
const authorityId = keccak256(concat([hash("6529.SystemAccount.v1"), hash("NETWORK")])) as Hex;
// The trial's six uint16 NETWORK parameters followed by its uint64 delay in milliseconds.
const policy = concat([...[2, 3, 1, 2, 1, 2].map(n => toBeHex(n, 2)), toBeHex(604800000, 8)]);
const policyHash = keccak256(concat([hash("6529.ProtocolRule.v1"), hash("NETWORK"), keccak256(policy)])) as Hex;
const typeHash = hash("OutboundAuthorizeBody(uint64 destinationChainId,address receiver,bytes32 actionType,"
  + "bytes32 payloadHash,uint64 validFromMs,uint64 validUntilMs)");
const actionType = hash("6529.SetRecord.v1");
const chainId = 31337n;
const to = "0x700b6a60ce7eaaea56f065753d8dcb9653dbad35";
export const setRecordDestination = Object.freeze({ chainId, to });

export const SET_RECORD_OBSERVATION = "(" + FINALIZED
  + " selected,uint64 realizedAt,uint64 supportedThrough,bytes32 votingRoster)";
export const setRecordAbi = new Interface([
  "function inspect(" + SET_RECORD_OBSERVATION + ",bytes32,bytes32,bytes) view returns (bytes32 id,bool used)",
  "function consume(" + SET_RECORD_OBSERVATION + ",bytes32,bytes32,bytes) returns (bytes32 id)",
]);

/** Obtain these independently from the pinned trial archive and its configuration. */
export interface SetRecordPin {
  readonly network: Hex;
  readonly blockRoot: Hex;
  readonly scheduleRoot: Hex;
  readonly verifierVersion: number;
  /** The archive's observation(blockRoot) at the chosen Ethereum block. */
  readonly commitment: Hex;
}

interface ArchiveSnapshot {
  readonly archive: ContractPin;
  readonly receiver: ContractPin;
  readonly bootstrap: Hex;
  readonly ethereumBlock: Hex;
}

/** Independently chosen deployment, source schedule and destination block. */
export interface SetRecordV24Context extends ArchiveSnapshot {
  readonly chainId: bigint;
  readonly network: Hex;
  readonly scheduleRoot: Hex;
  readonly verifierVersion: 24;
}

/** The host authenticates these reads at one destination block, separately from the proof. */
export interface SetRecordV24Pin extends SetRecordPin, ArchiveSnapshot {
  readonly verifierVersion: 24;
}

export interface SetRecordEvidence {
  /** abi.encode(Observation) from the Remembered event. */
  readonly observation: Hex;
  readonly stateProof: Hex;
}

export function exact(input: unknown, fields: string[]) {
  const v = object(input);
  check(Object.keys(v).length === fields.length && fields.every(k => Object.hasOwn(v, k)),
    "Unexpected SetRecord fields");
  return v;
}

export function sameContract(configured: unknown, observed: unknown): Hex {
  const fields = ["address", "runtimeHash"];
  const expected = exact(configured, fields), actual = exact(observed, fields);
  const address = identifier(expected.address, 20);
  check(address === identifier(actual.address, 20)
    && identifier(expected.runtimeHash) === identifier(actual.runtimeHash), "Different SetRecord contract");
  return address;
}

/** JSON inputs are separate so an untrusted proof cannot choose its own pin. */
function setRecordInputs(pin: unknown, evidence: unknown): [SetRecordPin, SetRecordEvidence] {
  const p = exact(pin, ["network", "blockRoot", "scheduleRoot", "verifierVersion", "commitment"]);
  const e = exact(evidence, ["observation", "stateProof"]);
  return [{
    network: identifier(p.network), blockRoot: identifier(p.blockRoot), scheduleRoot: identifier(p.scheduleRoot),
    verifierVersion: Number(uint(p.verifierVersion, 32)), commitment: identifier(p.commitment),
  }, { observation: hex(e.observation, 480), stateProof: hex(e.stateProof, 546, 24000) }];
}

/** One native proposal has the same event identity under every subsequent root. */
export function setRecordKey(network: Hex, proposalId: Hex): Hex {
  const id = keccak256(concat([
    toUtf8Bytes("6529.Outbound.v1"), identifier(network), authorityId, identifier(proposalId),
  ]));
  return concat(["0x1608", id]) as Hex;
}

/** Reconstruct the fixed 280-byte authorization. Encoding alone proves no membership. */
export function encodeSetRecord(network: Hex, proposalId: Hex, payload: Hex,
  issuedAtMs: bigint, validFromMs: bigint, validUntilMs: bigint) {
  network = identifier(network);
  proposalId = identifier(proposalId);
  payload = identifier(payload);
  issuedAtMs = uint(issuedAtMs);
  validFromMs = uint(validFromMs);
  validUntilMs = uint(validUntilMs);
  check(issuedAtMs > 0n && issuedAtMs < validUntilMs && validFromMs < validUntilMs, "Invalid SetRecord interval");
  const key = setRecordKey(network, proposalId);
  const eventId = dataSlice(key, 2) as Hex;
  const payloadHash = keccak256(payload) as Hex;
  const bodyHash = keccak256(coder.encode(
    ["bytes32", "uint64", "address", "bytes32", "bytes32", "uint64", "uint64"],
    [typeHash, chainId, to, actionType, payloadHash, validFromMs, validUntilMs],
  )) as Hex;
  const record = concat([
    "0x16080001", network, authorityId, proposalId, policyHash, bodyHash, toBeHex(chainId, 8), to,
    actionType, payloadHash, toBeHex(issuedAtMs, 8), toBeHex(validFromMs, 8), toBeHex(validUntilMs, 8),
  ]) as Hex;
  return Object.freeze({ network, proposalId, payload, issuedAtMs, validFromMs, validUntilMs, key, eventId,
    chainId, to, authorityId, policyHash, typeHash, actionType, payloadHash, bodyHash, record });
}

function checkpoint(p: Omit<SetRecordPin, "commitment">, raw: Hex, version: 20 | 24 | 27) {
  const observed: Result = coder.decode([SET_RECORD_OBSERVATION], raw)[0];
  check(coder.encode([SET_RECORD_OBSERVATION], [observed]) === raw, "Noncanonical archive observation");
  const block = finalizedState(observed[0].toObject());
  check(block.network === p.network && block.blockRoot === p.blockRoot && block.scheduleRoot === p.scheduleRoot
    && block.rule === 20 && block.verifierVersion === version && p.verifierVersion === version,
    "Different SetRecord source or rule");
  check(block.epoch > 0n && block.height > 0n && observed[1] > block.slot && observed[2] >= observed[1],
    "Invalid archive observation");
  identifier(observed[3]);
  if (version === 27) {
    const slot = block.slot;
    check(slot === block.epoch * 8n && slot >= 5472n && slot + 23n < 6336n && slot % 288n <= 264n
      && block.nativeTimeMs === 20746n * 86400000n + slot * 300000n
      && observed[1] === slot + 16n && observed[2] === slot + 23n && observed[3] === block.rosterRoot,
    "Different V27 support window");
    identifier(block.continuation);
  }
  return { block, observed };
}

/**
 * Check an authorization at a supplied archive observation and destination time.
 * This offline check does not read receiver state. Query inspectData separately
 * for prior use. Only the destination can atomically check and record consumption.
 */
export function verifySetRecord(pin: SetRecordPin, evidence: SetRecordEvidence,
  proposalId: Hex, payload: Hex, destinationSeconds: bigint) {
  return verifySetRecordFiles(pin, evidence, proposalId, payload, destinationSeconds);
}

/** The CLI and default SDK path both require verifier 20. */
export function verifySetRecordFiles(pin: unknown, evidence: unknown,
  proposalId: Hex, payload: Hex, destinationSeconds: bigint) {
  const [p, e] = setRecordInputs(pin, evidence);
  return authorization(20, p, e, proposalId, payload, destinationSeconds);
}

/**
 * Explicit Rule 20 / verifier 24 trial. Compare the authenticated archive read
 * to independent deployment pins. This offline call cannot authenticate an RPC.
 */
export function verifySetRecordV24(context: SetRecordV24Context, pin: SetRecordV24Pin,
  evidence: SetRecordEvidence, proposalId: Hex, payload: Hex, destinationSeconds: bigint) {
  const snapshot = ["archive", "receiver", "bootstrap", "ethereumBlock"];
  const c = exact(context, [...snapshot, "chainId", "network", "scheduleRoot", "verifierVersion"]);
  const { archive, receiver, bootstrap, ethereumBlock, ...base } = exact(pin,
    [...snapshot, "network", "blockRoot", "scheduleRoot", "verifierVersion", "commitment"]);
  const [p, e] = setRecordInputs(base, evidence);
  check(uint(c.chainId) === chainId && sameContract(c.receiver, receiver) === to
    && sameContract(c.archive, archive) !== to
    && uint(c.verifierVersion, 32) === 24n && identifier(c.network) === p.network
    && identifier(c.scheduleRoot) === p.scheduleRoot
    && identifier(c.bootstrap) === identifier(bootstrap)
    && identifier(c.ethereumBlock) === identifier(ethereumBlock), "Different SetRecord deployment or snapshot");
  return authorization(24, p, e, proposalId, payload, destinationSeconds);
}

/** Internal to the V27 reader. It first checks the deployment, destination block and event locator. */
export function authorizationV27(pin: SetRecordPin, evidence: unknown,
  proposalId: Hex, payload: Hex, destinationSeconds: bigint) {
  const [p, e] = setRecordInputs(pin, evidence);
  return authorization(27, p, e, proposalId, payload, destinationSeconds);
}

function authorization(version: 20 | 24 | 27, p: SetRecordPin, e: SetRecordEvidence,
  proposalId: Hex, payload: Hex, destinationSeconds: bigint) {
  check(keccak256(e.observation) === p.commitment, "Wrong archive observation commitment");
  const { block, observed } = checkpoint(p, e.observation, version);
  const action = claim(block, e.stateProof, proposalId, payload, destinationSeconds);
  const args = [observed, action.proposalId, action.payload, e.stateProof];
  return Object.freeze({ ...action, blockRoot: p.blockRoot, observationHash: p.commitment, value: 0n,
    usage: "unknown" as const, inspectData: encode(setRecordAbi, "inspect", args),
    consumeData: encode(setRecordAbi, "consume", args) });
}

function claim(block: ReturnType<typeof finalizedState>, proof: Hex, proposalId: Hex,
  payload: Hex, destinationSeconds: bigint) {
  const key = setRecordKey(block.network, proposalId);
  const value = verifyValue(block, key, proof);
  check(value !== null, "SetRecord authorization absent");
  check(value.length === 2 + 2 * 280, "Invalid SetRecord length");
  const time = (offset: number) => BigInt(dataSlice(value, offset, offset + 8));
  const action = encodeSetRecord(block.network, proposalId, payload, time(256), time(264), time(272));
  check(action.record === value, "SetRecord authorization mismatch");
  const nowMs = uint(destinationSeconds) * 1000n;
  check(action.issuedAtMs <= block.nativeTimeMs, "SetRecord issuance follows the checkpoint");
  check(block.nativeTimeMs <= nowMs, "SetRecord checkpoint is in the future");
  check(action.validFromMs <= nowMs && nowMs < action.validUntilMs, "Outside SetRecord validity window");
  return action;
}

export const pairRecordAbi = new Interface([
  "function publish((bytes32 previous,bytes32 selected,uint32 day,bytes plan,bytes roster,bytes weights,bytes link),"
    + SET_RECORD_OBSERVATION + ",bytes32,bytes32,bytes) returns (bytes32)",
]);

export interface PairRecordPin extends Pick<SetRecordV24Context, "chainId" | "network" | "scheduleRoot" | "verifierVersion"> {
  /** The authenticated previous archive root and the host's requested candidate. */
  readonly previous: Hex;
  readonly selected: Hex;
}

export interface PairRecordEvidence extends SetRecordEvidence {
  readonly plan: Hex;
  readonly roster: Hex;
  readonly weights: Hex;
  readonly link: Hex;
}

/**
 * Encode a zero-value PairRecord.publish candidate only. The pair verifier
 * checks native finality, the roster transition and the exact observation.
 * The host must separately authenticate the wrapper and its dependencies.
 */
export function encodePairRecordPublication(pin: PairRecordPin, evidence: PairRecordEvidence,
  proposalId: Hex, payload: Hex, destinationSeconds: bigint): Hex {
  const previous = identifier(pin.previous), selected = identifier(pin.selected);
  check(uint(pin.chainId) === chainId && pin.verifierVersion === 24 && previous !== selected,
    "Expected a local V24 update");
  return publication(24, previous, selected, identifier(pin.network), identifier(pin.scheduleRoot),
    evidence, proposalId, payload, destinationSeconds);
}

/** Internal V27 wrapper. The checked publication encoder authenticates its prior snapshot separately. */
export function publicationV27(previous: Hex, selected: Hex, network: Hex, scheduleRoot: Hex,
  evidence: PairRecordEvidence, proposalId: Hex, payload: Hex, destinationSeconds: bigint) {
  return publication(27, previous, selected, network, scheduleRoot, evidence, proposalId, payload, destinationSeconds);
}

function publication(version: 24 | 27, previous: Hex, selected: Hex, network: Hex, scheduleRoot: Hex,
  evidence: PairRecordEvidence, proposalId: Hex, payload: Hex, destinationSeconds: bigint): Hex {
  const { block, observed } = checkpoint({ network, scheduleRoot, verifierVersion: version, blockRoot: selected },
    hex(evidence.observation, 480), version);
  const proof = hex(evidence.stateProof, 546, 24000);
  const action = claim(block, proof, proposalId, payload, destinationSeconds);
  const day = uint(block.nativeTimeMs / 86400000n, 32);
  const plan = hex(evidence.plan, 546, 24000), roster = hex(evidence.roster, 546, 24000);
  const weights = hex(evidence.weights, 9, (version === 27 ? 64 : 32) * 9);
  const link = hex(evidence.link, 96, 4 * 1024 * 1024);
  const prior = (family: string, path: Hex) => openValue(previous, concat([family, toBeHex(day, 4)]) as Hex, path);
  const p = prior("0x0c29", plan), r = prior("0x0c17", roster);
  check(p.network === block.network && p.scheduleRoot === block.scheduleRoot && p.rule === 20
    && p.value?.startsWith("0x0c290002") && dataLength(p.value) === 211
    && dataSlice(p.value, 48, 80) === block.rosterRoot && dataSlice(p.value, 179) === keccak256(weights)
    && dataLength(weights) === 9 * Number(dataSlice(p.value, 118, 122))
    && r.value?.startsWith("0x0c170001") && dataLength(r.value) === 101
    && dataSlice(r.value, 4, 36) === block.rosterRoot, "Different pair handover");
  check(splitRecoveryLinks(link).length === 1, "Expected one compact link");
  const request = { previous, selected, day, plan, roster, weights, link };
  return encode(pairRecordAbi, "publish", [request, observed, action.proposalId, action.payload, proof]);
}

/** Decode only an inspect result for this event at the host's chosen receiver and Ethereum block. */
export function decodeSetRecordInspection(eventId: Hex, result: Hex): boolean {
  const [actual, used] = decode(setRecordAbi, "inspect", result);
  check(actual === identifier(eventId), "Different SetRecord event");
  return used;
}
