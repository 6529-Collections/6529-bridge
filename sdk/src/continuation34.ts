/** Offline 256-seat V34 lab. The host authenticates the log, deployment and both state reads. */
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
const runtime = "0xd733e8c15a9e45f0870a891398866ed84a1669eac6b526eff7bae98ed0fca97f";
const modules = "0xf26d881efd37ff7b30e6cc96824f660f770ae6227f79dba25c9a8dd10a61b5eb";
const bootstrap = "0x047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83";
const network = "0x363532392d6272696467652d6f7574626f756e642d6c61622d303032342d3031";
const schedule = "0x9460088f1cf365effafe7a4495ebdef78ff7b521e8b2590743561bc256595b9d";
const previous = "0xc7c16382a3636de60e8a113078873fc03da5a44603fc2bbaa27d5432829e1b7e";
const frontier = "0x9e25ef5685f9b96b26f0235560b4a70a3a94fd975fff058582fb67faa53766b0";
const day = 20767;
const slotTime = (slot: bigint) => 20746n * 86400000n + slot * 300000n;

interface Deployment {
  readonly chainId: bigint;
  readonly verifierVersion: 34;
  readonly controller: ContractPin;
  readonly bootstrap: Hex;
  readonly network: Hex;
  readonly frontierRoot: Hex;
}

/** Bind the independent host's approved deployment, operator and intended checkpoint. */
export interface Continuation34Pin extends Deployment {
  readonly operator: Hex;
  readonly modules: Hex;
  readonly previousRoot: Hex;
  readonly selectedRoot: Hex;
  readonly scheduleRoot: Hex;
}

export interface Continuation34Preparation {
  readonly to: Hex;
  readonly value: bigint;
  readonly data: Hex;
  readonly event: { readonly address: Hex; readonly topics: readonly Hex[]; readonly data: Hex };
}

export interface Continuation34Query {
  readonly controller: Hex;
  readonly day: number;
  readonly scope: Hex;
  readonly stop: 4;
  readonly progressData: Hex;
}

/** Values from one host-authenticated canonical Ethereum block, including progress(scope,4). */
export interface Continuation34Read extends Deployment {
  readonly ethereumBlock: Hex;
  readonly blockNumber: bigint;
  readonly publishedRoot: Hex;
  readonly supportedSlot: bigint;
  readonly authorized: Hex;
  readonly weightsHash: Hex;
  readonly scope: Hex;
  readonly stop: number;
  readonly progress: Hex;
}

function deployment(input: Deployment) {
  const controller = object(input.controller);
  check(uint(input.chainId) === 31337n && uint(input.verifierVersion, 32) === 34n
    && identifier(controller.address, 20) === host && identifier(controller.runtimeHash) === runtime
    && identifier(input.bootstrap) === bootstrap && identifier(input.network) === network, "Wrong V34 lab deployment");
}

function blockRoot(p: Result) {
  const state = keccak256(coder.encode(["bytes32", STATE_FIELDS], [id("6529.State.v2"), p[1]]));
  return keccak256(coder.encode(["bytes32", "uint16", "bytes32", "bytes32"],
    [id("6529.BlockRoot.v1"), 1, state, identifier(p[0])]));
}

const word = (n: number | bigint) => toBeHex(n, 32);
const hash = (...values: string[]) => keccak256(concat(values));

// Both ancestry paths end at the same selected TxHistory. This fixture has no skipped slots.
function ancestry(witness: Hex, oldHeight: 264 | 6024, accumulator: Hex) {
  const { context, txCount, txSectionRoot, siblings } = decodeSuccessor(witness);
  const slot = BigInt(oldHeight + 1), stamp = slotTime(slot);
  check(BigInt(dataSlice(context, 0, 8)) === slot && BigInt(dataSlice(context, 8, 16)) === stamp
    && BigInt(dataSlice(context, 16, 24)) === slot / 8n && BigInt(dataSlice(context, 24, 28)) === stamp / 86400000n
    && Number(dataSlice(context, 28, 32)) === (oldHeight === 264 ? 1 : 20)
    && dataSlice(context, 32, 64) === (oldHeight === 264 ? previous : frontier), "Wrong V34 successor");
  check(txCount || txSectionRoot === hash(id("6529.BodySection.v1"), word(0), ZERO), "Wrong empty section");
  let item = hash(id("6529.TxHistoryLeaf.v2"), word(slot), word(stamp), keccak256(context), txSectionRoot, word(txCount));
  let index: number = oldHeight, used = 0;
  for (let width = 6064; width > 1; width = Math.ceil(width / 2)) {
    if ((index ^ 1) < width) {
      const other = siblings[used++];
      check(other, "Missing V34 history sibling");
      item = index & 1 ? hash(id("6529.MerkleNode.v1"), other, item) : hash(id("6529.MerkleNode.v1"), item, other);
    }
    index >>= 1;
  }
  check(used === siblings.length && hash(id("6529.TxHistory.v2"), word(6064), item) === accumulator,
    "Wrong V34 transaction history");
}

function inspectLink(link: Result, selectedRoot: Hex, memo: Hex) {
  const [target, parent, path, current, successor, openings, suffix] = link;
  const state = target[1];
  check(blockRoot(target) === selectedRoot && state[0] === network && state[1] === 20n && state[2] === 6064n
    && state[3] === slotTime(6064n) && state[4] === 758n && state[16] === schedule, "Wrong V34 selection");
  const authorized = identifier(state[11]), accumulator = identifier(state[15]);
  ancestry(path, 6024, accumulator);
  check(current.length === 0 && successor.length === 0 && suffix.length === 7
    && (openings.length === 9 || openings.length === 13) && dataLength(openings[8]) > 0
    && parent[1][2] === 6079n, "Wrong V34 suffix or openings");
  for (let i = 0; i < suffix.length; i++) {
    const frame = suffix[i][1];
    const slot = 6080n + BigInt(i);
    check(frame[0] === network && frame[1] === 20n && frame[2] === slot && frame[3] === slotTime(slot)
      && frame[4] === 760n && frame[11] === authorized && frame[16] === schedule, "Wrong V34 frame order");
  }
  const prior = (i: number) => dataSlice(suffix[i][0], 60, 92);
  const [w] = coder.decode([workType], memo);
  check(coder.encode([workType], [w]) === memo && w[0] === blockRoot(parent) && w[0] === prior(0)
    && w[2] === 6083n && w[3] === 6083n && w[4] === 760n && w[8] === w[4] && w[5] === prior(4)
    && w[6] === prior(1), "Wrong V34 work position");
  return { authorized, accumulator };
}

// V34 hashes every retained frame separately, including its signed bytes,
// post-state, vote evidence and transaction metadata. Preserve their order.
function tailHash(selected: Result, parent: Result, opening: Hex, frames: readonly Result[]) {
  const digests = frames.map(frame => keccak256(coder.encode([FRAME], [frame])));
  return keccak256(coder.encode([pointType, pointType, "bytes", "bytes32[]"],
    [selected, parent, opening, digests])) as Hex;
}

function prepared(input: Continuation34Preparation, selectedRoot: Hex) {
  const { to, value, event } = input;
  check(identifier(to, 20) === host && uint(value) === 0n && identifier(event.address, 20) === host,
    "Wrong V34 prepare call or emitter");
  const data = hex(input.data, 68, 125000);
  const [body] = abi.decodeFunctionData("prepare", data);
  const decoded = coder.decode(envelope, body);
  const [links, rows, prior, from, through] = decoded;
  check(encode(abi, "prepare", [body]) === data && coder.encode(envelope, decoded) === body
    && links.length === 1 && dataLength(rows) === 256 * 9 && prior === "0x" && from === 0n && through === 4n,
    "Expected canonical V34 preparation through four frames");
  const payload = hex(event.data, 64, 125000);
  const [memo] = coder.decode(["bytes"], payload);
  check(coder.encode(["bytes"], [memo]) === payload, "Noncanonical V34 event");
  const { authorized, accumulator } = inspectLink(links[0], selectedRoot, memo);
  const weightsHash = keccak256(rows), linkHash = keccak256(coder.encode([linksType], [links])) as Hex;
  const [selected, parent, , , , proofs, frames] = links[0];
  const remaining = frames.slice(4);
  const tail = tailHash(selected, parent, proofs[8], remaining);
  // The original digest binds even the openings and frames omitted on resumption.
  const scope = keccak256(coder.encode(
    ["address", "bytes32", "uint32", "bytes32", "uint64", "uint32", "bytes32", "bytes32", "bytes32"],
    [host, bootstrap, 34, frontier, 6046, day, authorized, weightsHash, linkHash])) as Hex;
  const tag = keccak256(coder.encode(["bytes32", "uint8", "bytes32", "bytes32"],
    [scope, 4, keccak256(memo), tail])) as Hex;
  const topics = event.topics;
  check(Array.isArray(topics) && topics.length === 4 && identifier(topics[0]) === abi.getEvent("Prepared")!.topicHash
    && identifier(topics[1]) === scope && hex(topics[2], 32) === word(4) && identifier(topics[3]) === tag,
    "Wrong V34 Prepared event, scope or tag");
  const projected = [selected, parent, linkHash, [], [], [proofs[8]], remaining];
  const packet = coder.encode(envelope, [[projected], rows, memo, 4, frames.length]);
  return { scope, tag, linkHash, tail, authorized, weightsHash, accumulator, packet };
}

/** Reconstruct only the final three frames. Nothing here publishes, signs or establishes Ethereum finality. */
export function continuation34(pin: Continuation34Pin, input: Continuation34Preparation) {
  deployment(pin);
  const selected = identifier(pin.selectedRoot), operator = identifier(pin.operator, 20);
  check(identifier(pin.modules) === modules && identifier(pin.previousRoot) === previous
    && identifier(pin.frontierRoot) === frontier && identifier(pin.scheduleRoot) === schedule
    && selected !== previous && selected !== frontier, "Wrong V34 host pins");
  const { scope, tag, linkHash, tail, authorized, weightsHash, accumulator, packet } = prepared(input, selected);
  const query: Continuation34Query = Object.freeze({ controller: host, day, scope, stop: 4,
    progressData: encode(abi, "progress", [scope, 4]) });

  function confirm(read: Continuation34Read) {
    deployment(read);
    const ethereumBlock = identifier(read.ethereumBlock), number = uint(read.blockNumber);
    const published = identifier(read.publishedRoot), current = identifier(read.frontierRoot);
    const progress = hex(read.progress, 32);
    check(number > 0n && identifier(read.scope) === scope && uint(read.stop, 8) === 4n
      && identifier(read.authorized) === authorized && identifier(read.weightsHash) === weightsHash
      && (progress === tag || progress === ZERO), "Wrong V34 progress or roster");
    const completed = current === selected;
    check(completed ? published === selected && uint(read.supportedSlot) === 6086n
      : current === frontier && uint(read.supportedSlot) === 6046n && (published === previous || published === frontier),
      "Unknown V34 publication or changed frontier");
    return { ethereumBlock, number, published, completed, progress };
  }

  async function plan(initial: Continuation34Read,
    recheck: (query: Continuation34Query) => Continuation34Read | Promise<Continuation34Read>, path?: Hex) {
    check(typeof recheck === "function", "Missing V34 recheck");
    const first = confirm(initial);
    const last = confirm(await recheck(query));
    const sameBlock = first.ethereumBlock === last.ethereumBlock;
    check(last.number >= first.number && (last.number === first.number) === sameBlock
      && (!sameBlock || (last.published === first.published && last.progress === first.progress))
      && (!first.completed || last.completed) && (first.published === previous || last.published !== previous),
      "Regressed or conflicting V34 recheck");
    const snapshot = { ethereumBlock: last.ethereumBlock, blockNumber: last.number, publishedRoot: last.published,
      scope, tag, selected };
    if (last.completed) return Object.freeze({ ...snapshot, status: "suppressed", reason: "already-published" } as const);
    if (first.progress === ZERO || last.progress === ZERO) {
      return Object.freeze({ ...snapshot, status: "suppressed", reason: "missing-progress" } as const);
    }
    const method = last.published === frontier ? "advance" : "catchUp";
    if (method === "catchUp") {
      if (path === undefined) return Object.freeze({ ...snapshot, status: "need-ancestry" } as const);
      ancestry(path, 264, accumulator);
    }
    const data = encode(abi, method, method === "advance" ? [packet] : [packet, path]);
    check(dataLength(data) <= 125000, "V34 continuation exceeds the local input limit");
    return Object.freeze({ ...snapshot, status: "candidate", method, chainId: 31337n, from: operator,
      to: host, value: 0n, data, digest: keccak256(data) as Hex } as const);
  }

  return Object.freeze({ query, tag, linkHash, tail, plan });
}
