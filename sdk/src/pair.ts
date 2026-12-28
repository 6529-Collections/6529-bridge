import { keccak256, sha256 } from "ethers/crypto";
import { concat, dataSlice, toBeHex, toUtf8Bytes } from "ethers/utils";
import { decodeSuccessor, stateFields, type HistoryProof } from "./history.js";
import { inspectRecord } from "./proof.js";
import { check, hex, identifier, object, uint, ZERO, type Checkpoint, type Hex } from "./types.js";

export interface ClockPair {
  readonly earlier: Hex;
  readonly current: Hex;
  /** Strict successor witness from earlier.height + 1 under current's TxHistory. */
  readonly path: Hex;
}

export interface ClockPairPin {
  /** The caller obtains these from an independently finalized local record. */
  readonly network: Hex;
  readonly blockRoot: Hex;
  readonly epoch: bigint;
  readonly slotMs: 30000 | 300000;
  /** Optional archive identity, including bytes outside the block-root commitment. */
  readonly recordSha256?: { readonly earlier: Hex; readonly current: Hex };
}

/** Host-supplied replay clock. The adapter cannot supply these observations. */
export interface ClockWindow {
  readonly nativeMs: bigint;
  readonly tipSlot: bigint;
  readonly maxLagMs: bigint;
  readonly maxSupportAgeMs: bigint;
  /** Optional application age bound for the selected record E. */
  readonly maxAgeMs?: bigint;
}

const START_DAY = 20746n;
const DAY_MS = 86400000n;
const START_MS = START_DAY * DAY_MS;
const CHAIN_1 = "0xf2da16732d8b1807cf341522824d9942be9c3d21def66ac1ee79610191c7dedf";
const tag = (name: string) => keccak256(toUtf8Bytes("6529." + name));
const word = (n: number | bigint) => toBeHex(n, 32);
const hash = (...parts: string[]) => keccak256(concat(parts));

function clockRecord(record: Hex, slotMs: bigint) {
  const block = inspectRecord(record);
  const fields = stateFields({ record });
  const day = block.slot * slotMs / DAY_MS;
  check(day < 18n && block.rule === Number(day) + 1 && block.rosterRoot !== ZERO && block.scheduleRoot !== ZERO
    && block.nativeTimeMs === START_MS + block.slot * slotMs && fields[4] === block.slot / 8n,
    "Wrong native record clock or rule");
  // In both synthetic schedules the list is fixed two hours before midnight.
  // Its height field names a slot, even if some slots had no block.
  const boundary = (day + 1n) * DAY_MS / slotMs;
  const next = fields[12];
  check((boundary - block.slot) * slotMs > 7200000n
    ? next === ZERO && fields[13] === 0n : next !== ZERO && fields[13] === boundary,
    "Wrong next roster commitment");
  return { block, next, accumulator: identifier(fields[15]) };
}

function continuity(earlier: Checkpoint, current: Checkpoint, accumulator: Hex, proof: HistoryProof, slotMs: bigint) {
  const { context, txSectionRoot, txCount, siblings } = proof;
  const stamp = BigInt(dataSlice(context, 8, 16));
  const slot = BigInt(dataSlice(context, 0, 8));
  check(dataSlice(context, 32, 64) === earlier.blockRoot, "Wrong successor parent");
  const remaining = current.height - earlier.height - 1n;
  check(stamp > earlier.nativeTimeMs && stamp === START_MS + slot * slotMs
    && (remaining === 0n ? slot === current.slot : slot + remaining <= current.slot),
    "Wrong successor time");
  check(BigInt(dataSlice(context, 16, 24)) === slot / 8n
    && BigInt(dataSlice(context, 24, 28)) === stamp / DAY_MS
    && Number(dataSlice(context, 28, 32)) === earlier.rule, "Wrong successor context");
  check(txCount || txSectionRoot === hash(tag("BodySection.v1"), word(0), ZERO), "Wrong empty transaction section");
  // A block at height i+1 occupies leaf i. Odd nodes move up with no sibling.
  let index = earlier.height;
  let item = hash(tag("TxHistoryLeaf.v2"), word(index + 1n), word(stamp), keccak256(context),
    txSectionRoot, word(txCount));
  let used = 0;
  for (let width = current.height; width > 1n; width = (width + 1n) >> 1n) {
    if ((index ^ 1n) < width) {
      const sibling = siblings[used++];
      check(sibling, "Missing history sibling");
      item = index & 1n ? hash(tag("MerkleNode.v1"), sibling, item) : hash(tag("MerkleNode.v1"), item, sibling);
    }
    index >>= 1n;
  }
  check(used === siblings.length && hash(tag("TxHistory.v2"), word(current.height), item) === accumulator,
    "Different transaction history");
  return stamp;
}

/**
 * Local continuity to a pinned C. Only C may name a block before its epoch boundary.
 * Expected T and H slots follow the calendar. This does not prove their presence.
 * The separate compact verifier must still authenticate E before any application reads it.
 */
export function verifyClockPair(pin: ClockPairPin, pair: ClockPair, window?: ClockWindow) {
  const input = object(pair);
  check(Object.keys(input).length === 3, "Expected earlier, current and path");
  const e = hex(input.earlier, 1042, 1242);
  const c = hex(input.current, 1042, 1242);
  check(pin.slotMs === 30000 || pin.slotMs === 300000, "Unsupported native clock");
  const slotMs = BigInt(pin.slotMs);
  const { block: current, next: nextC, accumulator } = clockRecord(c, slotMs);
  check(current.network !== CHAIN_1, "Synthetic network required");
  check(current.network === identifier(pin.network) && current.blockRoot === identifier(pin.blockRoot)
    && current.epoch === uint(pin.epoch), "Different pinned current record");
  if (pin.recordSha256 !== undefined) {
    check(sha256(e) === identifier(pin.recordSha256.earlier) && sha256(c) === identifier(pin.recordSha256.current),
      "Changed archived record");
  }
  const { block: earlier, next: nextE } = clockRecord(e, slotMs);
  const slotsPerDay = DAY_MS / slotMs;
  const targetSlot = earlier.slot + 16n, supportSlot = earlier.slot + 24n;
  check(earlier.network === current.network && earlier.epoch >= 2n && earlier.epoch + 1n === current.epoch
    && earlier.slot === 8n * earlier.epoch && earlier.slot / slotsPerDay === targetSlot / slotsPerDay
    && supportSlot < 18n * slotsPerDay
    && earlier.slot < current.slot && current.slot <= earlier.slot + 8n
    && earlier.height < current.height && current.height - earlier.height <= current.slot - earlier.slot
    && earlier.blockRoot !== current.blockRoot && earlier.scheduleRoot === current.scheduleRoot
    && earlier.rosterRoot === current.rosterRoot && (nextE === ZERO || nextE === nextC),
    "Expected adjacent local records");
  const proof = decodeSuccessor(pair.path);
  const successorTimeMs = continuity(earlier, current, accumulator, proof, slotMs);
  const epochMs = slotMs * 8n;
  const lagMs = current.nativeTimeMs - earlier.nativeTimeMs;
  const supportMs = earlier.nativeTimeMs + 3n * epochMs;
  let freshness = null;
  if (window !== undefined) {
    const at = uint(window.nativeMs), tip = uint(window.tipSlot);
    const limit = uint(window.maxSupportAgeMs);
    // A missed C boundary shortens the measured lag, never the required allowance.
    check(uint(window.maxLagMs) >= epochMs && limit > 0n && limit < epochMs, "Invalid replay window");
    check(tip >= supportSlot && tip <= supportSlot + 7n && START_MS + tip * slotMs <= at
      && at - supportMs <= limit, "Missing, future or stale proof support");
    if (window.maxAgeMs !== undefined) check(at - earlier.nativeTimeMs <= uint(window.maxAgeMs),
      "Earlier record too old");
    freshness = Object.freeze({ tipSlot: tip, recordAgeMs: at - earlier.nativeTimeMs, supportAgeMs: at - supportMs });
  }
  return Object.freeze({ earlier, current, proof, successorTimeMs, lagMs, targetSlot, supportSlot, supportMs, freshness });
}
