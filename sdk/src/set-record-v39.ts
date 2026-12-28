/** Fixed local V39 experiment. No provider, signing or assumption of Ethereum finality. */
import { AbiCoder, Interface, type Result } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { concat, decodeRlp, encodeRlp, toBeHex } from "ethers/utils";
import { bridgeAbi, encode } from "./abi.js";
import type { ContractPin } from "./client.js";
import { verifyValue } from "./proof.js";
import {
  SET_RECORD_OBSERVATION, encodeSetRecord, exact, setRecordAbi, setRecordDestination, type SetRecordEvidence,
} from "./set-record.js";
import { account, header, type SetRecordSnapshotPin, type SetRecordTrieVerifier } from "./set-record-snapshot.js";
import { check, finalizedState, hex, identifier, object, uint, type Hex } from "./types.js";

/** Authenticate this header separately from all supplied account and source proofs. */
export interface SetRecordV39Pin {
  readonly chainId: bigint;
  readonly verifierVersion: 39;
  readonly header: SetRecordSnapshotPin["header"];
}

export interface SetRecordV39Snapshot {
  readonly header: ReturnType<typeof header>;
  readonly parentHash: Hex;
  readonly latest: Hex;
  readonly slot: bigint;
  readonly stored: Hex | null;
  /** True only when the optional forwarder's exact deployed code was proved at this header. */
  readonly forwarderVerified: boolean;
}

export interface SetRecordV39Policy {
  readonly atomicTarget: "receiver" | "forwarder";
  /** Host time, maximum destination snapshot age and latest expected inclusion, all in seconds. */
  readonly now: bigint;
  readonly maxAge: bigint;
  readonly includeBy: bigint;
}

const coder = AbiCoder.defaultAbiCoder();
const receiverAbi = new Interface([
  "function advanceAndConsume(bytes," + SET_RECORD_OBSERVATION + ",bytes32,bytes32,bytes) returns (bytes32)",
]);
const archive = {
  address: "0x0dcd1bf9a1b36ce34237eeafef220932846bcd82",
  runtimeHash: "0xd733e8c15a9e45f0870a891398866ed84a1669eac6b526eff7bae98ed0fca97f",
} as const;
const receiver = {
  address: setRecordDestination.to,
  runtimeHash: "0xa4ca6d910f7eb45ff8e001064bab0a98421e436db49ce8c3669e18e9b198e4dc",
} as const;
const forwarder = {
  address: "0x95bd8d42f30351685e96c62eddc0d0613bf9a87a",
  runtimeHash: "0xa0c6d3ec7b339dd0096790c22bbf4fa958726700b6c179acc914c36e67a9b817",
} as const;
const network = "0x363532392d6272696467652d6f7574626f756e642d6c61622d303032342d3031";
const bootstrap = "0x425fef9821de7683c09be22acdb0483f43a83a29eeb16c3ddf32984aa45dd90a";
const schedule = "0x9460088f1cf365effafe7a4495ebdef78ff7b521e8b2590743561bc256595b9d";
const roots = [{
  slot: 5776n, block: "0x51d97ac3d3d2a28a966b4925c9c0d9f5a01ee5579c70ad5f185d80778265b17a",
  commitment: "0x53c5024c78fc8f46a823bc1dca0141327ea7fea3630bbebfcbad86e813f7d46c",
}, {
  slot: 5800n, block: "0xd1a1ed60af2339bb8eae902ebd8f08abded0d8703b8b37acdabc45a2adadce31",
  commitment: "0xc507279d9d9677649351ced59da9370082c33faefa41eec025444b3929bcd7ab",
}] as const;
const signed = encodeSetRecord(network, "0xfc25ce2bd821c5998b47bffe8edf5d5d69666a1d8a01c3570514db20fb817a5f",
  ("0x" + "01".repeat(32)) as Hex, 1794185400000n, 1794185460123n, 1794444600107n);
const epochTime = (slot: bigint) => 20746n * 86400000n + slot * 300000n;
const snapshots = new WeakSet<SetRecordV39Snapshot>();

function destination(pin: SetRecordV39Pin, proof: Record<string, unknown>) {
  const h = header(exact(pin.header, ["number", "timestamp", "hash", "stateRoot"]));
  const p = header(exact(proof.header, ["number", "timestamp", "hash", "stateRoot"]));
  check(uint(pin.chainId) === 31337n && uint(pin.verifierVersion, 32) === 39n && h.number > 0n
    && h.timestamp > 0n && p.number === h.number && p.hash === h.hash && p.timestamp === h.timestamp
    && p.stateRoot === h.stateRoot, "Wrong V39 destination or header");
  const rlp = hex(proof.headerRlp, 1, 2048);
  const fields = decodeRlp(rlp);
  check(keccak256(rlp) === h.hash && Array.isArray(fields) && fields.length === 21
    && fields.every(f => typeof f === "string") && encodeRlp(fields) === rlp
    && fields[3] === h.stateRoot && fields[8] === toBeHex(h.number) && fields[11] === toBeHex(h.timestamp),
  "Different V39 Prague header");
  return { header: h, parentHash: identifier(fields[0]) };
}

function path(stateRoot: Hex, pin: ContractPin, proof: unknown, slots: (Hex | number)[], nonce = "0x1") {
  const row = object(proof);
  check(row.nonce === nonce && row.balance === "0x0", "Different V39 account");
  return account(stateRoot, pin, row, slots);
}

function modules(stateRoot: Hex, rows: unknown) {
  check(Array.isArray(rows) && rows.length === 13, "Missing V39 modules");
  const paths = Array.from(rows, item => {
    const m = object(item);
    return path(stateRoot, { address: identifier(m.address, 20), runtimeHash: identifier(m.codeHash) }, item, []);
  });
  check(keccak256(concat(paths.map(m => m.pin.runtimeHash)))
    === "0xefa4865b8442127f7be8c3e0c43aaf019c7a98b12345cf3f41904fd409aa365b"
    && keccak256(concat(paths.flatMap(m => [m.pin.address, m.pin.runtimeHash])))
    === "0x4ca83ebf245254b7ffcd37c1f7944a54ecd51718e08389cdd669e6c83836d1a4",
  "Different V39 module bindings");
  return paths;
}

// Slot 0 is the archive mapping. Slots 1..23 contain height, bootstrap, network and all 20 schedule roots.
// Each cursor occupies nine words, with epoch, slot, height and native time packed in the fourth word.
function position([earlier, later, ...raw]: (Hex | null)[]) {
  check(earlier === roots[0].commitment && (later === roots[1].commitment || later === null),
    "Missing or different V39 publication");
  const latest = later ? roots[1] : roots[0];
  const { slot } = latest;
  const words = raw.map(w => identifier(w));
  check(words.length === 42 && words[0] === toBeHex(slot, 32) && words[1] === bootstrap && words[2] === network
    && words[22] === schedule && keccak256(concat(words.slice(3, 23)))
    === "0x468a641ad59b15f16ac0f2dbb580eae53fff3c47312de37c4c3671e82dbb49eb",
  "Different V39 height, bootstrap or schedule");
  const accepted = words.slice(23, 32), published = words.slice(32, 41);
  const time = epochTime(slot), epoch = slot / 8n;
  const packed = (time << 192n) | (slot << 128n) | (slot << 64n) | epoch;
  check(accepted.every((v, i) => v === published[i]) && published[0] === network && published[1] === latest.block
    && published[3] === toBeHex(packed, 32) && published[4] === toBeHex(20, 32) && published[5] === schedule
    && published[8] === toBeHex(39, 32) && words[41] === toBeHex(slot + 23n, 32),
  "Different V39 frontier or support");
  const state = [network, latest.block, published[2], epoch, slot, slot, time, 20, schedule,
    published[6], published[7], 39];
  check(keccak256(coder.encode([SET_RECORD_OBSERVATION], [[state, slot + 16n, slot + 23n, published[6]]]))
    === latest.commitment, "Different V39 cursor");
  return latest;
}

/** The host supplies an established Ethereum trie verifier. A failed proof must throw. */
export async function readSetRecordSnapshotV39(pin: SetRecordV39Pin, raw: unknown, verify: SetRecordTrieVerifier):
Promise<SetRecordV39Snapshot> {
  check(typeof verify === "function", "Missing V39 Ethereum proof verifier");
  exact(pin, ["chainId", "verifierVersion", "header"]);
  const input = exact(raw, ["header", "headerRlp", "archive", "receiver", "modules", "forwarder"]);
  const block = destination(pin, input);
  const root = block.header.stateRoot;
  const slots = [...roots.map(r => r.block), ...Array.from({ length: 23 }, (_, i) => i + 1),
    ...Array.from({ length: 19 }, (_, i) => i + 27)];
  const controller = path(root, archive, input.archive, slots, "0x3");
  const application = path(root, receiver, input.receiver, [signed.eventId]);
  const guard = input.forwarder === null ? null : path(root, forwarder, input.forwarder, []);
  const helpers = modules(root, input.modules);
  const latest = position(await controller.read(verify));
  check(epochTime(latest.slot) <= block.header.timestamp * 1000n, "V39 cursor in the future");
  const [stored] = await application.read(verify);
  check(stored === null || stored === signed.payload, "Wrong V39 stored payload");
  if (guard) await guard.read(verify);
  for (const module of helpers) await module.read(verify);
  const snapshot = Object.freeze({ ...block, latest: latest.block, slot: latest.slot, stored,
    forwarderVerified: guard !== null });
  snapshots.add(snapshot);
  return snapshot;
}

function claim(snapshot: SetRecordV39Snapshot, evidence: SetRecordEvidence) {
  check(snapshots.has(snapshot), "Verify the V39 snapshot first");
  const input = exact(evidence, ["observation", "stateProof"]);
  const raw = hex(input.observation, 480);
  const observation: Result = coder.decode([SET_RECORD_OBSERVATION], raw)[0];
  const expected = roots.find(r => r.commitment === keccak256(raw));
  check(expected && coder.encode([SET_RECORD_OBSERVATION], [observation]) === raw,
    "Different V39 observation");
  const block = finalizedState(observation[0].toObject());
  const { slot } = expected;
  check(block.network === network && block.rule === 20 && block.verifierVersion === 39
    && block.scheduleRoot === schedule && block.blockRoot === expected.block
    && block.height === slot && block.slot === slot && block.epoch * 8n === slot
    && block.nativeTimeMs === epochTime(slot) && observation[1] === slot + 16n
    && observation[2] === slot + 23n && observation[3] === block.rosterRoot,
  "Different V39 native checkpoint");
  const proof = hex(input.stateProof, 546, 24000);
  check(verifyValue(block, signed.key, proof) === signed.record, "Different V39 NETWORK authorization");
  const at = snapshot.header.timestamp * 1000n;
  check(signed.issuedAtMs <= block.nativeTimeMs && block.nativeTimeMs <= at, "Future V39 claim");
  const args = [observation, signed.proposalId, signed.payload, proof];
  const published = slot <= snapshot.slot;
  const usable = signed.validFromMs <= at && at < signed.validUntilMs;
  const view = Object.freeze({ eventId: signed.eventId, key: signed.key, blockRoot: block.blockRoot,
    record: signed.record, published, used: snapshot.stored !== null, insideWindow: usable,
    ethereumBlock: snapshot.header.hash, validUntilMs: signed.validUntilMs,
    inspectData: published && usable ? encode(setRecordAbi, "inspect", args) : null });
  return { args, view };
}

/** A pending observation is a pinned candidate. Only archive membership permits immediate consumption. */
export function inspectSetRecordV39(snapshot: SetRecordV39Snapshot, evidence: SetRecordEvidence) {
  return claim(snapshot, evidence).view;
}

function current(initial: SetRecordV39Snapshot, now: SetRecordV39Snapshot, policy: SetRecordV39Policy) {
  check(initial !== now && snapshots.has(initial) && snapshots.has(now), "Verify two V39 reads");
  const a = initial.header, b = now.header;
  check((a.hash === b.hash || (a.number + 1n === b.number && now.parentHash === a.hash))
    && b.timestamp >= a.timestamp && now.slot >= initial.slot, "Recheck V39 branch or cursor");
  check(initial.stored === null && now.stored === null, "V39 event already delivered");
  const p = exact(policy, ["atomicTarget", "now", "maxAge", "includeBy"]);
  const observed = uint(p.now), horizon = uint(p.includeBy);
  check(p.atomicTarget === "receiver" || p.atomicTarget === "forwarder", "Choose a V39 atomic target");
  check(b.timestamp <= observed && observed - b.timestamp <= uint(p.maxAge), "Stale or future V39 snapshot");
  check(b.timestamp * 1000n >= signed.validFromMs && observed <= horizon
    && horizon * 1000n < signed.validUntilMs, "Outside V39 delivery window");
  return p.atomicTarget;
}

/**
 * Recheck at the same header or its authenticated immediate successor. When publication won the race,
 * emit only the direct claim. Otherwise require the exact V39 advance(bytes) input for this test.
 * The receiver and native verifier still decide whether the transaction succeeds.
 */
export function prepareSetRecordV39(initial: SetRecordV39Snapshot, recheck: SetRecordV39Snapshot,
  evidence: SetRecordEvidence, policy: SetRecordV39Policy, advanceData?: Hex) {
  const target = current(initial, recheck, policy);
  const { args, view } = claim(recheck, evidence);
  let to: Hex = receiver.address, data: Hex;
  if (view.published) {
    data = encode(setRecordAbi, "consume", args);
  } else {
    check(view.blockRoot === roots[1].block && recheck.latest === roots[0].block,
      "Unrecognized V39 update");
    if (target === "forwarder") {
      check(recheck.forwarderVerified, "Missing V39 forwarder proof");
      to = forwarder.address;
    }
    const request = hex(advanceData, 33220);
    check(keccak256(request) === "0x8baa0c1699bf7ab5857ad9ba85ab8c2c8981cb85e0b0144ec445d51c2efbbfbf",
      "Different V39 advance");
    const [link] = bridgeAbi.decodeFunctionData("advance", request);
    check(encode(bridgeAbi, "advance", [link]) === request, "Noncanonical V39 advance");
    data = encode(receiverAbi, "advanceAndConsume", [link, ...args]);
  }
  return Object.freeze({ to, data, value: 0n, eventId: signed.eventId, blockRoot: view.blockRoot,
    ethereumBlock: view.ethereumBlock, validUntilMs: signed.validUntilMs,
    method: view.published ? "consume" as const : "advanceAndConsume" as const,
    status: "Candidate at verified host snapshot" as const });
}
