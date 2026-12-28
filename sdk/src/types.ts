export type Hex = `0x${string}`;

/** Block data common to a native record and an accepted Ethereum checkpoint. */
export interface Checkpoint {
  readonly network: Hex;
  readonly blockRoot: Hex;
  readonly stateRoot: Hex;
  readonly epoch: bigint;
  readonly slot: bigint;
  readonly height: bigint;
  readonly nativeTimeMs: bigint;
  readonly rule: number;
  readonly scheduleRoot: Hex;
  readonly rosterRoot: Hex;
}

export interface FinalizedState extends Checkpoint {
  readonly continuation: Hex;
  readonly verifierVersion: number;
}

export interface Opening {
  readonly standing: {
    readonly cid: Hex;
    readonly identityTDH: bigint;
    readonly walletTDH: bigint;
    readonly walletCount: number;
  };
  readonly index: number;
  readonly siblings: readonly Hex[];
}

export const ZERO = ("0x" + "00".repeat(32)) as Hex;
export const AGGREGATE_REP = ("0x" + "ff".repeat(32)) as Hex;

export function check(test: unknown, error: string): asserts test {
  if (!test) throw new Error(error);
}

export function hex(value: unknown, min: number, max = min): Hex {
  check(typeof value === "string" && value.length >= 2 * min + 2 && value.length <= 2 * max + 2
    && value.length % 2 === 0 && /^0x[0-9a-fA-F]*$/.test(value), "Invalid hex length or characters");
  return value.toLowerCase() as Hex;
}

/** Nonzero address or commitment. Zero-valued data fields use hex() instead. */
export function identifier(value: unknown, size = 32): Hex {
  const result = hex(value, size);
  check(!/^0x0+$/.test(result), "Expected a nonzero identifier");
  return result;
}

export function uint(value: unknown, bits = 64): bigint {
  check(typeof value === "bigint" || (typeof value === "number" && Number.isSafeInteger(value))
    || (typeof value === "string" && value.length <= 78 && /^(0|[1-9]\d*)$/.test(value)),
    "Expected a whole number or canonical decimal string");
  const result = BigInt(value);
  check(result >= 0n && result < (1n << BigInt(bits)), "Unsigned integer out of range");
  return result;
}

export function object(value: unknown): Record<string, unknown> {
  check(value && typeof value === "object" && !Array.isArray(value), "Expected an object");
  return value as Record<string, unknown>;
}

export function finalizedState(value: unknown): FinalizedState {
  const v = object(value);
  const state = {
    network: identifier(v.network), blockRoot: identifier(v.blockRoot), stateRoot: identifier(v.stateRoot),
    epoch: uint(v.epoch), slot: uint(v.slot), height: uint(v.height), nativeTimeMs: uint(v.nativeTimeMs),
    rule: Number(uint(v.rule, 32)), scheduleRoot: identifier(v.scheduleRoot),
    rosterRoot: identifier(v.rosterRoot), continuation: hex(v.continuation, 32),
    verifierVersion: Number(uint(v.verifierVersion, 32)),
  };
  check(state.height <= state.slot && state.nativeTimeMs > 0n && state.rule > 0 && state.verifierVersion > 0,
    "Invalid checkpoint metadata");
  return Object.freeze(state);
}

export function sameBlock(expected: Checkpoint, actual: Checkpoint): void {
  check(expected.network === actual.network && expected.blockRoot === actual.blockRoot
    && expected.stateRoot === actual.stateRoot && expected.epoch === actual.epoch && expected.slot === actual.slot
    && expected.height === actual.height && expected.nativeTimeMs === actual.nativeTimeMs
    && expected.rule === actual.rule && expected.scheduleRoot === actual.scheduleRoot
    && expected.rosterRoot === actual.rosterRoot, "Checkpoint mismatch");
}

export function decimalJSON(value: unknown): string {
  return JSON.stringify(value, (_, item) => typeof item === "bigint" ? item.toString() : item, 2);
}
