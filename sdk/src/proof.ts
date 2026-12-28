import { keccak256 } from "ethers/crypto";
import { concat, toBeHex, toUtf8Bytes, zeroPadValue } from "ethers/utils";
import { ZERO, check, hex, identifier, object, sameBlock } from "./types.js";
import type { Checkpoint, Hex } from "./types.js";

function tag(name: string): Hex {
  return keccak256(toUtf8Bytes("6529." + name)) as Hex;
}

function hash(...parts: string[]): Hex {
  return keccak256(concat(parts)) as Hex;
}

const STATE = tag("State.v2");
const BLOCK = tag("BlockRoot.v1");
const HEADER = tag("BlockHeaderFields.v1");
const REGISTRATION = tag("RegistrationRoot.v1");
const APPLICATION = tag("AppStateRoot.v1");
const PATH = tag("StatePath.v1");
const LEAF = tag("StateLeaf.v1");
const NODE = tag("StateNode.v1");

function word(value: bigint): Hex {
  return toBeHex(value, 32) as Hex;
}

/** Read only exact, big-endian CE fields. All lengths refer to bytes. */
class Cursor {
  private offset = 2;
  constructor(private readonly data: Hex) {}
  take(size: number): Hex {
    const end = this.offset + size * 2;
    check(end <= this.data.length, "Truncated proof");
    const field = this.data.slice(this.offset, end);
    this.offset = end;
    return ("0x" + field) as Hex;
  }
  integer(size: number): bigint { return BigInt(this.take(size)); }
  finish(): void { check(this.offset === this.data.length, "Trailing proof bytes"); }
}

/**
 * Reconstruct the block root from Record::encode. This binds the state and
 * header fields. It cannot authenticate the epoch or the proposal signature.
 */
export function inspectRecord(raw: unknown): Checkpoint {
  const input = new Cursor(hex(raw, 1042, 1242));
  const epoch = input.integer(8);
  const nativeTimeMs = input.integer(8);
  const blockRoot = identifier(input.take(32));
  check(input.take(4) === "0x41010001", "Unsupported header version");
  const network = identifier(input.take(32));
  const rule = Number(input.integer(4));
  const slot = input.integer(8);
  const height = input.integer(8);
  check(epoch && nativeTimeMs && rule && height && height <= slot, "Invalid record metadata");
  const parent = input.take(32);
  const proposer = input.take(32);
  const randaoHash = hash(input.take(96));
  const stateRoot = identifier(input.take(32));
  const body = input.take(32);
  const results = input.take(32);
  const bodyLength = input.integer(4);
  const encoding = input.integer(2);
  const count = Number(input.integer(4));
  check(count <= 8, "Too many resources");
  const resources = hash(toBeHex(count, 4), input.take(count * 25));
  input.take(96); // Proposal signature is outside the block root.
  const words = input.take(576);
  input.finish();

  const fields = hash(HEADER, network, word(BigInt(rule)), word(slot), word(height), parent, proposer,
    randaoHash, body, results, word(bodyLength), word(encoding), resources);
  check(hash(words) === stateRoot && hash(BLOCK, word(1n), stateRoot, fields) === blockRoot,
    "Record commitment mismatch");
  const state = new Cursor(words);
  check(state.take(32) === STATE && state.take(32) === network && state.integer(32) === BigInt(rule)
    && state.integer(32) === height && state.integer(32) === nativeTimeMs && state.integer(32) <= epoch,
    "Inconsistent state words");
  state.take(6 * 32);
  const rosterRoot = state.take(32);
  state.take(32);
  check(state.integer(32) < 1n << 64n, "Invalid next roster slot");
  state.take(2 * 32);
  const scheduleRoot = state.take(32);
  state.finish();
  return Object.freeze({ network, blockRoot, stateRoot, epoch, slot, height, nativeTimeMs, rule,
    rosterRoot, scheduleRoot });
}

function openPath(input: Cursor, key: Hex, top: Hex): Hex | null {
  const flag = input.integer(1);
  let value: Hex | null = null;
  if (flag === 1n) {
    const length = Number(input.integer(4));
    check(length >= 4 && length <= 4096, "Unsupported value length");
    value = input.take(length);
    check(value.slice(0, 6) === key.slice(0, 6), "Wrong record family");
  } else {
    check(flag === 0n, "Invalid proof flag");
  }
  const depth = input.integer(2);
  const terminal = input.integer(1);
  const other = input.integer(1);
  check(depth <= 256n && terminal >= 1n && terminal <= 3n && (terminal === 1n) === Boolean(value)
    && other === (terminal === 3n ? 1n : 0n), "Invalid proof terminal");

  const path = hash(PATH, key);
  let node = value ? hash(LEAF, path, hash(value)) : ZERO;
  if (terminal === 3n) {
    const peer = input.take(32);
    const digest = input.take(32);
    check((peer !== ZERO || digest !== ZERO) && peer !== path
      && (BigInt(peer) ^ BigInt(path)) >> (256n - depth) === 0n, "Invalid neighboring leaf");
    node = hash(LEAF, peer, digest);
  }
  const bitmap = input.integer(32);
  let count = input.integer(4);
  check(count <= depth && BigInt.asUintN(256, bitmap << depth) === 0n, "Invalid state path bitmap");
  // Bit zero is at the root (most significant). Siblings arrive deepest first.
  for (let i = depth; i > 0n; i--) {
    const mask = 1n << (256n - i);
    let sibling = ZERO;
    if (bitmap & mask) {
      check(count-- > 0n, "Missing sibling");
      sibling = identifier(input.take(32));
    }
    node = BigInt(path) & mask ? hash(NODE, sibling, node) : hash(NODE, node, sibling);
  }
  input.finish();
  check(count === 0n && node === top, "State path mismatch");
  return value;
}

/** Authenticate a single native path when only a trusted block root is available. */
export function openValue(blockRoot: Hex, expectedKey: Hex, proof: Hex) {
  const key = hex(expectedKey, 2, 128);
  const input = new Cursor(hex(proof, 546, 24000));
  check(input.take(6) === "0x411400010001", "Unsupported StateProof encoding");
  const fields = input.take(32);
  const state = [STATE];
  for (const width of [32, 4, 8, 8, 8, 32, 32, 32, 32, 32, 32, 32, 32, 8, 32, 32, 32]) {
    state.push(zeroPadValue(input.take(width), 32) as Hex);
  }
  const stateRoot = hash(...state);
  check(hash(BLOCK, word(1n), stateRoot, fields) === identifier(blockRoot), "Wrong block commitment");
  const registration = key.startsWith("0x0c");
  check(input.integer(1) === (registration ? 2n : 1n), "Wrong proof tree");
  const entries = input.integer(8);
  const top = input.take(32);
  check(hash(registration ? REGISTRATION : APPLICATION, word(entries), top) === state[registration ? 7 : 6],
    "Wrong tree root");
  check(input.take(Number(input.integer(4))) === key, "Wrong proof key");
  return {
    value: openPath(input, key, top), stateRoot, network: state[1]!, rule: Number(state[2]),
    height: BigInt(state[3]!), nativeTimeMs: BigInt(state[4]!), stateEpoch: BigInt(state[5]!),
    rosterRoot: state[12]!, scheduleRoot: state[17]!,
  };
}

/** Only a verified absence returns null. A missing or invalid proof throws. */
export function verifyValue(block: Checkpoint, expectedKey: Hex, proof: Hex): Hex | null {
  const v = openValue(block.blockRoot, expectedKey, proof);
  check(v.stateRoot === block.stateRoot && v.network === block.network && v.rule === block.rule
    && v.height === block.height && v.nativeTimeMs === block.nativeTimeMs && v.stateEpoch <= block.epoch
    && v.rosterRoot === block.rosterRoot && v.scheduleRoot === block.scheduleRoot, "Wrong proof metadata");
  return v.value;
}

export interface ProofItem {
  readonly key: Hex;
  readonly stateProof: Hex;
  readonly member: boolean;
}

export interface ProofBundle {
  readonly version: 1;
  readonly record: Hex;
  readonly proofs: readonly ProofItem[];
}

export interface ProofRequest {
  readonly version: 1;
  readonly blockRoot: Hex;
  readonly network: Hex;
  readonly keys: readonly Hex[];
}

export type ProofSource = (request: ProofRequest) => Promise<unknown>;

export interface VerifiedPaths {
  readonly block: Checkpoint;
  readonly proofs: readonly ProofItem[];
  get(key: Hex): ProofItem & { readonly value: Hex | null };
}

export interface VerifiedBundle extends ProofBundle, VerifiedPaths {}

function uniqueKeys(keys: readonly Hex[]): Hex[] {
  check(keys.length > 0 && keys.length <= 64, "Request 1 to 64 keys");
  const normal = keys.map(key => hex(key, 2, 128));
  check(new Set(normal).size === keys.length, "Duplicate key");
  return normal;
}

export function proofRequest(network: Hex, blockRoot: Hex, keys: readonly Hex[]): ProofRequest {
  check(Array.isArray(keys) && keys.length <= 4, "Expected up to four keys per Validator read");
  return Object.freeze({ version: 1, network: identifier(network), blockRoot: identifier(blockRoot),
    keys: Object.freeze(uniqueKeys(keys)) });
}

function parseRequest(input: unknown): ProofRequest {
  const request = object(input);
  check(request.version === 1 && Array.isArray(request.keys), "Invalid request version or keys");
  return proofRequest(identifier(request.network), identifier(request.blockRoot), request.keys);
}

/** Serve an exact subset from an already verified archive, without a node or a network dependency. */
export function proofPage(bundle: VerifiedBundle, input: unknown): ProofBundle {
  const request = parseRequest(input);
  check(request.network === bundle.block.network && request.blockRoot === bundle.block.blockRoot,
    "Checkpoint unavailable");
  const proofs = request.keys.map(key => {
    const { stateProof, member } = bundle.get(key);
    return { key, stateProof, member };
  });
  return { version: 1, record: bundle.record, proofs };
}

/**
 * Arguments only. The operator chooses a local, isolated data directory and executable.
 * Validator exports its current finalized record. retrieve() checks it against the requested root.
 */
export function validatorArgs(dataDirectory: string, input: ProofRequest): string[] {
  check(typeof dataDirectory === "string" && dataDirectory.length > 0 && !dataDirectory.includes("\0")
    && !dataDirectory.startsWith("-"), "Invalid Validator data directory");
  const { keys } = parseRequest(input);
  return ["chain", "finalized-record", "--data-dir", dataDirectory, "--json",
    ...keys.flatMap(key => ["--proof-key", key])];
}

/** Verify a v1 response or a raw Validator finalized-record export against a trusted checkpoint. */
export function verifyBundle(block: Checkpoint, payload: unknown, keys?: readonly Hex[]): VerifiedBundle {
  check(payload !== null && typeof payload === "object", "Missing proof bundle");
  const { version, record, proofs } = payload as Partial<ProofBundle>;
  check(version === undefined || version === 1, "Unsupported proof version");
  const normalized = hex(record, 1042, 1242);
  const actual = inspectRecord(normalized);
  sameBlock(block, actual);
  return Object.freeze({ version: 1 as const, record: normalized, ...verifyPaths(actual, proofs, keys) });
}

/** A caller with a trusted checkpoint can supply paths without the full finalized record. */
export function verifyPaths(block: Checkpoint, proofs: unknown, keys?: readonly Hex[]): VerifiedPaths {
  const actual = Object.freeze({ ...block });
  check(actual.epoch > 0n && actual.height > 0n && actual.height <= actual.slot
    && actual.nativeTimeMs > 0n && actual.rule > 0, "Invalid checkpoint metadata");
  check(Array.isArray(proofs) && proofs.length > 0 && proofs.length <= 64, "Invalid proof count");
  const expected = uniqueKeys(keys ?? proofs.map(p => p.key));
  check(proofs.length === expected.length, "Missing proof");
  const verified = new Map<Hex, ReturnType<VerifiedBundle["get"]>>();
  const items = proofs.map((row: ProofItem, index) => {
    const key = hex(row.key, 2, 128);
    check(key === expected[index], "Unexpected proof key");
    const stateProof = hex(row.stateProof, 546, 24000);
    const value = verifyValue(actual, key, stateProof);
    check(row.member === (value !== null), "Incorrect membership flag");
    const item = Object.freeze({ key, stateProof, member: row.member });
    verified.set(key, Object.freeze({ ...item, value }));
    return item;
  });
  return Object.freeze({
    proofs: Object.freeze(items), block: actual,
    get(key: Hex) {
      const row = verified.get(hex(key, 2, 128));
      check(row, "No proof for this key");
      return row;
    },
  });
}

/** Validator reads are limited to four keys. Verify the complete set before exposing any answer. */
export async function retrieve(block: Checkpoint, keys: readonly Hex[], source: ProofSource): Promise<VerifiedBundle> {
  const expected = Object.freeze({ ...block });
  const requested = uniqueKeys(keys);
  const rows: ProofItem[] = [];
  let record: Hex | undefined;
  for (let i = 0; i < requested.length; i += 4) {
    const request = proofRequest(expected.network, expected.blockRoot, requested.slice(i, i + 4));
    const part = await source(request) as Partial<ProofBundle>;
    check(part && (part.version === undefined || part.version === 1)
      && Array.isArray(part.proofs) && part.proofs.length === request.keys.length, "Invalid proof page");
    const current = hex(part.record, 1042, 1242);
    check(!record || record === current, "Records differ across pages");
    record = current;
    rows.push(...part.proofs);
  }
  return verifyBundle(expected, { version: 1, record, proofs: rows }, requested);
}
