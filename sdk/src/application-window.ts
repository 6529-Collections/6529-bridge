import { check, object, uint } from "./types.js";

/** Per-use limits. Omit both maxima for a historical read. */
export type ApplicationWindow = {
  readonly nativeTimeMs: bigint;
  readonly maxBlockAgeMs?: bigint;
  readonly validFromMs?: bigint;
  readonly validUntilMs?: bigint;
} & (
  | { readonly exportCycle?: never; readonly maxExportAgeMs?: never }
  | { readonly exportCycle: bigint; readonly maxExportAgeMs: bigint }
);

export interface UseClock {
  /** The timestamp of the block that includes the publication, in seconds. */
  readonly inclusionSeconds: bigint;
  /** The actual or assumed time of use. The caller determines destination finality. */
  readonly readAtMs: bigint;
}

type TimeFailure = "before-source" | "before-window" | "checkpoint-age" | "export-age" | "window-closed";

function fields(input: unknown, allowed: readonly string[]) {
  const value = object(input);
  check(Object.keys(value).every(k => allowed.includes(k)), "Unknown application clock field");
  return value;
}

/** Time arithmetic only. The host authenticates the root, fact, timestamps and finality. */
export function applicationWindow(input: ApplicationWindow, clock: UseClock) {
  return evaluate(input, clock);
}

function evaluate(policy: unknown, reading: unknown) {
  const input = fields(policy, ["nativeTimeMs", "maxBlockAgeMs", "exportCycle", "maxExportAgeMs", "validFromMs", "validUntilMs"]);
  const clock = fields(reading, ["inclusionSeconds", "readAtMs"]);
  const inclusionMs = uint(clock.inclusionSeconds) * 1000n;
  const readMs = uint(clock.readAtMs);
  check(inclusionMs <= readMs, "Read precedes inclusion");
  const native = uint(input.nativeTimeMs);
  const start = input.validFromMs === undefined ? 0n : uint(input.validFromMs);
  const end = input.validUntilMs === undefined ? null : uint(input.validUntilMs);
  check(end === null || end > start, "Empty action interval");

  const blockLimit = input.maxBlockAgeMs === undefined ? null : uint(input.maxBlockAgeMs);
  check(blockLimit !== 0n, "Expected a positive block age limit");
  check((input.exportCycle === undefined) === (input.maxExportAgeMs === undefined), "Incomplete export policy");
  const boundary = input.exportCycle === undefined ? null : uint(input.exportCycle, 32) * 86400000n;
  const exportLimit = input.maxExportAgeMs === undefined ? null : uint(input.maxExportAgeMs);
  check(boundary === null || (boundary > 0n && boundary <= native && exportLimit !== 0n),
    "Invalid cycle, source time or export age limit");

  // Block and export age permit equality. The action deadline is exclusive.
  const deadlines = [blockLimit === null ? null : native + blockLimit,
    boundary === null || exportLimit === null ? null : boundary + exportLimit,
    end === null ? null : end - 1n];
  const lastMs = deadlines.reduce<bigint | null>((a, b) => b === null || (a !== null && a <= b) ? a : b, null);
  const firstMs = native > start ? native : start;

  function inspect(atMs: bigint) {
    const failures: TimeFailure[] = [];
    if (atMs < native) failures.push("before-source");
    if (atMs < start) failures.push("before-window");
    if (blockLimit !== null && atMs > native + blockLimit) failures.push("checkpoint-age");
    if (boundary !== null && exportLimit !== null && atMs > boundary + exportLimit) failures.push("export-age");
    if (end !== null && atMs >= end) failures.push("window-closed");
    return Object.freeze({
      atMs, withinWindow: failures.length === 0, failures: Object.freeze(failures),
      blockAgeMs: atMs < native ? null : atMs - native,
      exportAgeMs: boundary === null || atMs < boundary ? null : atMs - boundary,
      marginMs: lastMs === null ? null : lastMs - atMs,
    });
  }

  return Object.freeze({
    firstMs, lastMs, hasWindow: lastMs === null || firstMs <= lastMs,
    inclusion: inspect(inclusionMs), read: inspect(readMs),
  });
}

/** Read untrusted, offline JSON with no implicit wall clock. */
export function windowFile(input: unknown) {
  const v = fields(input, ["policy", "clock"]);
  return { assessment: "time-only", ...evaluate(v.policy, v.clock) };
}
