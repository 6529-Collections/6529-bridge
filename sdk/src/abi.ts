import { Interface, type Result } from "ethers/abi";
import { check, finalizedState, hex, type FinalizedState, type Hex } from "./types.js";

export const FINALIZED = "(bytes32 network,bytes32 blockRoot,bytes32 stateRoot,uint64 epoch,uint64 slot,"
  + "uint64 height,uint64 nativeTimeMs,uint32 rule,bytes32 scheduleRoot,bytes32 rosterRoot,"
  + "bytes32 continuation,uint32 verifierVersion)";
export const STATE_FIELDS = "(bytes32,uint32,uint64,uint64,uint64,bytes32,bytes32,bytes32,bytes32,bytes32,"
  + "bytes32,bytes32,bytes32,uint64,bytes32,bytes32,bytes32)";
export const STANDING = "(bytes32 cid,uint64 identityTDH,uint64 walletTDH,uint8 walletCount)";
export const TDH_PROOFS = "(bytes meta,bytes day," + STANDING + " standing,uint32 index,bytes32[] siblings)";
const HISTORY = "(bytes context,bytes32 txSectionRoot,uint32 txCount,bytes32[] siblings)";
const TRANSACTION = "(uint64 height,uint32 index,bytes32 id,bytes32 signaturesHash,bytes32[] siblings)";
const latest = "function latest() view returns (" + FINALIZED + ")";
const bootstrap = "function bootstrap() view returns (bytes32)";
const bridge = "function bridge() view returns (address)";

export const bridgeAbi = new Interface([
  bootstrap, latest,
  "function advance(bytes evidence) returns (" + FINALIZED + ")",
  "event Advanced(bytes32 indexed blockRoot, uint64 indexed height, bytes32 stateRoot, uint64 nativeTimeMs)",
]);
export const factsAbi = new Interface([
  bridge, bootstrap,
  "function value(bytes32,bytes,bytes) view returns (bool present,bytes record)",
  "function values(bytes32,bytes[],bytes[]) view returns (bytes[] records)",
  "function identity(bytes32,address,bytes[2]) view returns (bytes32 principal,bool bound)",
  "function rating(bytes32,bytes32,uint8,bytes32,bytes) view returns (int128 score,uint64 raters,bool present)",
  "function walletTdh(bytes32,address," + TDH_PROOFS + ") view returns (uint32 cycle,bytes32 ruleId,"
    + STANDING + " standing)",
  "function mainStage(bytes32,bytes) view returns (bytes32 decisionId,bool present)",
  "function outcome(bytes32,bytes32,uint64,bytes) view returns (bytes32 outcomeHash,uint64 settledHeight,"
    + "(bytes32 entryId,uint8 rank,int128 score)[] winners,bool present)",
  "function balance(bytes32,uint8,bytes32,bytes32,bytes) view returns (uint128 amount,bool present)",
  "function unit(bytes32,bytes32,uint8,uint64,bytes) view returns (address holder,uint8 status,uint16 flags,bool present)",
]);
export const historyAbi = new Interface([
  bridge, bootstrap,
  "function ancestry(" + FINALIZED + "," + STATE_FIELDS + "," + HISTORY + ") view returns (bytes32)",
  "function verify(" + FINALIZED + "," + STATE_FIELDS + ",bytes) view returns (bool)",
  "function inclusion(" + STATE_FIELDS + "," + HISTORY + "," + TRANSACTION + ") view returns (uint64)",
]);
export const earlierAbi = new Interface([
  bridge, bootstrap,
  "function value(bytes32," + STATE_FIELDS + ",bytes32,bytes,"
    + "(bytes32 observer,bytes history,bytes finality,bytes proof)) view returns "
    + "((uint64 finalizedEpoch,uint64 height,uint64 nativeTimeMs,uint32 rule,bool present,bytes record) fact)",
]);
export const packedAbi = new Interface([
  "function reader() view returns (address)",
  "function pack(bytes[],bytes[]) pure returns (bytes)",
  "function values(bytes32,bytes[],bytes) view returns (bytes[])",
]);
export const transactionAbi = new Interface([
  bridge, bootstrap,
  "function transaction(" + STATE_FIELDS + ",bytes,bytes,uint32,bytes32,bytes) view returns "
    + "((uint64 height,bytes32 blockRoot,bytes32 signaturesHash,bool hasResult,uint16 code,uint32 detail,"
    + "uint128 feePaid,uint64 ruUsed))",
]);
export const appsAbi = new Interface([
  "function mint(bytes,bytes32," + TDH_PROOFS + ") returns (uint256)",
  "function enter(bytes32,bytes[2],bytes) returns (bytes32)",
  "function advanceAndEnter(bytes,bytes32,bytes[2],bytes) returns (bytes32)",
  "function open(bytes32,bytes)",
]);

export function encode(abi: Interface, method: string, args: readonly unknown[] = []): Hex {
  return abi.encodeFunctionData(method, args) as Hex;
}

/** Reject trailing data and noncanonical integers, booleans or dynamic offsets. */
export function decode(abi: Interface, method: string, payload: unknown): Result {
  const bytes = hex(payload, 0, 4 * 1024 * 1024);
  const result = abi.decodeFunctionResult(method, bytes);
  check(abi.encodeFunctionResult(method, result) === bytes, "Noncanonical ABI result");
  return result;
}

export function decodeLatest(payload: unknown): FinalizedState {
  return finalizedState(decode(bridgeAbi, "latest", payload)[0].toObject());
}
