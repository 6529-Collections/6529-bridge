import { keccak256 } from "ethers/crypto";
import { concat, dataSlice, encodeRlp, toBeHex } from "ethers/utils";
import type { ContractPin } from "./client.js";
import { quantity } from "./receipt.js";
import {
  setRecordDestination, setRecordKey, verifySetRecord, verifySetRecordV24, type SetRecordEvidence,
} from "./set-record.js";
import { ZERO, check, hex, identifier, object, uint, type Hex } from "./types.js";

/** The host authenticates all four fields together, independently of the proof source. */
export interface SetRecordSnapshotPin {
  readonly header: { readonly number: Hex; readonly hash: Hex; readonly timestamp: Hex; readonly stateRoot: Hex };
  readonly chainId: bigint;
  readonly verifierVersion: 20 | 24;
  readonly network: Hex;
  readonly scheduleRoot: Hex;
  readonly bootstrap: Hex;
  readonly archive: ContractPin;
  readonly receiver: ContractPin;
  readonly blockRoots: readonly [Hex, Hex];
  readonly proposalId: Hex;
  readonly payload: Hex;
}

/**
 * Verify an Ethereum trie path. keyHash has already been hashed. Return the
 * raw RLP leaf value, null only for proven absence, and throw on any failure.
 */
export type SetRecordTrieVerifier = (request: {
  readonly root: Hex; readonly keyHash: Hex; readonly nodes: readonly Hex[];
}) => Hex | null | Promise<Hex | null>;

export function header(raw: unknown) {
  const h = object(raw);
  return Object.freeze({ number: quantity(h.number), hash: identifier(h.hash),
    timestamp: uint(quantity(h.timestamp)), stateRoot: identifier(h.stateRoot) });
}

function nodes(raw: unknown, root: Hex) {
  check(Array.isArray(raw) && raw.length <= 65, "Missing or oversized trie proof");
  if (root === keccak256("0x80")) {
    check(raw.length === 0 || (raw.length === 1 && raw[0] === "0x80"), "Wrong empty trie proof");
  } else check(raw.length, "Empty proof for nonempty trie");
  return Object.freeze(Array.from(raw, n => hex(n, 1, 1024)));
}

function integer(n: bigint): Hex {
  return n === 0n ? "0x" : toBeHex(n) as Hex;
}

function path(root: Hex, preimage: Hex, raw: unknown) {
  return Object.freeze({ root, keyHash: keccak256(preimage) as Hex, nodes: nodes(raw, root) });
}

// A bytes32 key addresses a mapping at slot zero. Only the V27 reader
// supplies numeric layout slots, fixed by its code, never by a proof.
function storage(root: Hex, key: Hex | number, item: unknown) {
  const row = object(item);
  const slot = (typeof key === "number" ? toBeHex(key, 32) : keccak256(concat([key, ZERO]))) as Hex;
  check(row.key === slot || quantity(row.key) === BigInt(slot), "Unexpected SetRecord storage key");
  const n = quantity(row.value);
  return { request: path(root, slot, row.proof), raw: n === 0n ? null : encodeRlp(integer(n)),
    word: n === 0n ? null : toBeHex(n, 32) as Hex };
}

export function account(stateRoot: Hex, expected: ContractPin, input: unknown, keys: readonly (Hex | number)[]) {
  const row = object(input);
  const address = identifier(row.address, 20), runtimeHash = identifier(row.codeHash);
  check(address === identifier(expected.address, 20) && runtimeHash === identifier(expected.runtimeHash)
    && runtimeHash !== keccak256("0x"), "Unexpected SetRecord deployment");
  const root = identifier(row.storageHash);
  const raw = encodeRlp([integer(uint(quantity(row.nonce))), integer(quantity(row.balance)), root, runtimeHash]);
  const request = path(stateRoot, address, row.accountProof);
  const proofs = row.storageProof;
  check(Array.isArray(proofs) && proofs.length === keys.length, "Wrong storage proof count");
  const slots = keys.map((key, i) => storage(root, key, proofs[i]));
  return {
    pin: Object.freeze({ address, runtimeHash }),
    async read(verify: SetRecordTrieVerifier) {
      check(await verify(request) === raw, "Account proof disagrees with EIP-1186 fields");
      for (const s of slots) {
        check(await verify(s.request) === s.raw, "Storage proof disagrees with EIP-1186 value");
      }
      return slots.map(s => s.word);
    },
  };
}

/**
 * Offline, local chain 31337 only. The host pins the immutable deployments,
 * source configuration and Ethereum header. No chain selection or RPC here.
 * A recorded effect persists after the authorization window has closed.
 */
export async function readSetRecordSnapshot(pin: SetRecordSnapshotPin, proof: unknown, verify: SetRecordTrieVerifier) {
  check(typeof verify === "function", "Missing Ethereum trie verifier");
  const input = object(proof), expected = header(pin.header), block = header(input.header);
  check(expected.hash === block.hash && expected.number === block.number && expected.stateRoot === block.stateRoot
    && expected.timestamp === block.timestamp, "Wrong Ethereum header");
  const chainId = uint(pin.chainId), verifierVersion = pin.verifierVersion;
  check(chainId === setRecordDestination.chainId && (input.chainId === undefined || uint(input.chainId) === chainId)
    && (verifierVersion === 20 || verifierVersion === 24),
    "Unsupported SetRecord snapshot");
  const network = identifier(pin.network), scheduleRoot = identifier(pin.scheduleRoot);
  const bootstrap = identifier(pin.bootstrap), ethereumBlock = block.hash;
  const proposalId = identifier(pin.proposalId), payload = identifier(pin.payload);
  const eventId = dataSlice(setRecordKey(network, proposalId), 2) as Hex;
  const roots = [identifier(pin.blockRoots[0]), identifier(pin.blockRoots[1])];
  check(pin.blockRoots.length === 2 && roots[0] !== roots[1], "Expected two distinct source roots");
  const archive = account(block.stateRoot, pin.archive, input.archive, roots);
  const receiver = account(block.stateRoot, pin.receiver, input.receiver, [eventId]);
  check(receiver.pin.address === setRecordDestination.to && archive.pin.address !== receiver.pin.address,
    "Wrong SetRecord destination");
  const commitments = await archive.read(verify);
  const [stored] = await receiver.read(verify);
  check(stored === null || stored === payload, "Missing or different recorded payload");
  const observations = Object.freeze(roots.map((blockRoot, i) => {
    const commitment = commitments[i];
    check(commitment !== undefined, "Missing archive storage reply");
    return Object.freeze({ blockRoot, commitment });
  }));
  const snapshot = { archive: archive.pin, receiver: receiver.pin, bootstrap, ethereumBlock };
  return Object.freeze({
    block, eventId, stored, used: stored !== null, observations,
    authorize(root: Hex, evidence: SetRecordEvidence) {
      const blockRoot = identifier(root);
      const commitment = observations.find(o => o.blockRoot === blockRoot)?.commitment;
      check(commitment, "SetRecord observation unavailable");
      const p = { network, scheduleRoot, blockRoot, commitment };
      if (verifierVersion === 20) {
        return verifySetRecord({ ...p, verifierVersion }, evidence, proposalId, payload, block.timestamp);
      }
      const context = { ...snapshot, chainId, verifierVersion, network, scheduleRoot } as const;
      return verifySetRecordV24(context, { ...p, ...snapshot, verifierVersion }, evidence,
        proposalId, payload, block.timestamp);
    },
  });
}
