/** Explicit local Rule 20 / verifier 27 trial. No RPC, finality selection or submission. */
import { keccak256, sha256 } from "ethers/crypto";
import { dataSlice, toQuantity, toUtf8Bytes } from "ethers/utils";
import type { ContractPin } from "./client.js";
import {
  authorizationV27, exact, publicationV27, sameContract, setRecordDestination, setRecordKey,
  type PairRecordEvidence, type SetRecordEvidence,
} from "./set-record.js";
import { account, header, type SetRecordSnapshotPin, type SetRecordTrieVerifier } from "./set-record-snapshot.js";
import { check, hex, identifier, object, uint, type Hex } from "./types.js";

/** The host chooses both source roots, the deployment, the action and the precise destination header. */
export interface SetRecordV27Context extends Omit<SetRecordSnapshotPin, "verifierVersion"> {
  readonly verifierVersion: 27;
}

type Origin = Omit<SetRecordV27Context, "blockRoots" | "proposalId" | "payload">;

/** Host-authenticated reads at a single header. A null value requires a proof of absence. */
export interface SetRecordV27Snapshot extends Origin {
  readonly observations: readonly { readonly blockRoot: Hex; readonly commitment: Hex | null }[];
  readonly latest: Hex;
  readonly key: Hex;
  readonly stored: Hex | null;
}

const originFields = ["chainId", "verifierVersion", "header", "network", "scheduleRoot", "bootstrap",
  "archive", "receiver"];
// R20Medium checks a fixed HOST. Other V27 histories use this same runtime,
// so the host must still authenticate bootstrap, network and schedule separately.
const controller = {
  address: "0x610178da211fef7d417bc0e6fed39f05609ad788",
  runtimeHash: "0x2be26a649feb475f93f9e6099d4dc6a16452ce2b8c5a890d78715a13f65a9f37",
} as const;

function contract(value: unknown) {
  const c = exact(value, ["address", "runtimeHash"]);
  const address = identifier(c.address, 20), runtimeHash = identifier(c.runtimeHash);
  check(runtimeHash !== keccak256("0x"), "Empty V27 runtime");
  return Object.freeze({ address, runtimeHash });
}

function origin(row: Record<string, unknown>): Origin {
  const chainId = uint(row.chainId), archive = contract(row.archive), receiver = contract(row.receiver);
  const block = header(exact(row.header, ["number", "timestamp", "hash", "stateRoot"]));
  sameContract(controller, archive);
  check(chainId === setRecordDestination.chainId && uint(row.verifierVersion, 32) === 27n
    && receiver.address === setRecordDestination.to && archive.address !== receiver.address
    && block.number > 0n && block.timestamp > 0n, "Wrong V27 deployment or block");
  return {
    chainId, verifierVersion: 27, archive, receiver, bootstrap: identifier(row.bootstrap),
    network: identifier(row.network), scheduleRoot: identifier(row.scheduleRoot),
    header: Object.freeze({ hash: block.hash, stateRoot: block.stateRoot,
      number: toQuantity(block.number) as Hex, timestamp: toQuantity(block.timestamp) as Hex }),
  };
}

function context(raw: unknown) {
  const row = exact(raw, [...originFields, "proposalId", "payload", "blockRoots"]);
  const host = origin(row);
  const proposalId = identifier(row.proposalId), payload = identifier(row.payload);
  const key = setRecordKey(host.network, proposalId);
  const roots = row.blockRoots;
  check(Array.isArray(roots) && roots.length === 2, "Expected two V27 roots");
  const first = identifier(roots[0]), second = identifier(roots[1]);
  check(first !== second, "Duplicate V27 root");
  return { host, key, roots: [first, second] as const, proposalId, payload };
}

function sameHeader(expected: Origin["header"], raw: unknown) {
  const h = header(raw);
  check(h.hash === expected.hash && h.stateRoot === expected.stateRoot
    && h.number === BigInt(expected.number) && h.timestamp === BigInt(expected.timestamp),
  "Different V27 destination header");
}

function capture(host: Origin, key: Hex, roots: readonly Hex[], latest: unknown, words: readonly unknown[],
  stored: unknown, payload: Hex): SetRecordV27Snapshot {
  const observations = Object.freeze(roots.map((blockRoot, i) => Object.freeze({
    blockRoot, commitment: words[i] === null ? null : identifier(words[i]),
  })));
  check(stored === null || identifier(stored) === payload, "Different recorded payload");
  return Object.freeze({ ...host, key, observations, latest: identifier(latest), stored: stored === null ? null : payload });
}

/**
 * Verify two observations, bootstrap, network, schedule[19], latest().blockRoot and records[eventId].
 * These four direct slots apply only to the split R20Medium deployment. The host must authenticate
 * the header and contract code pins independently. The callback must verify each Ethereum trie proof.
 */
export async function readSetRecordSnapshotV27(pin: SetRecordV27Context, proof: unknown,
  verify: SetRecordTrieVerifier): Promise<SetRecordV27Snapshot> {
  check(typeof verify === "function", "Missing Ethereum trie verifier");
  const { host, key, roots, payload } = context(pin);
  const input = object(proof);
  check(Object.keys(input).every(k => ["chainId", "header", "archive", "receiver"].includes(k)),
    "Unexpected V27 proof fields");
  sameHeader(host.header, input.header);
  check(input.chainId === undefined || uint(input.chainId) === host.chainId, "Wrong destination chain");
  const archive = account(host.header.stateRoot, host.archive, input.archive, [...roots, 2, 3, 23, 28]);
  const receiver = account(host.header.stateRoot, host.receiver, input.receiver, [dataSlice(key, 2) as Hex]);
  const [earlier, later, bootstrap, network, scheduleRoot, latest] = await archive.read(verify);
  check(bootstrap === host.bootstrap && network === host.network && scheduleRoot === host.scheduleRoot,
    "Wrong V27 source configuration");
  const [stored] = await receiver.read(verify);
  return capture(host, key, roots, latest, [earlier, later], stored, payload);
}

/** Match a previously authenticated snapshot to a separately selected deployment and header. */
function match(pin: unknown, raw: unknown) {
  const wanted = context(pin);
  const { host, key, roots, payload } = wanted;
  const s = exact(raw, [...originFields, "key", "observations", "latest", "stored"]);
  const supplied = origin(s);
  sameHeader(host.header, supplied.header);
  sameContract(host.archive, supplied.archive);
  sameContract(host.receiver, supplied.receiver);
  check(supplied.bootstrap === host.bootstrap && supplied.network === host.network
    && supplied.scheduleRoot === host.scheduleRoot && hex(s.key, 34) === key, "Wrong V27 domain or record key");
  const rows = s.observations;
  check(Array.isArray(rows) && rows.length === 2, "Expected two V27 observations");
  const words = roots.map((root, i) => {
    const item = exact(rows[i], ["blockRoot", "commitment"]);
    check(identifier(item.blockRoot) === root, "Wrong V27 observation root");
    return item.commitment;
  });
  return { ...wanted, snapshot: capture(host, key, roots, s.latest, words, s.stored, payload) };
}

function read(pin: unknown, trusted: unknown, root: Hex, evidence: unknown) {
  const { host, proposalId, payload, snapshot } = match(pin, trusted);
  const blockRoot = identifier(root);
  const commitment = snapshot.observations.find(s => s.blockRoot === blockRoot)?.commitment;
  check(commitment, "V27 observation unavailable");
  const { network, scheduleRoot, verifierVersion } = host;
  const action = authorizationV27({ network, scheduleRoot, verifierVersion, blockRoot, commitment },
    evidence, proposalId, payload, BigInt(host.header.timestamp));
  return { action, used: snapshot.stored !== null, ethereumBlock: host.header.hash, verifierVersion };
}

/** Inspect authorization and historical use without exposing delivery calldata. */
export function inspectSetRecordV27(pin: SetRecordV27Context, trusted: SetRecordV27Snapshot,
  root: Hex, evidence: SetRecordEvidence) {
  const { action, used, ethereumBlock, verifierVersion } = read(pin, trusted, root, evidence);
  return Object.freeze({ eventId: action.eventId, key: action.key, blockRoot: action.blockRoot,
    record: action.record, inspectData: action.inspectData, used, ethereumBlock, verifierVersion });
}

/** Check against the host snapshot only. The receiver must enforce single use when executing. */
export function verifySetRecordV27(pin: SetRecordV27Context, trusted: SetRecordV27Snapshot,
  root: Hex, evidence: SetRecordEvidence) {
  return unused(read(pin, trusted, root, evidence));
}

function unused({ action, used, ethereumBlock, verifierVersion }: ReturnType<typeof read>) {
  check(!used, "V27 event already recorded");
  return Object.freeze({ ...action, ethereumBlock, verifierVersion, usage: "unused-at-host-block" as const,
    status: "Matches host snapshot only" as const });
}

/** CLI binds exact exported bytes to a digest obtained from a trusted host outside the proof service. */
export function verifySetRecordV27Files(raw: string, digest: Hex, pin: unknown, root: Hex, evidence: unknown) {
  check(sha256(toUtf8Bytes(raw)) === identifier(digest), "Different V27 snapshot digest");
  return unused(read(pin, JSON.parse(raw), root, evidence));
}

export interface CheckedPairV27Pin {
  readonly previous: Hex;
  readonly selected: Hex;
  readonly publisher: ContractPin;
  readonly delivery: ContractPin;
  /** Independently selected compact link, pending native verification by the contract. */
  readonly linkHash: Hex;
}

/** Candidate only. The host authenticates the two helpers and their immutable wiring separately. */
export function encodeCheckedPairRecordV27(pin: SetRecordV27Context, trusted: SetRecordV27Snapshot,
  request: CheckedPairV27Pin, evidence: PairRecordEvidence) {
  const { host, proposalId, payload, snapshot } = match(pin, trusted);
  const r = exact(request, ["previous", "selected", "publisher", "delivery", "linkHash"]);
  const previous = identifier(r.previous), selected = identifier(r.selected);
  const publisher = contract(r.publisher), delivery = contract(r.delivery);
  check(new Set([publisher.address, delivery.address, host.receiver.address, host.archive.address]).size === 4,
    "Wrong V27 publication route");
  check(snapshot.latest === previous && previous !== selected
    && snapshot.observations.find(o => o.blockRoot === selected)?.commitment === null, "Stale V27 publication");
  check(snapshot.stored === null, "V27 event already recorded");
  const fields = exact(evidence, ["observation", "stateProof", "plan", "roster", "weights", "link"]);
  const link = hex(fields.link, 96, 125000);
  check(keccak256(link) === identifier(r.linkHash), "Different V27 compact link");
  const data = publicationV27(previous, selected, host.network, host.scheduleRoot,
    { ...evidence, link }, proposalId, payload, BigInt(host.header.timestamp));
  check(data.length <= 2 + 2 * 125000, "V27 publication exceeds the trial limit");
  return Object.freeze({ to: publisher.address, value: 0n, data, ethereumBlock: host.header.hash,
    status: "Candidate only" as const });
}
