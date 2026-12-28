import { AbiCoder, Interface, type Result } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { concat, dataSlice, toUtf8Bytes } from "ethers/utils";
import { FINALIZED, STATE_FIELDS, decode, encode } from "./abi.js";
import type { Deployment, Snapshot } from "./client.js";
import { delivery } from "./relay.js";
import { check, finalizedState, hex, identifier, uint, ZERO } from "./types.js";
import type { Checkpoint, FinalizedState, Hex } from "./types.js";

const coder = AbiCoder.defaultAbiCoder();
const point = "(bytes32," + STATE_FIELDS + ")";
const entry = "(bytes32,bool,bool,bytes32,bytes,bytes,uint64)";
const frame = "(bytes," + STATE_FIELDS + ",bytes,bytes,bytes[],(bytes32,bytes)[])";
const linksType = "(" + point + "," + point + ",bytes," + entry + "[]," + entry + "[],bytes[]," + frame + "[])[]";
const first = 20746, last = 20763;

export const recoveryAbi = new Interface([
  "function scope() view returns (bytes32)",
  "function publishedThrough() view returns (uint32)",
  "function progress(uint32) view returns (uint64 height,bytes32 root,bytes32 roster)",
  "function installed(uint32) view returns (bytes32)",
  "function authorized(uint32) view returns (bytes32)",
  "function prepare(bytes32," + linksType + ")",
  "event Prepared(bytes32 indexed scope,uint32 indexed day,bytes32 indexed prior,bytes32 roster)",
]);

/** A hint for another operator, never a checkpoint for an application. */
export interface RecoveryDay {
  readonly day: number;
  readonly installed: Hex | null;
  readonly authorized: Hex | null;
  readonly progress: { readonly height: bigint; readonly root: Hex; readonly roster: Hex } | null;
}

export interface RecoveryStatus {
  readonly ethereumBlock: Hex;
  readonly scope: Hex;
  readonly published: FinalizedState;
  readonly publishedThrough: number;
  readonly days: readonly RecoveryDay[];
}

export interface RecoveryRoute {
  readonly origin: Hex;
  readonly destination: Hex;
  /** Use the calendar of the pinned verifier. */
  readonly slotMs: 300000 | 30000;
  /** Ordinary abi.encode(CompactLink.Link[]) before splitting into one call per step. */
  readonly links: Hex;
}

function day(value: unknown): number {
  const d = Number(uint(value, 32));
  check(d >= first && d <= last, "Day outside local recovery schedule");
  return d;
}

function hash(types: string[], args: unknown[]): Hex {
  return keccak256(coder.encode(types, args)) as Hex;
}

export function recoveryScope(chain: bigint, bridge: Hex, bootstrap: Hex, state: FinalizedState): Hex {
  check(uint(chain, 256) === 31337n, "Recovery is local only");
  return hash(["uint256", "address", "bytes32", FINALIZED],
    [chain, identifier(bridge, 20), identifier(bootstrap), finalizedState(state)]);
}

function root(value: unknown): Hex | null {
  const word = hex(value, 32);
  return word === ZERO ? null : word;
}

/** The caller pins the verifier, chain and canonical block for every read. */
export async function readRecovery(
  snapshot: Snapshot, instance: Deployment, days: readonly number[], call: (data: Hex) => Promise<unknown>,
): Promise<RecoveryStatus> {
  check(days.length > 0 && days.length <= last - first + 1, "Invalid recovery day count");
  const requested = days.map(day);
  check(new Set(requested).size === requested.length, "Duplicate recovery day");
  const published = snapshot.state;
  const expected = recoveryScope(instance.chainId, instance.bridge.address, instance.bootstrap, published);
  const read = async (name: string, ...args: number[]) =>
    decode(recoveryAbi, name, await call(encode(recoveryAbi, name, args)));
  const scope = identifier((await read("scope"))[0]);
  check(scope === expected, "Recovery scope does not match published checkpoint");
  const publishedThrough = day((await read("publishedThrough"))[0]);
  const currentDay = day(first + published.rule - 1);
  check(publishedThrough === currentDay || publishedThrough === currentDay + 1, "Different published day");
  const rows: RecoveryDay[] = [];
  for (const d of requested) {
    const [height, prior, roster] = await read("progress", d);
    const installed = root((await read("installed", d))[0]);
    const authorized = root((await read("authorized", d))[0]);
    const progress = prior === ZERO ? null : Object.freeze({
      height: uint(height), root: identifier(prior), roster: identifier(roster),
    });
    check(progress ? progress.height > published.height && d > publishedThrough : height === 0n && roster === ZERO,
      "Inconsistent preparation");
    check(!authorized || d <= publishedThrough, "Unpublished authorization");
    if (d === currentDay) check(authorized === published.rosterRoot, "Different published roster");
    const expectedRoster = authorized ?? progress?.roster;
    check(!expectedRoster || !installed || installed === expectedRoster, "Different cached roster");
    rows.push(Object.freeze({ day: d, installed, authorized, progress }));
  }
  return Object.freeze({ ethereumBlock: snapshot.ethereumBlock, published, scope, publishedThrough,
    days: Object.freeze(rows) });
}

function decodeLinks(raw: Hex): Result {
  const bytes = hex(raw, 96, 4 * 1024 * 1024);
  const count = BigInt(dataSlice(bytes, 32, 64));
  check(BigInt(dataSlice(bytes, 0, 32)) === 32n && count > 0n && count <= 18n, "Expected one to 18 compact links");
  const [links] = coder.decode([linksType], bytes);
  check(coder.encode([linksType], [links]) === bytes, "Noncanonical compact links");
  return links;
}

function single(link: readonly unknown[]): Hex {
  return coder.encode([linksType], [[link]]) as Hex;
}

export function splitRecoveryLinks(raw: Hex): readonly Hex[] {
  return Object.freeze(decodeLinks(raw).map(link => single(link)));
}

/** A preparation has no update target, reward or accepted state. */
export function prepareRecovery(scope: Hex, raw: Hex) {
  const links = decodeLinks(raw);
  check(links.length === 1 && links[0][0][1][12] !== ZERO, "Expected a single roster handover");
  const data = encode(recoveryAbi, "prepare", [identifier(scope), links]);
  return { kind: "prepare" as const, data, digest: keccak256(data) as Hex, value: 0n };
}

export function advanceRecovery(scope: Hex, raw: Hex) {
  check(decodeLinks(raw).length === 1, "Expected a single final link");
  const evidence = hex(concat([identifier(scope), raw]), 33, 4 * 1024 * 1024);
  return { kind: "advance" as const, evidence, ...delivery(evidence) };
}

function selected(link: Result, slotMs: number) {
  const [fieldsHash, state] = link[0];
  const stateRoot = hash(["bytes32", STATE_FIELDS], [keccak256(toUtf8Bytes("6529.State.v2")), state]);
  const blockRoot = hash(["bytes32", "uint16", "bytes32", "bytes32"],
    [keccak256(toUtf8Bytes("6529.BlockRoot.v1")), 1, stateRoot, identifier(fieldsHash)]);
  const slot = uint(state[4]) * 8n;
  const d = day(first + Number(slot * BigInt(slotMs) / 86400000n));
  const target: Checkpoint = Object.freeze({
    network: identifier(state[0]), blockRoot, stateRoot, epoch: uint(state[4]), slot, height: uint(state[2]),
    nativeTimeMs: uint(state[3]), rule: Number(state[1]), rosterRoot: identifier(state[11]),
    scheduleRoot: identifier(state[16]),
  });
  check(target.rule === d - first + 1 && target.height > 0n && target.height <= slot &&
    target.nativeTimeMs === BigInt(first * 86400000) + slot * BigInt(slotMs), "Different recovery calendar");
  return { day: d, target, next: root(state[12]), link };
}

/** Parse a route once. Re-read progress from the pinned instance before every action. */
export function recoveryRoute(route: RecoveryRoute) {
  const origin = identifier(route.origin), destination = identifier(route.destination);
  const slotMs = route.slotMs;
  check(slotMs === 300000 || slotMs === 30000, "Unsupported slot duration");
  const path = decodeLinks(route.links).map(link => selected(link, slotMs));
  const final = path[path.length - 1]!;
  check(final.target.blockRoot === destination && origin !== destination, "Different recovery destination");
  const requested = new Set<number>();
  for (const [i, step] of path.entries()) {
    const previous = path[i - 1];
    if (previous) {
      check(step.day === previous.day + 1 && step.target.network === previous.target.network
        && step.target.height > previous.target.height && previous.next === step.target.rosterRoot,
      "Disconnected handovers");
    }
    requested.add(step.day);
    if (step.next) requested.add(day(step.day + 1));
  }

  function next(status: RecoveryStatus) {
    const { published, publishedThrough, scope } = status;
    check(published.verifierVersion === 1 && published.network === final.target.network,
      "Different recovery verifier or network");
    if (published.blockRoot === destination) return { kind: "complete" as const };
    const index = published.blockRoot === origin ? 0 : path.findIndex(s => s.target.blockRoot === published.blockRoot) + 1;
    check(index > 0 || published.blockRoot === origin, "Published checkpoint outside route");
    const row = (d: number) => {
      const found = status.days.find(r => r.day === d);
      check(found, "Missing recovery day");
      return found;
    };
    for (const step of path.slice(index)) {
      const { day: d, target, next: roster, link } = step;
      const active = row(d);
      const current = d <= publishedThrough ? active.authorized : active.progress?.roster;
      check(current === target.rosterRoot && target.height > published.height, "Missing predecessor or roster");
      const incoming = roster ? row(d + 1) : null;
      if (step !== final && incoming?.progress) {
        const { height, root, roster: installed } = incoming.progress;
        check(height === target.height && root === target.blockRoot && installed === roster,
          "Different prepared path");
        continue;
      }
      // CompactLink requires an empty entry list on a cache hit. A cache
      // alone cannot replace either published authority or a matching step.
      const adjusted = [...link];
      if (active.installed) {
        check(active.installed === target.rosterRoot, "Different current list");
        adjusted[3] = [];
      } else check(link[3].length > 0, "Missing current list");
      if (incoming?.installed) {
        check(incoming.installed === roster, "Different successor list");
        adjusted[4] = [];
      }
      const bytes = single(adjusted);
      if (step === final) return { ...advanceRecovery(scope, bytes), from: published, target };
      check(incoming && incoming.day > publishedThrough && roster, "Missing handover");
      return { ...prepareRecovery(scope, bytes), day: incoming.day, prior: target.blockRoot, roster };
    }
    throw new Error("Missing final checkpoint");
  }
  return Object.freeze({ days: Object.freeze([...requested]), next });
}
