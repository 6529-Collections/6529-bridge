import { AbiCoder } from "ethers/abi";
import { dataLength, dataSlice } from "ethers/utils";
import { historyAbi, STATE_FIELDS, transactionAbi } from "./abi.js";
import { view } from "./facts.js";
import { inspectRecord, type VerifiedBundle } from "./proof.js";
import { check, hex, identifier, sameBlock, uint, type FinalizedState, type Hex } from "./types.js";

export interface HistoryProof {
  readonly context: Hex;
  readonly txSectionRoot: Hex;
  readonly txCount: number;
  readonly siblings: readonly Hex[];
}

export interface TransactionProof {
  readonly height: bigint;
  readonly index: number;
  readonly id: Hex;
  readonly signaturesHash: Hex;
  readonly siblings: readonly Hex[];
}

export interface NativeTransaction {
  readonly ancestry: Hex;
  readonly header: Hex;
  readonly index: number;
  readonly id: Hex;
  readonly opening: Hex;
}

const coder = AbiCoder.defaultAbiCoder();
export const FRAME = "(bytes," + STATE_FIELDS + ",bytes,bytes,bytes[],(bytes32,bytes)[])";

/** Strict CE successor wire only. The identity witness cannot establish ancestry. */
export function decodeSuccessor(witness: Hex): HistoryProof {
  const raw = hex(witness, 167, 167 + 64 * 32);
  const n = Number(dataSlice(raw, 166, 167));
  check(raw.startsWith("0x0101") && n <= 64 && dataLength(raw) === 167 + 32 * n, "Invalid successor witness");
  const siblings = Array.from({ length: n }, (_, i) => dataSlice(raw, 167 + i * 32, 199 + i * 32) as Hex);
  return Object.freeze({
    context: dataSlice(raw, 2, 130) as Hex, txSectionRoot: dataSlice(raw, 130, 162) as Hex,
    txCount: Number(dataSlice(raw, 162, 166)), siblings: Object.freeze(siblings),
  });
}

/** The 17 data words after the State.v2 tag, taken from the checked record. */
export function stateFields(bundle: Pick<VerifiedBundle, "record">) {
  const words = "0x" + bundle.record.slice(-17 * 64);
  return coder.decode([STATE_FIELDS], words)[0] as readonly (Hex | bigint)[];
}

// NativeHistoryReader uses the current record and no application paths.
type HistoryRecord = Pick<VerifiedBundle, "record" | "block">;
function checkedFields(end: HistoryRecord) {
  sameBlock(end.block, inspectRecord(end.record));
  return stateFields(end);
}

/**
 * Test-only ReferenceBridge wire. The source must already have processed the
 * full history before the optional frame suffix. This does not compress it.
 */
export function referenceEvidence(previousRoot: Hex, bundle: VerifiedBundle, suffix: readonly unknown[] = []): Hex {
  const proof = bundle.proofs[0];
  check(proof, "Missing state opening");
  return coder.encode(["bytes32", FRAME + "[]", STATE_FIELDS, "bytes32"],
    [hex(previousRoot, 32), suffix, stateFields(bundle), dataSlice(proof.stateProof, 6, 38)]) as Hex;
}

export const history = {
  /** An included transaction may have no result. A recorded result does not imply settlement. */
  transaction(b: HistoryRecord, request: NativeTransaction) {
    const ancestry = hex(request.ancestry, 2, 167 + 64 * 32);
    const header = hex(request.header, 418, 618);
    const index = uint(request.index, 32);
    const opening = hex(request.opening, 42, 4096);
    check(header.startsWith("0x41010001") && dataSlice(header, 4, 36) === b.block.network,
      "Different transaction network or header");
    const height = BigInt(dataSlice(header, 48, 56));
    const paired = opening.startsWith("0x0103");
    check((paired || opening.startsWith("0x0102")) && index < BigInt(dataSlice(opening, 2, 6))
      && height > 0n && height <= b.block.height, "Invalid transaction position");
    const args = [checkedFields(b), ancestry, header, index, identifier(request.id), opening];
    return view("transaction", transactionAbi, "transaction", args, r => {
      const tx = r[0];
      check(tx.height === height && tx.signaturesHash === dataSlice(opening, 6, 38) && tx.hasResult === paired,
        "Different transaction returned");
      return { height, blockRoot: identifier(tx.blockRoot), signaturesHash: hex(tx.signaturesHash, 32),
        result: paired ? { code: Number(tx.code), detail: Number(tx.detail),
          feePaid: BigInt(tx.feePaid), ruUsed: BigInt(tx.ruUsed) } : null };
    }, b.block.blockRoot);
  },
  verify(b: HistoryRecord, earlier: FinalizedState, witness: Hex) {
    return view("history", historyAbi, "verify", [earlier, checkedFields(b), hex(witness, 2, 167 + 64 * 32)],
      r => Boolean(r[0]), b.block.blockRoot);
  },
  ancestry(b: HistoryRecord, earlier: FinalizedState, proof: HistoryProof) {
    return view("history", historyAbi, "ancestry", [earlier, checkedFields(b), proof], r => identifier(r[0]), b.block.blockRoot);
  },
  inclusion(b: VerifiedBundle, proof: HistoryProof, transaction: TransactionProof) {
    check(uint(transaction.height) <= b.block.height && uint(transaction.index, 32) < uint(proof.txCount, 32),
      "Position outside the committed history");
    return view("history", historyAbi, "inclusion", [stateFields(b), proof, transaction], r => BigInt(r[0]), b.block.blockRoot);
  },
};
