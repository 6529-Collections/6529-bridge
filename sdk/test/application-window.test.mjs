import assert from "node:assert/strict";
import test from "node:test";
import { applicationWindow } from "../dist/index.js";
import { command } from "../dist/commands.js";

const cycle = 20766n;
const origin = cycle * 86400000n;
const native = origin + 91200000n;
const policy = { nativeTimeMs: native, maxBlockAgeMs: 7200000n, exportCycle: cycle, maxExportAgeMs: 98100000n };
const included = native + 6661000n;
const at = (readAtMs, time = included) => ({ inclusionSeconds: time / 1000n, readAtMs });

test("a fresh inclusion can be too old at a later read", () => {
  const r = applicationWindow(policy, at(included + 1049743n));
  assert.equal(r.firstMs, native);
  assert.equal(r.lastMs, included + 239000n);
  assert.equal(r.hasWindow, true);
  assert.equal(r.inclusion.withinWindow, true);
  assert.equal(r.inclusion.marginMs, 239000n);
  assert.equal(r.inclusion.exportAgeMs, 97861000n);
  assert.equal(r.read.withinWindow, false);
  assert.equal(r.read.marginMs, -810743n);
  assert.deepEqual(r.read.failures, ["checkpoint-age", "export-age"]);
});

test("the checkpoint and daily export use independent inclusive age limits", () => {
  const longer = { ...policy, maxExportAgeMs: 100800000n };
  for (const [p, room, reason] of [[policy, 239000n, "export-age"], [longer, 539000n, "checkpoint-age"]]) {
    const end = included + room;
    assert.equal(applicationWindow(p, at(end)).read.withinWindow, true);
    assert.equal(applicationWindow(p, at(end)).read.marginMs, 0n);
    assert.deepEqual(applicationWindow(p, at(end + 1n)).read.failures, [reason]);
  }
});

test("actions start inclusively and end exclusively, including millisecond boundaries", () => {
  const p = { ...policy, validFromMs: included + 50n, validUntilMs: included + 55n };
  const r = applicationWindow(p, at(included + 50n));
  assert.equal(r.firstMs, p.validFromMs);
  assert.equal(r.lastMs, included + 54n);
  assert.deepEqual(r.inclusion.failures, ["before-window"]);
  assert.ok(r.read.withinWindow);
  assert.ok(applicationWindow(p, at(included + 54n)).read.withinWindow);
  assert.deepEqual(applicationWindow(p, at(included + 55n)).read.failures, ["window-closed"]);
  const empty = applicationWindow({ ...policy, validFromMs: included + 239001n }, at(included));
  assert.equal(empty.hasWindow, false);
  assert.equal(empty.read.withinWindow, false);
});

test("historical reads have no built-in expiry and a future checkpoint waits", () => {
  const r = applicationWindow({ nativeTimeMs: native }, at(10000000000000n, native - 1000n));
  assert.equal(r.inclusion.blockAgeMs, null);
  assert.deepEqual(r.inclusion.failures, ["before-source"]);
  assert.equal(r.lastMs, null);
  assert.equal(r.read.withinWindow, true);
  assert.equal(r.read.marginMs, null);
  assert.equal(r.read.exportAgeMs, null);
});

test("invalid chronology, malformed numbers and incomplete policies are rejected", () => {
  const now = at(included);
  for (const change of [
    { exportCycle: cycle + 2n }, { exportCycle: 0n }, { maxExportAgeMs: 0n }, { maxBlockAgeMs: 0n },
    { validFromMs: native, validUntilMs: native }, { validUntilMs: -1n }, { nativeTimeMs: 1n << 64n },
    { maxAge: 5n }, { maxExportAgeMs: undefined }, { exportCycle: undefined },
  ]) assert.throws(() => applicationWindow({ ...policy, ...change }, now));
  for (const clock of [at(included - 1n), { ...now, inclusionSeconds: included },
    { ...now, readAtMs: 1.5 }, { ...now, readAtMs: "03" }, { ...now, rpc: true }]) {
    assert.throws(() => applicationWindow(policy, clock));
  }
});

test("the offline command only compares times supplied by the host", () => {
  const file = { policy, clock: at(included + 1049743n) };
  const serialize = x => JSON.stringify(x, (_, v) => typeof v === "bigint" ? String(v) : v);
  const run = item => JSON.parse(command(["use-window", "example"], () => serialize(item)));
  const result = run(file);
  assert.equal(result.assessment, "time-only");
  assert.equal(result.inclusion.marginMs, "239000");
  assert.equal(result.read.marginMs, "-810743");
  assert.throws(() => run({ ...file, final: true }));
  assert.throws(() => command(["use-window"], () => ""));
  assert.throws(() => run({ policy, clock: {} }));
});
