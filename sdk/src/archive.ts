import { concat, dataLength, dataSlice, toBeHex } from "ethers/utils";
import { earlierAbi, packedAbi } from "./abi.js";
import { view } from "./facts.js";
import { stateFields } from "./history.js";
import { openValue, type VerifiedBundle, type VerifiedPaths } from "./proof.js";
import { check, hex, identifier, type Hex } from "./types.js";

/** PackedFacts v1 retains a single block header and one top per tree. Keys travel separately. */
export function pack(bundle: VerifiedPaths, names: readonly Hex[]): Hex {
  check(names.length > 0 && names.length <= 64, "Expected 1 to 64 keys");
  const rows = names.map(key => bundle.get(key));
  check(new Set(rows.map(row => row.key)).size === rows.length, "Duplicate packed key");
  const common = dataSlice(rows[0]!.stateProof, 0, 458);
  const chunks = ["0x01", common];
  const trees = new Map<string, string>();
  for (const { key, stateProof } of rows) {
    check(dataSlice(stateProof, 0, 458) === common, "Distinct packed snapshots");
    const tree = dataSlice(stateProof, 458, 459);
    const top = dataSlice(stateProof, 459, 499);
    if (!trees.has(tree)) {
      chunks.push(top);
      trees.set(tree, top);
    }
    check(trees.get(tree) === top, "Distinct packed tree tops");
    const tail = dataSlice(stateProof, 503 + dataLength(key));
    chunks.push(toBeHex(dataLength(tail), 2), tail);
  }
  return concat(chunks) as Hex;
}

export function packedValues(bundle: VerifiedPaths, names: readonly Hex[]) {
  const { blockRoot } = bundle.block;
  const packet = pack(bundle, names);
  const expected = names.map(key => bundle.get(key).value);
  return view("packed", packedAbi, "values", [blockRoot, names, packet], r => {
    check(expected.length === r[0].length && expected.every((v, i) => (v ?? "0x") === r[0][i]),
      "Different packed values returned");
    return [...expected];
  }, blockRoot);
}

export interface Observer {
  readonly observer: Hex;
  readonly history: Hex;
  readonly finality: Hex;
}

/**
 * EarlierFacts checks the observer's ancestry on Ethereum. A native Finality record at that
 * observer must explicitly finalize the earlier block. An arbitrary ancestor cannot substitute.
 */
export function earlierValue(
  end: VerifiedBundle, earlierRoot: Hex, key: Hex, proof: Hex, via?: Observer,
) {
  const root = identifier(earlierRoot);
  const { blockRoot, network } = end.block;
  const observer = via ? identifier(via.observer) : blockRoot;
  const history = via ? hex(via.history, 2, 167 + 64 * 32) : "0x0100";
  const finality = via ? hex(via.finality, 546, 24000) : end.get("0x0c1a").stateProof;
  const seen = openValue(observer, "0x0c1a", finality);
  check(observer === blockRoot ? history === "0x0100" : history.startsWith("0x0101")
    && dataLength(history) >= 167 && seen.height < end.block.height
    && seen.nativeTimeMs < end.block.nativeTimeMs, "Invalid observer history");
  check(seen.network === network && seen.value && dataLength(seen.value) === 149
    && dataSlice(seen.value, 0, 4) === "0x0c1a0001" && dataSlice(seen.value, 93, 125) === root,
    "Observer did not finalize this block");
  const epoch = BigInt(dataSlice(seen.value, 85, 93));
  const prior = openValue(root, key, proof);
  check(epoch > 0n && epoch < seen.stateEpoch && prior.stateEpoch <= epoch && prior.network === network
    && prior.height > 0n && prior.height < seen.height && prior.nativeTimeMs > 0n
    && prior.nativeTimeMs < seen.nativeTimeMs && prior.rule >= 1 && prior.rule <= 19, "Invalid earlier block");
  const evidence = { observer, history, finality, proof };
  return view("earlier", earlierAbi, "value", [blockRoot, stateFields(end), root, key, evidence], r => {
    const f = r.fact;
    check(f.finalizedEpoch === epoch && f.height === prior.height && f.nativeTimeMs === prior.nativeTimeMs
      && Number(f.rule) === prior.rule && f.present === (prior.value !== null) && f.record === (prior.value ?? "0x"),
      "Different earlier fact returned");
    return { finalizedEpoch: epoch, height: prior.height, nativeTimeMs: prior.nativeTimeMs,
      rule: prior.rule, value: prior.value };
  }, blockRoot);
}
