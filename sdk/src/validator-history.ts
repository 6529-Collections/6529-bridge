import { dataLength, dataSlice } from "ethers/utils";
import { transactionAbi } from "./abi.js";
import { decodeSuccessor, history } from "./history.js";
import { inspectRecord, type VerifiedBundle } from "./proof.js";
import {
  check, finalizedState, hex, identifier, object, sameBlock, uint, type Checkpoint, type FinalizedState, type Hex,
} from "./types.js";

interface Source {
  /** The host supplies the accepted endpoint and its activation independently of the CLI reply. */
  readonly end: Checkpoint;
  readonly activationId: Hex;
}

export interface ValidatorTransactionPin extends Source {
  readonly root: Hex;
  readonly height: bigint;
  readonly index: number;
  readonly id: Hex;
}

export interface ValidatorAncestryPin extends Source {
  readonly earlier: FinalizedState;
}

type RecordAtEnd = Pick<VerifiedBundle, "block" | "record">;

function fields(input: unknown, names: string[]) {
  const row = object(input);
  check(Object.keys(row).length === names.length && names.every(name => Object.hasOwn(row, name)),
    "Unexpected history-proof-v1 fields");
  return row;
}

function envelope(bundle: RecordAtEnd, pin: Source, input: unknown, height: bigint, root: Hex) {
  const row = fields(input, ["format", "networkId", "activationId", "scheduleRoot", "endRoot", "endEpoch",
    "endHeight", "height", "root", "ancestry", "transaction"]);
  const end = inspectRecord(bundle.record);
  sameBlock(pin.end, end);
  sameBlock(bundle.block, end);
  check(row.format === "history-proof-v1" && identifier(row.networkId) === end.network
    && identifier(row.activationId) === identifier(pin.activationId) && identifier(row.scheduleRoot) === end.scheduleRoot
    && identifier(row.endRoot) === end.blockRoot && uint(row.endEpoch) === end.epoch && uint(row.endHeight) === end.height,
  "Different history source or endpoint");
  check(uint(row.height) === height && height <= end.height && identifier(row.root) === root,
    "Different historical block");
  const ancestry = hex(row.ancestry, 2, 167 + 64 * 32);
  const advanced = height < end.height;
  if (advanced) {
    // The opening is for the successor. Its parent is the requested historical block.
    const successor = decodeSuccessor(ancestry);
    check(root !== end.blockRoot && dataSlice(successor.context, 32, 64) === root, "Wrong successor parent");
  } else {
    check(ancestry === "0x0100" && root === end.blockRoot, "Expected identity at the endpoint");
  }
  return { ancestry, advanced, transaction: row.transaction };
}

// Check only the CLI's inclusion framing. The pinned reader verifies both paths and the header commitment.
function inclusion(raw: unknown) {
  const opening = hex(raw, 42, 810);
  const count = Number(dataSlice(opening, 2, 6));
  const n = Number(dataSlice(opening, 38, 39));
  const pos = 39 + 32 * n;
  check(opening.startsWith("0x0102") && count > 0 && count <= 65535 && n <= 16 && pos + 3 <= dataLength(opening),
    "Expected a transaction inclusion proof");
  const sections = Number(dataSlice(opening, pos + 1, pos + 2));
  const m = Number(dataSlice(opening, pos + 2, pos + 3));
  check(Number(dataSlice(opening, pos, pos + 1)) < sections && m <= 8 && pos + 3 + 32 * m === dataLength(opening),
    "Invalid transaction section framing");
  return opening;
}

/** Prepare existing reader calls. The CLI reply cannot authenticate the endpoint or establish execution. */
export const validatorHistory = Object.freeze({
  transaction(bundle: RecordAtEnd, pin: ValidatorTransactionPin, input: unknown) {
    const height = uint(pin.height), root = identifier(pin.root);
    const { ancestry, transaction } = envelope(bundle, pin, input, height, root);
    const tx = fields(transaction, ["index", "id", "header", "proof"]);
    const id = identifier(pin.id), index = Number(uint(pin.index, 32));
    check(identifier(tx.id) === id && Number(uint(tx.index, 32)) === index, "Different transaction");
    const header = hex(tx.header, 418, 618);
    check(BigInt(dataSlice(header, 48, 56)) === height && dataSlice(header, 316, 318) === "0x0001"
      && dataLength(header) === 418 + 25 * Number(dataSlice(header, 318, 322)), "Different transaction header");
    const opening = inclusion(tx.proof);
    const query = history.transaction(bundle, { ancestry, header, index, id, opening });
    const expected = transactionAbi.encodeFunctionResult("transaction",
      [[height, root, dataSlice(opening, 6, 38), false, 0, 0, 0, 0]]);
    return Object.freeze({ ...query, decode(output: unknown) {
      check(hex(output, 256) === expected, "Different inclusion reply");
      return { ...query.decode(output), result: null };
    } });
  },

  /** True means a strict successor, false means exactly the same height and root. */
  ancestry(bundle: RecordAtEnd, pin: ValidatorAncestryPin, input: unknown) {
    const earlier = finalizedState(pin.earlier);
    check(earlier.network === pin.end.network, "Different ancestor network");
    const { ancestry, advanced, transaction } = envelope(bundle, pin, input, earlier.height, earlier.blockRoot);
    check(transaction === null, "Expected an ancestry-only reply");
    if (!advanced) sameBlock(earlier, pin.end);
    const query = history.verify(bundle, earlier, ancestry);
    return Object.freeze({ ...query, decode(output: unknown) {
      check(query.decode(output) === advanced, "Different ancestry result");
      return advanced;
    } });
  },
});
