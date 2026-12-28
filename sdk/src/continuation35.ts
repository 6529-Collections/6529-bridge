/** Offline continuation lab. The host authenticates the log, deployment and both state reads. */
import { AbiCoder, Interface, type Result } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { id } from "ethers/hash";
import { concat, dataLength, dataSlice, toBeHex } from "ethers/utils";
import { STATE_FIELDS, encode } from "./abi.js";
import type { ContractPin } from "./client.js";
import { FRAME, decodeSuccessor } from "./history.js";
import { recoveryAbi } from "./recovery.js";
import { ZERO, check, hex, identifier, object, uint, type Hex } from "./types.js";

const coder = AbiCoder.defaultAbiCoder();
const abi = new Interface([
  "function prepare(bytes)", "function advance(bytes)", "function catchUp(bytes,bytes)",
  "function progress(bytes32,uint8) view returns (bytes32)",
  "event Prepared(bytes32 indexed scope,uint8 indexed stop,bytes32 indexed tag,bytes state)",
]);
const linksType = recoveryAbi.getFunction("prepare")!.inputs[1]!;
const envelope = [linksType, "bytes", "bytes", "uint8", "uint8"];
const pointType = "(bytes32," + STATE_FIELDS + ")";
const point = "(uint64,bytes32)";
const ffg = "(uint8," + point + "," + point + "," + point + ",uint64,uint64,uint64)";
const base = "(" + ffg + ",bytes32,bytes32,bytes32,bytes32,bytes32,uint256[4],uint8,uint256[4][4],uint8[4])";
const workType = "(bytes32,uint64,uint64,uint64,uint64,bytes32,bytes32,uint256[4],uint64,bytes,bytes,uint256[4],uint64,"
  + base + ")";
const host = "0x0dcd1bf9a1b36ce34237eeafef220932846bcd82";
const day = 20767;
const slotTime = (slot: bigint) => 20746n * 86400000n + slot * 300000n;
const shared = {
  runtime: "0xd733e8c15a9e45f0870a891398866ed84a1669eac6b526eff7bae98ed0fca97f",
  network: "0x363532392d6272696467652d6f7574626f756e642d6c61622d303032342d3031",
  schedule: "0x9460088f1cf365effafe7a4495ebdef78ff7b521e8b2590743561bc256595b9d",
  through: 6046,
} as const;
const profiles = [{
  ...shared,
  seats: 256,
  bootstrap: "0x047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83",
  earlier: {
    0: "0xc56c7a9abe73b724445a829f30e58f7b822eff4c725935998da14cae9dfc8828",
    264: "0xc7c16382a3636de60e8a113078873fc03da5a44603fc2bbaa27d5432829e1b7e",
    5736: "0xe041706d3dc122e17f624219a372953d4626641af6f5fb67bc2ba3e3414e04ef",
  },
  frontier: "0x9e25ef5685f9b96b26f0235560b4a70a3a94fd975fff058582fb67faa53766b0",
}, {
  ...shared,
  seats: 1024,
  bootstrap: "0xc6dd73af363bdee03a767c632b7cea9907741b3db889800855c0ae27c9a1c20e",
  earlier: {
    0: "0x1d4794bba12a5567e4100ba5ac45031c2b1aeb3a5f40e113e079eeaf4c94e1e1",
    264: "0x0ca11e624c9b3a1e9a0682cad51806d0d1a0986d5f823ccf313a7f6f30db446c",
    5736: "0x8e2443692fac317e3a8aca78ba13e4b2f6ed354e74828a1b80da594bf75c634b",
  },
  frontier: "0xeb4fd85c5d32b7ca7646677b02452a698d663241e54f0fcbd3537e3b43996d4f",
}] as const;
type Profile = typeof profiles[number];

const modules = {
  35: "0x7865094cb12ac2c2beddbb91b666aa128d454ebb068717c2ca397e29f8bd7b63",
  36: "0xb9c32f77ad7fecdefd057e6d2861424e59dffbc7f270be434b22d4eafa3c5fa2",
  37: "0x085319c118077284f1af70bffd88b5f0758556c97bc78e55f98b50c2a104ccfe",
  38: "0x1878f21175f2a0b814bf4f3ba458c0c04ae6209adba8462109a419209f95747c",
  39: "0xefa4865b8442127f7be8c3e0c43aaf019c7a98b12345cf3f41904fd409aa365b",
} as const;
export type ContinuationVersion = keyof typeof modules;

interface Deployment<V extends ContinuationVersion> {
  readonly chainId: bigint;
  readonly verifierVersion: V;
  readonly controller: ContractPin;
  /** Keccak of the 13 concatenated dependency code hashes, in constructor order. */
  readonly modules: Hex;
  readonly bootstrap: Hex;
  readonly network: Hex;
  readonly frontierRoot: Hex;
}

export type Continuation35Pin = ContinuationPin<35>;
export interface ContinuationPin<V extends ContinuationVersion> extends Deployment<V> {
  readonly operator: Hex;
  readonly seats: Profile["seats"];
  readonly previousHeight: 0 | 264 | 5736;
  readonly previousRoot: Hex;
  readonly selectedRoot: Hex;
  readonly scheduleRoot: Hex;
  /** The last value 8 requests completion at the actual end of the verified input. */
  readonly stops: readonly number[];
}

/** Initial input for a new proof. fullLink encodes the entire one-element Link[] array. */
export interface Continuation35Source {
  readonly fullLink: Hex;
  readonly rows: Hex;
}

export interface Continuation35Preparation {
  readonly to: Hex;
  readonly value: bigint;
  readonly data: Hex;
  readonly event: { readonly address: Hex; readonly topics: readonly Hex[]; readonly data: Hex };
}

export interface Continuation35Query {
  readonly controller: Hex;
  readonly day: number;
  readonly scope: Hex;
  readonly stop: number;
  readonly progressData: Hex;
  readonly nextStop: number;
  readonly nextProgressData?: Hex;
}

export type Continuation35Read = ContinuationRead<35>;
export interface ContinuationRead<V extends ContinuationVersion> extends Deployment<V> {
  readonly ethereumBlock: Hex;
  readonly blockNumber: bigint;
  readonly publishedRoot: Hex;
  readonly supportedSlot: bigint;
  readonly authorized: Hex;
  readonly weightsHash: Hex;
  readonly scope: Hex;
  readonly stop: number;
  readonly progress: Hex;
  /** Required when the requested step would write another progress tag. */
  readonly nextProgress?: Hex;
}

function deployment(input: Deployment<ContinuationVersion>, p: Profile, version: ContinuationVersion) {
  const controller = object(input.controller);
  // The controller's own runtime can stay unchanged across verifier versions.
  check(uint(input.chainId) === 31337n && uint(input.verifierVersion, 32) === BigInt(version)
    && identifier(controller.address, 20) === host && identifier(controller.runtimeHash) === p.runtime
    && identifier(input.modules) === modules[version] && identifier(input.bootstrap) === p.bootstrap
    && identifier(input.network) === p.network, "Wrong relay lab deployment or dependencies");
}

function policy(pin: ContinuationPin<ContinuationVersion>, version: ContinuationVersion) {
  check(typeof version === "number" && Object.hasOwn(modules, version), "Unknown verifier version");
  const p = profiles.find(x => x.seats === Number(uint(pin.seats, 32)));
  check(p, "Unsupported relay profile");
  deployment(pin, p, version);
  const selected = identifier(pin.selectedRoot), operator = identifier(pin.operator, 20);
  const height = Number(uint(pin.previousHeight));
  check(height === 0 || height === 264 || height === 5736, "Unknown relay earlier height");
  const earlier = p.earlier[height];
  check(identifier(pin.previousRoot) === earlier && identifier(pin.frontierRoot) === p.frontier
    && identifier(pin.scheduleRoot) === p.schedule && selected !== earlier && selected !== p.frontier,
    "Wrong relay deployment roots");
  check(Array.isArray(pin.stops) && pin.stops.length <= 7, "Missing relay stops");
  const stops = pin.stops.map(n => Number(uint(n, 8)));
  check(["8", "4,8", "1,3,5,8", "2,4,6,8", "1,2,3,4,5,6,8"].includes(stops.join(",")),
    "Unsupported relay stops");
  return { p, selected, operator, height, earlier, stops, version };
}

function blockRoot(p: Result) {
  const state = keccak256(coder.encode(["bytes32", STATE_FIELDS], [id("6529.State.v2"), p[1]]));
  return keccak256(coder.encode(["bytes32", "uint16", "bytes32", "bytes32"],
    [id("6529.BlockRoot.v1"), 1, state, identifier(p[0])]));
}

const word = (n: number | bigint) => toBeHex(n, 32);
const hash = (...values: string[]) => keccak256(concat(values));

// Both ancestry paths end at the same selected TxHistory. This fixture has no skipped slots.
function ancestry(witness: Hex, oldHeight: number, oldRoot: Hex, accumulator: Hex) {
  const { context, txCount, txSectionRoot, siblings } = decodeSuccessor(witness);
  const slot = BigInt(oldHeight + 1), stamp = slotTime(slot);
  check(BigInt(dataSlice(context, 0, 8)) === slot && BigInt(dataSlice(context, 8, 16)) === stamp
    && BigInt(dataSlice(context, 16, 24)) === slot / 8n && BigInt(dataSlice(context, 24, 28)) === stamp / 86400000n
    && Number(dataSlice(context, 28, 32)) === (oldHeight <= 264 ? 1 : 20)
    && dataSlice(context, 32, 64) === oldRoot, "Wrong relay successor");
  check(txCount || txSectionRoot === hash(id("6529.BodySection.v1"), word(0), ZERO), "Wrong empty section");
  let item = hash(id("6529.TxHistoryLeaf.v2"), word(slot), word(stamp), keccak256(context), txSectionRoot, word(txCount));
  let index: number = oldHeight, used = 0;
  for (let width = 6064; width > 1; width = Math.ceil(width / 2)) {
    if ((index ^ 1) < width) {
      const other = siblings[used++];
      check(other, "Missing relay history sibling");
      item = index & 1 ? hash(id("6529.MerkleNode.v1"), other, item) : hash(id("6529.MerkleNode.v1"), item, other);
    }
    index >>= 1;
  }
  check(used === siblings.length && hash(id("6529.TxHistory.v2"), word(6064), item) === accumulator,
    "Wrong relay transaction history");
}

type Input = Continuation35Source | Continuation35Preparation | readonly Continuation35Preparation[];

// Decode the original link once. Every subsequent prepare must use its exact projected bytes.
function original(source: Input, p: Profile) {
  const records: readonly Continuation35Preparation[] = Array.isArray(source) ? source
    : "fullLink" in source ? [] : [source as Continuation35Preparation];
  let data: Hex, rows: Hex;
  if ("fullLink" in source) {
    check(Object.keys(source).length === 2 && !Array.isArray(source), "Mixed relay inputs");
    data = hex(source.fullLink, 32, 125000);
    rows = hex(source.rows, p.seats * 9);
  } else {
    check(records.length > 0 && records.length < 7, "Missing relay preparation");
    const [body] = abi.decodeFunctionData("prepare", hex(records[0]!.data, 68, 125000));
    const [list, weights] = coder.decode(envelope, body);
    data = coder.encode([linksType], [list]) as Hex;
    rows = hex(weights, p.seats * 9);
  }
  const [links] = coder.decode([linksType], data);
  check(links.length === 1 && coder.encode([linksType], [links]) === data, "Expected one canonical relay link");
  return { records, rows, link: links[0] as Result, linkHash: keccak256(data) as Hex };
}

function inspect(link: Result, selected: Hex, p: Profile) {
  const [target, parent, path, current, successor, openings, suffix] = link;
  const authorized = identifier(target[1][11]), accumulator = identifier(target[1][15]);
  function checkState(state: Result, slot: bigint) {
    check(state[0] === p.network && state[1] === 20n && state[2] === slot && state[3] === slotTime(slot)
      && state[4] === slot / 8n && state[11] === authorized && state[16] === p.schedule, "Wrong relay state or order");
  }
  checkState(target[1], 6064n);
  checkState(parent[1], 6079n);
  check(blockRoot(target) === selected, "Wrong relay selection");
  ancestry(path, 6024, p.frontier, accumulator);
  const end = suffix.length as number;
  check(current.length === 0 && successor.length === 0 && end >= 2 && end <= 8
    && (openings.length === 9 || openings.length === 13) && dataLength(openings[8]) > 0,
    "Wrong relay suffix or openings");
  const prior = (i: number) => dataSlice(suffix[i][0], 60, 92);
  const parentRoot = blockRoot(parent);
  check(parentRoot === prior(0), "Wrong relay first parent");
  for (let i = 0; i < end; i++) checkState(suffix[i][1], 6080n + BigInt(i));
  function cursor(memo: Hex, stop: number) {
    const [w] = coder.decode([workType], memo);
    const slot = 6079n + BigInt(stop);
    check(coder.encode([workType], [w]) === memo && w[0] === parentRoot && w[2] === slot && w[3] === slot
      && w[4] === 760n && w[8] === w[4] && w[5] === prior(stop) && w[6] === prior(1), "Wrong relay work position");
  }
  return { authorized, accumulator, end, cursor };
}

function prepareJob(pins: ReturnType<typeof policy>, source: Input) {
  const { p, selected, stops } = pins;
  const { records, rows, link, linkHash } = original(source, p);
  const { authorized, accumulator, end, cursor } = inspect(link, selected, p);
  const boundaries = [...stops.slice(0, -1), end];
  check(records.length < boundaries.length && boundaries.every((n, i) => !i || n > boundaries[i - 1]!),
    "Relay stop past end of work");
  const [target, parent, , , , openings, frames] = link;
  const weightsHash = keccak256(rows);
  const scope = keccak256(coder.encode(
    ["address", "bytes32", "uint32", "bytes32", "uint64", "uint32", "bytes32", "bytes32", "bytes32"],
    [host, p.bootstrap, pins.version, p.frontier, p.through, day, authorized, weightsHash, linkHash])) as Hex;
  const digests = frames.map((frame: Result) => keccak256(coder.encode([FRAME], [frame])));
  let start = 0, memo: Hex = "0x", tag = ZERO;
  function packet(stop: number) {
    const projection = start === 0 ? link : [target, parent, linkHash, [], [], [openings[8]], frames.slice(start)];
    return coder.encode(envelope, [[projection], rows, memo, start, stop]) as Hex;
  }

  for (let i = 0; i < records.length; ++i) {
    const record = records[i]!, event = record.event, stop = boundaries[i]!;
    check(identifier(record.to, 20) === host && uint(record.value) === 0n && identifier(event.address, 20) === host
      && hex(record.data, 68, 125000) === encode(abi, "prepare", [packet(stop)]),
      "Wrong relay preparation or previous handoff");
    const payload = hex(event.data, 64, 125000);
    const [work] = coder.decode(["bytes"], payload);
    check(coder.encode(["bytes"], [work]) === payload, "Noncanonical relay work bytes");
    cursor(work, stop);
    const tail = keccak256(coder.encode([pointType, pointType, "bytes", "bytes32[]"],
      [target, parent, openings[8], digests.slice(stop)]));
    tag = keccak256(coder.encode(["bytes32", "uint8", "bytes32", "bytes32"],
      [scope, stop, keccak256(work), tail])) as Hex;
    const topics = event.topics;
    check(Array.isArray(topics) && topics.length === 4 && identifier(topics[0]) === abi.getEvent("Prepared")!.topicHash
      && identifier(topics[1]) === scope && hex(topics[2], 32) === word(stop) && identifier(topics[3]) === tag,
      "Wrong relay Prepared event, scope or tag");
    start = stop;
    memo = work;
  }
  const stop = boundaries[records.length]!;
  const query: Continuation35Query = Object.freeze({ controller: host, day, scope, stop: start, nextStop: stop,
    progressData: encode(abi, "progress", [scope, start]),
    ...(stop === end ? {} : { nextProgressData: encode(abi, "progress", [scope, stop]) }) });
  return { query, tag, linkHash, body: packet(stop), accumulator, authorized, weightsHash, end };
}

/** Plan exactly one V35 call. The host authenticates the deployment, events and both state reads. */
export function continuation35(pin: Continuation35Pin, input: Input) {
  return planContinuation(35, pin, input);
}

/** The expected version comes from the host's independent deployment policy. */
export function planContinuation<V extends ContinuationVersion>(
  version: V, pin: ContinuationPin<NoInfer<V>>, input: Input,
) {
  const pins = policy(pin, version);
  const { p, selected, height, earlier, operator } = pins;
  const { query, tag, linkHash, body, accumulator, authorized, weightsHash, end } = prepareJob(pins, input);
  const { scope, stop: start, nextStop: stop } = query;
  const final = stop === end;

  function confirm(read: ContinuationRead<V>) {
    deployment(read, p, version);
    const ethereumBlock = identifier(read.ethereumBlock), number = uint(read.blockNumber);
    const published = identifier(read.publishedRoot), current = identifier(read.frontierRoot);
    const progress = hex(read.progress, 32);
    const next = final ? ZERO : hex(read.nextProgress, 32);
    check(number > 0n && identifier(read.scope) === scope && uint(read.stop, 8) === BigInt(start)
      && identifier(read.authorized) === authorized && identifier(read.weightsHash) === weightsHash
      && (progress === tag || progress === ZERO), "Wrong relay progress or roster");
    const completed = current === selected;
    const support = uint(read.supportedSlot);
    check(completed ? published === selected && support === 6079n + BigInt(end)
      : current === p.frontier && support === BigInt(p.through) && (published === earlier || published === p.frontier),
      "Unknown relay publication or changed frontier");
    return { ethereumBlock, number, published, completed, progress, next };
  }

  async function plan(initial: ContinuationRead<V>,
    recheck: (query: Continuation35Query) => ContinuationRead<V> | Promise<ContinuationRead<V>>, path?: Hex) {
    check(typeof recheck === "function", "Missing relay recheck");
    const first = confirm(initial);
    const last = confirm(await recheck(query));
    const sameBlock = first.ethereumBlock === last.ethereumBlock;
    check(last.number >= first.number && (last.number === first.number) === sameBlock
      && (!sameBlock || (last.published === first.published && last.progress === first.progress && last.next === first.next))
      && (!first.completed || last.completed) && (first.published === earlier || last.published !== earlier),
      "Regressed or conflicting relay recheck");
    const snapshot = { ethereumBlock: last.ethereumBlock, blockNumber: last.number, publishedRoot: last.published,
      scope, tag, selected, start, stop };
    if (last.completed) return Object.freeze({ ...snapshot, status: "suppressed", reason: "already-published" } as const);
    if (start > 0 && (first.progress === ZERO || last.progress === ZERO)) {
      return Object.freeze({ ...snapshot, status: "suppressed", reason: "missing-progress" } as const);
    }
    if (first.next !== ZERO || last.next !== ZERO) {
      return Object.freeze({ ...snapshot, status: "suppressed", reason: "already-prepared" } as const);
    }
    const method = !final ? "prepare" : last.published === p.frontier ? "advance" : "catchUp";
    if (method === "catchUp") {
      if (path === undefined) return Object.freeze({ ...snapshot, status: "need-ancestry" } as const);
      ancestry(path, height, earlier, accumulator);
    }
    const data = encode(abi, method, method === "catchUp" ? [body, path] : [body]);
    check(dataLength(data) <= 125000, "Relay call exceeds the local input limit");
    return Object.freeze({ ...snapshot, status: "candidate", method, chainId: 31337n, from: operator,
      to: host, value: 0n, data, digest: keccak256(data) as Hex } as const);
  }

  return Object.freeze({ query, tag, linkHash, plan });
}
