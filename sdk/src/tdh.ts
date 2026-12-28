import { keccak256 } from "ethers/crypto";
import { concat, dataSlice, toBeHex, toUtf8Bytes, zeroPadValue } from "ethers/utils";
import { check, hex, identifier, object, uint, type Opening, type Hex } from "./types.js";
import type { VerifiedPaths } from "./proof.js";

const tag = (s: string) => keccak256(toUtf8Bytes("6529." + s + ".v1"));
const LEAF = tag("TdhWalletLeaf");
const NODE = tag("MerkleNode");
const ROOT = tag("TdhWalletRoot");
const CYCLE = tag("TdhCycleRoot");
// The daily TDH network ID is independent of the validator block network.
const DAILY = "0x25e6b17a932ef0ac9ee3d4931c7fa43f6a90758493f8939617d28dbfe043a070";
const word = (v: bigint | number) => toBeHex(v, 32);
const node = (left: Hex, right: Hex) => keccak256(concat([NODE, left, right])) as Hex;

export const META = "0x0001";
export const dayKey = (cycle: number) => concat(["0x0d03", toBeHex(uint(cycle, 32), 4)]) as Hex;

function standing(value: unknown): Opening["standing"] {
  const s = object(value);
  const count = Number(uint(s.walletCount, 8));
  check(count > 0, "Empty TDH group");
  return Object.freeze({ cid: hex(s.cid, 32), identityTDH: uint(s.identityTDH),
    walletTDH: uint(s.walletTDH), walletCount: count });
}

export function parseOpening(input: unknown): Opening {
  const v = object(input);
  check(Array.isArray(v.siblings) && v.siblings.length <= 32, "Invalid wallet path");
  const siblings = v.siblings.map(item => hex(item, 32));
  return Object.freeze({ standing: standing(v.standing), index: Number(uint(v.index, 32)),
    siblings: Object.freeze(siblings) });
}

function leaf(wallet: Hex, s: Opening["standing"]): Hex {
  return keccak256(concat([LEAF, zeroPadValue(wallet, 32), s.cid,
    word(s.identityTDH), word(s.walletTDH), word(s.walletCount)])) as Hex;
}

/** Generate one wallet-list opening from the complete, address-ordered native export. */
export function walletOpening(
  entries: readonly { wallet: Hex; standing: Opening["standing"] }[],
  wallet: Hex,
): Opening {
  const target = identifier(wallet, 20);
  let previous = "", index = -1;
  let nodes = entries.map((item, i) => {
    const account = identifier(item.wallet, 20);
    check(account > previous, "Wallet list is not strictly ordered");
    previous = account;
    if (account === target) index = i;
    return leaf(account, standing(item.standing));
  });
  const selected = entries[index];
  check(selected, "Wallet missing from list");
  const siblings: Hex[] = [];
  for (let at = index; nodes.length > 1; at = Math.floor(at / 2)) {
    const sibling = nodes[at % 2 ? at - 1 : at + 1];
    if (sibling) siblings.push(sibling);
    const next: Hex[] = [];
    for (let i = 0; i < nodes.length; i += 2) {
      const left = nodes[i]!, right = nodes[i + 1];
      next.push(right ? node(left, right) : left);
    }
    nodes = next;
  }
  return parseOpening({ standing: selected.standing, index, siblings });
}

export function appliedCycle(bundle: VerifiedPaths): number {
  const meta = bundle.get(META).value;
  check(meta && meta.length === 18 && meta.startsWith("0x00010001"), "Missing cycle metadata");
  const cycle = Number(BigInt(dataSlice(meta, 4)));
  check(cycle > 0, "No applied cycle");
  return cycle;
}

/** Verify the wallet list and the cycle commitment, without recomputing anyone's TDH. */
export function walletStanding(bundle: VerifiedPaths, wallet: Hex, opening: Opening) {
  check(bundle.block.rule >= 1 && bundle.block.rule <= 19, "Unsupported wallet rule");
  const cycle = appliedCycle(bundle);
  const day = bundle.get(dayKey(cycle)).value;
  check(day && day.length === 570 && day.startsWith("0x0d030001"), "Missing applied day");
  const part = (start: number, end: number) => dataSlice(day, start, end);
  check(BigInt(part(4, 12)) === BigInt(cycle) * 86400n, "Wrong day boundary");
  const widths = [8, 32, 8, 32, 8, 32, 4, 4, 8, 32, 4];
  let at = 4;
  const fields = widths.map(width => {
    const bytes = part(at, at + width);
    at += width;
    return zeroPadValue(bytes, 32);
  });
  const exportHash = keccak256(concat([CYCLE, DAILY, word(cycle), ...fields]));
  check(exportHash === dataSlice(bundle.get(META).stateProof, 194, 226), "Wrong TDH export");

  const count = Number(BigInt(part(124, 128)));
  const proof = parseOpening(opening);
  let item = leaf(identifier(wallet, 20), proof.standing);
  let index = proof.index, used = 0;
  check(index < count, "Invalid wallet index");
  for (let size = count; size > 1; size = Math.ceil(size / 2)) {
    if (index % 2 || index + 1 < size) {
      const sibling = proof.siblings[used++];
      check(sibling, "Missing wallet sibling");
      item = index % 2 ? node(sibling, item) : node(item, sibling);
    }
    index = Math.floor(index / 2);
  }
  check(used === proof.siblings.length && keccak256(concat([ROOT, word(count), item])) === part(92, 124),
    "Wrong wallet opening");
  return { cycle, ruleId: part(12, 44) as Hex, standing: proof.standing };
}

export function tdhProofs(bundle: VerifiedPaths, wallet: Hex, opening: Opening) {
  const normalized = parseOpening(opening);
  const local = walletStanding(bundle, wallet, normalized);
  return { local, proofs: { ...normalized, meta: bundle.get(META).stateProof,
    day: bundle.get(dayKey(local.cycle)).stateProof } };
}
