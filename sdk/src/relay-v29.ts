/** Offline resumption for the local split V29 verifier. Only advance can publish a root. */
import { AbiCoder, Interface, type Result } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { id } from "ethers/hash";
import { dataLength, dataSlice, toBeHex } from "ethers/utils";
import { FINALIZED, STATE_FIELDS, encode } from "./abi.js";
import type { ContractPin } from "./client.js";
import { recoveryAbi } from "./recovery.js";
import { check, hex, identifier, object, uint, type Hex } from "./types.js";

const coder = AbiCoder.defaultAbiCoder();
// Link[] has the original compact ABI. The envelope and the progress event differ.
const links = recoveryAbi.getFunction("prepare")!.inputs[1]!;
const envelope = [links, "bytes", "bytes", "uint8", "uint8"];
const point = "(uint64,bytes32)";
const ffg = "(uint8," + point + "," + point + "," + point + ",uint64,uint64,uint64)";
const base = "(" + ffg + ",bytes32,bytes32,bytes32,bytes32,bytes32,uint256[4],uint8,uint256[4][4],uint8[4])";
const work = "(bytes32,uint64,uint64,uint64,uint64,bytes32,bytes32,uint256[4],uint64,bytes,bytes,uint256[4],uint64,"
  + base + ")";
const abi = new Interface([
  "function prepare(bytes)",
  "function advance(bytes) returns (" + FINALIZED + ")",
  "event Prepared(bytes32 indexed scope,uint8 indexed stop,bytes32 indexed tag,bytes state)",
]);
const host = "0x0dcd1bf9a1b36ce34237eeafef220932846bcd82";
const runtime = "0xe22414fe6e56d8da298d0d852d50166af1096907646c7ea662c20fb46568cc54";
const bootstrap = "0x047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83";
const networkId = "0x363532392d6272696467652d6f7574626f756e642d6c61622d303032342d3031";

interface Origin {
  readonly chainId: bigint;
  readonly verifierVersion: 29;
  readonly controller: ContractPin;
  readonly bootstrap: Hex;
  readonly network: Hex;
  readonly acceptedRoot: Hex;
}

/** Independently choose both the starting state and the intended next block. */
export interface RelayV29Pins extends Origin {
  readonly selectedRoot: Hex;
  readonly scheduleRoot: Hex;
}

/** Public zero-value prepare(bytes) calldata and the single Prepared log. */
export interface RelayV29Preparation {
  readonly to: Hex;
  readonly value: bigint;
  readonly data: Hex;
  readonly event: { readonly address: Hex; readonly topics: readonly Hex[]; readonly data: Hex };
}

/** Each read is authenticated by the host against one canonical destination block. */
export interface RelayV29Progress extends Origin {
  readonly ethereumBlock: Hex;
  readonly blockNumber: bigint;
  readonly day: number;
  readonly supportedSlot: bigint;
  readonly authorized: Hex;
  readonly weightsHash: Hex;
  readonly tag: Hex;
  readonly prepared: boolean;
}

export interface RelayV29Query {
  readonly day: number;
  readonly tag: Hex;
  readonly controller: Hex;
}

const originFields = ["chainId", "verifierVersion", "controller", "bootstrap", "network", "acceptedRoot"];

function fields(raw: unknown, names: readonly string[]) {
  const value = object(raw);
  check(Object.keys(value).length === names.length && names.every(k => Object.hasOwn(value, k)),
    "Unexpected V29 fields");
  return value;
}

function origin(raw: Record<string, unknown>) {
  const controller = fields(raw.controller, ["address", "runtimeHash"]);
  check(uint(raw.chainId) === 31337n && uint(raw.verifierVersion, 32) === 29n
    && identifier(controller.address, 20) === host && identifier(controller.runtimeHash) === runtime
    && identifier(raw.bootstrap) === bootstrap && identifier(raw.network) === networkId, "Wrong V29 lab deployment");
  return { network: networkId, acceptedRoot: identifier(raw.acceptedRoot) };
}

function selection(input: unknown) {
  const row = fields(input, [...originFields, "selectedRoot", "scheduleRoot"]);
  const { network, acceptedRoot } = origin(row);
  const selectedRoot = identifier(row.selectedRoot), scheduleRoot = identifier(row.scheduleRoot);
  check(acceptedRoot !== selectedRoot, "Already accepted V29 target");
  return { network, acceptedRoot, selectedRoot, scheduleRoot };
}

function blockRoot(point: Result) {
  const state = keccak256(coder.encode(["bytes32", STATE_FIELDS], [id("6529.State.v2"), point[1]]));
  return keccak256(coder.encode(["bytes32", "uint16", "bytes32", "bytes32"],
    [id("6529.BlockRoot.v1"), 1, state, identifier(point[0])]));
}

function linkMetadata(pin: ReturnType<typeof selection>, link: Result) {
  const [selected, parent, , current, successor, , suffix] = link;
  const state = selected[1];
  const slot = uint(state[4]) * 8n, height = uint(state[2]);
  const day = 20746 + Number(slot / 288n);
  check(blockRoot(selected) === pin.selectedRoot && state[0] === pin.network && state[16] === pin.scheduleRoot
    && slot > 0n && slot + 23n < 6336n && slot % 288n <= 264n && height > 0n && height <= slot
    && state[1] === BigInt(Math.min(20, day - 20745)) && state[3] === 20746n * 86400000n + slot * 300000n,
  "Wrong V29 target or schedule");
  check(current.length === 0 && successor.length === 0 && suffix.length === 8, "Expected one installed V29 roster");
  const authorized = identifier(state[11]);
  const parentRoot = blockRoot(parent);
  const prior = (i: number) => dataSlice(suffix[i][0], 60, 92);
  check(prior(0) === parentRoot && parent[1][2] === height + 15n, "Wrong V29 parent");
  // Work is opaque to a relay except for its canonical encoding and its
  // location within this precise signed suffix. It grants no finality.
  function cursor(raw: Hex, stop: number) {
    const [w] = coder.decode([work], raw);
    const at = slot + 15n + BigInt(stop);
    check(coder.encode([work], [w]) === raw && w[0] === parentRoot
      && w[2] === height + 15n + BigInt(stop) && w[3] === at && w[4] === at / 8n && w[8] === w[4]
      && w[5] === prior(stop) && w[6] === prior(1), "Different V29 work position");
  }
  return { slot, day, authorized, cursor };
}

function preparation(pin: ReturnType<typeof selection>, raw: unknown, requested: unknown) {
  const input = fields(raw, ["to", "value", "data", "event"]);
  const event = fields(input.event, ["address", "topics", "data"]);
  check(identifier(input.to, 20) === host && uint(input.value) === 0n && identifier(event.address, 20) === host,
    "Wrong V29 call or emitter");
  const data = hex(input.data, 68, 125000);
  const [body] = abi.decodeFunctionData("prepare", data);
  const decoded = coder.decode(envelope, body);
  check(encode(abi, "prepare", [body]) === data && coder.encode(envelope, decoded) === body,
    "Noncanonical V29 preparation");
  const [list, rows, memo, from, through] = decoded;
  const start = Number(through), stop = Number(uint(requested, 8));
  check(list.length === 1 && dataLength(rows) === 256 * 9 && from < through && start < stop && stop <= 8,
    "Wrong V29 roster or cursor");
  const { day, slot, authorized, cursor } = linkMetadata(pin, list[0]);
  if (from === 0n) check(memo === "0x", "Unexpected initial V29 memo");
  else cursor(memo, Number(from));
  const topics = event.topics;
  check(Array.isArray(topics) && topics.length === 4
    && identifier(topics[0]) === abi.getEvent("Prepared")!.topicHash
    && hex(topics[2], 32) === toBeHex(start, 32), "Wrong V29 event or cursor");
  const scope = identifier(topics[1]), tag = identifier(topics[3]);
  const payload = hex(event.data, 64, 125000);
  const [state] = coder.decode(["bytes"], payload);
  check(coder.encode(["bytes"], [state]) === payload, "Noncanonical V29 event");
  cursor(state, start);
  check(keccak256(coder.encode(["bytes32", "uint8", "bytes32"], [scope, start, keccak256(state)])) === tag,
    "Wrong V29 progress tag");
  const weightsHash = keccak256(rows), linkHash = keccak256(coder.encode([links], [list]));
  const query: RelayV29Query = Object.freeze({ controller: host, day, tag });
  function confirm(value: unknown) {
    const live = fields(value, [...originFields, "ethereumBlock", "blockNumber", "day", "supportedSlot",
      "authorized", "weightsHash", "tag", "prepared"]);
    const source = origin(live);
    const supported = uint(live.supportedSlot);
    check(source.network === pin.network && source.acceptedRoot === pin.acceptedRoot && supported < slot
      && uint(live.day, 32) === BigInt(day) && identifier(live.authorized) === authorized
      && identifier(live.weightsHash) === weightsHash, "Different V29 checkpoint or roster");
    check(scope === keccak256(coder.encode(
      ["address", "bytes32", "uint32", "bytes32", "uint64", "uint32", "bytes32", "bytes32", "bytes32"],
      [host, bootstrap, 29, pin.acceptedRoot, supported, day, authorized, weightsHash, linkHash])),
    "Wrong V29 progress scope");
    check(identifier(live.tag) === tag && live.prepared === true, "Unconfirmed V29 progress");
    const number = uint(live.blockNumber);
    check(number > 0n, "Expected a V29 progress block");
    return { number, ethereumBlock: identifier(live.ethereumBlock) };
  }
  function candidate(ethereumBlock: Hex) {
    const method = stop === 8 ? "advance" as const : "prepare" as const;
    const next = coder.encode(envelope, [list, rows, state, start, stop]);
    const data = encode(abi, method, [next]);
    check(dataLength(data) <= 125000, "V29 continuation exceeds the local input limit");
    return Object.freeze({ status: "candidate" as const, chainId: 31337n, to: host, value: 0n, method,
      data, digest: keccak256(data) as Hex, scope, tag, start, stop, day, selected: pin.selectedRoot, ethereumBlock });
  }
  return { query, confirm, candidate };
}

function resume(pin: unknown, input: unknown, initial: unknown, stop: unknown) {
  const job = preparation(selection(pin), input, stop);
  const first = job.confirm(initial);
  return { query: job.query, finish(recheck: unknown) {
    const last = job.confirm(recheck);
    check(last.number >= first.number && (last.number === first.number) === (last.ethereumBlock === first.ethereumBlock),
      "Regressed or conflicting V29 recheck");
    return job.candidate(last.ethereumBlock);
  } };
}

/** The host must reauthenticate current controller state immediately before handing off the candidate. */
export async function resumeRelayV29(pin: RelayV29Pins, input: RelayV29Preparation, initial: RelayV29Progress,
  recheck: (query: RelayV29Query) => RelayV29Progress | Promise<RelayV29Progress>, stop: number) {
  check(typeof recheck === "function", "Missing V29 recheck");
  const job = resume(pin, input, initial, stop);
  return job.finish(await recheck(job.query));
}

/** The offline command replays two host reads. File contents cannot attest their own freshness. */
export function resumeRelayV29Files(pin: unknown, input: unknown, initial: unknown, recheck: () => unknown,
  stop: unknown) {
  const job = resume(pin, input, initial, stop);
  return job.finish(recheck());
}
