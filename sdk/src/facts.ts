import { type Interface, type Result } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { concat, dataLength, dataSlice, fromTwos, toBeHex, toUtf8Bytes, toUtf8String, zeroPadValue } from "ethers/utils";
import { appsAbi, decode, encode, factsAbi } from "./abi.js";
import { check, identifier, hex, uint, ZERO, AGGREGATE_REP, type Hex, type Opening } from "./types.js";
import { dayKey, META, tdhProofs } from "./tdh.js";
import type { VerifiedPaths } from "./proof.js";

const raw = (...fields: string[]) => concat(fields) as Hex;

export function categoryId(name: string): Hex {
  check(/^[a-zA-Z0-9][a-zA-Z0-9&'._ ,!?()-]{0,99}$/.test(name) && !name.endsWith(" "),
    "Invalid REP category name");
  return keccak256(raw(keccak256(toUtf8Bytes("6529.RepCategory.v1")),
    keccak256(toUtf8Bytes(name.toLowerCase())))) as Hex;
}

export type Rating = { matter: "nic" } | { matter: "rep"; category: Hex };

function ratingFields(subject: Hex, rating: Rating): [Hex, number, Hex] {
  check(rating.matter === "nic" || rating.matter === "rep", "Unknown rating");
  return [identifier(subject), rating.matter === "nic" ? 2 : 1,
    rating.matter === "nic" ? ZERO : identifier(rating.category)];
}

export type Holder = { wallet: Hex } | { principal: Hex };
function holderFields(holder: Holder): [number, Hex] {
  return "wallet" in holder ? [2, zeroPadValue(identifier(holder.wallet, 20), 32) as Hex]
    : [1, identifier(holder.principal)];
}

export const keys = {
  meta: META,
  day: dayKey,
  binding: (wallet: Hex) => raw("0x0102", identifier(wallet, 20)),
  person: (principal: Hex) => raw("0x0101", identifier(principal)),
  proposal: (id: Hex) => raw("0x010b", identifier(id)),
  mainStage: "0x0f06",
  rating(subject: Hex, rating: Rating) {
    const [principal, matter, category] = ratingFields(subject, rating);
    return raw("0x070401", principal, toBeHex(matter, 1), category);
  },
  personalRating(rater: Hex, subject: Hex, rating: Rating) {
    const [principal, matter, category] = ratingFields(subject, rating);
    check(category !== AGGREGATE_REP, "A personal REP rating requires a category");
    return raw("0x0701", identifier(rater), toBeHex(matter, 1), "0x01", principal, category);
  },
  category: (id: Hex) => raw("0x0705", identifier(id)),
  balance(holder: Holder, asset: Hex) {
    const [kind, id] = holderFields(holder);
    return raw("0x0901", toBeHex(kind, 1), id, identifier(asset));
  },
  outcome: (id: Hex, atMs: bigint) => raw("0x060a", identifier(id), toBeHex(uint(atMs), 8)),
  unit: (work: Hex, classIndex: number, serial: bigint) =>
    raw("0x1711", identifier(work), toBeHex(uint(classIndex, 8), 1), toBeHex(uint(serial), 8)),
} as const;

/** The wallet record identifies a principal. activePrincipal() also checks its status. */
export function boundPrincipal(bundle: VerifiedPaths, wallet: Hex): Hex | null {
  const row = bundle.get(keys.binding(wallet)).value;
  if (row === null) return null;
  check(row.length === 150 && row.startsWith("0x01020001"), "Unsupported binding record");
  return identifier(dataSlice(row, 4, 36));
}

/** Match StateFacts.identity. An inactive or malformed person cannot stand in for an unbound wallet. */
export function activePrincipal(bundle: VerifiedPaths, wallet: Hex): Hex | null {
  check(bundle.block.rule >= 6 && bundle.block.rule <= 19, "Unsupported identity rule");
  const principal = boundPrincipal(bundle, wallet);
  if (!principal) return null;
  const binding = bundle.get(keys.binding(wallet)).value!;
  const row = bundle.get(keys.person(principal)).value;
  check(row && dataLength(row) >= 60 && dataSlice(row, 4, 6) === "0x0101", "Inactive person");
  const number = (at: number, width = 1) => Number(BigInt(dataSlice(row, at, at + width)));
  const n = number(34, 4);
  check(n <= 15 && dataLength(row) >= 60 + n && Number(dataSlice(binding, 73)) < number(50 + n)
    && number(55 + n) === 0, "Invalid person binding");
  const merged = number(56 + n, 4);
  const end = 60 + n + merged * 32;
  const version = number(2, 2);
  check(merged <= 8 && (version === 1 && dataLength(row) === end ||
    version === 2 && bundle.block.rule >= 17 && dataLength(row) === end + 1 && number(end) >= 1 && number(end) <= 3),
  "Unsupported person record");
  return principal;
}

function identityProofs(bundle: VerifiedPaths, wallet: Hex, principal: Hex | null) {
  return [bundle.get(keys.binding(wallet)).stateProof,
    principal ? bundle.get(keys.person(principal)).stateProof : "0x"];
}

/** Read a stored principal total. An absent total is distinct from a stored zero. */
export function ratingTotal(bundle: VerifiedPaths, subject: Hex, rating: Rating) {
  check(bundle.block.rule >= 6 && bundle.block.rule <= 19, "Unsupported rating rule");
  const row = bundle.get(keys.rating(subject, rating)).value;
  if (row === null) return null;
  check(row.length === 58 && row.startsWith("0x07040001"), "Unsupported rating record");
  return { score: fromTwos(dataSlice(row, 4, 20), 128), raters: BigInt(dataSlice(row, 20, 28)) };
}

/** The native Rating record is one rater's signed value, separate from RatingTotal. */
export function personalRating(bundle: VerifiedPaths, rater: Hex, subject: Hex, rating: Rating) {
  check(bundle.block.rule >= 6 && bundle.block.rule <= 19, "Unsupported rating rule");
  const row = bundle.get(keys.personalRating(rater, subject, rating)).value;
  if (row === null) return null;
  check(row.startsWith("0x07010001") && dataLength(row) >= 25, "Unsupported personal rating");
  const present = Number(dataSlice(row, 20, 21));
  const at = 21 + 32 * present;
  const updatedHeight = BigInt(dataSlice(row, 12, 20));
  check(present <= 1 && dataLength(row) === at + 4 && updatedHeight <= bundle.block.height,
    "Invalid personal rating");
  return {
    value: fromTwos(dataSlice(row, 4, 12), 64), updatedHeight,
    viaGrant: present ? identifier(dataSlice(row, 21, at)) : null, index: Number(dataSlice(row, at)),
  };
}

export function categoryRecord(bundle: VerifiedPaths, id: Hex) {
  check(bundle.block.rule >= 6 && bundle.block.rule <= 19, "Unsupported category rule");
  const row = bundle.get(keys.category(id)).value;
  if (row === null) return null;
  check(row.startsWith("0x07050001") && dataLength(row) >= 17, "Unsupported category record");
  const length = Number(dataSlice(row, 4, 8));
  check(length <= 100 && dataLength(row) === length + 16, "Invalid category length");
  const name = toUtf8String(dataSlice(row, 8, 8 + length));
  const createdHeight = BigInt(dataSlice(row, 8 + length));
  check(categoryId(name) === identifier(id) && createdHeight <= bundle.block.height, "Wrong category");
  return { name, createdHeight };
}

export interface Read<T> {
  readonly target: "facts" | "history" | "earlier" | "packed" | "transaction";
  readonly blockRoot?: Hex;
  readonly data: Hex;
  decode(output: unknown): T;
}

export function view<T>(
  target: Read<T>["target"], abi: Interface, method: string, args: readonly unknown[], parse: (r: Result) => T,
  blockRoot?: Hex,
): Read<T> {
  return Object.freeze({ target, data: encode(abi, method, args), ...(blockRoot && { blockRoot }),
    decode: (output: unknown) => parse(decode(abi, method, output)) });
}

function fact<T>(b: VerifiedPaths, method: string, args: readonly unknown[], parse: (r: Result) => T) {
  const { blockRoot } = b.block;
  return view("facts", factsAbi, method, [blockRoot, ...args], parse, blockRoot);
}

function typed<T>(
  b: VerifiedPaths, method: string, args: readonly unknown[], key: Hex, first: number,
  parse: (value: Hex, result: Result) => T,
) {
  const { value, stateProof } = b.get(key);
  check(first <= b.block.rule && b.block.rule <= 19, "Unsupported record rule");
  return fact(b, method, [...args, stateProof], r => {
    check(r.present === (value !== null), "Different membership returned");
    if (value === null) return null;
    check(value.startsWith(key.slice(0, 6) + "0001"), "Unsupported record version");
    return parse(value, r);
  });
}

export const facts = {
  value(b: VerifiedPaths, key: Hex) {
    const row = b.get(key);
    return fact(b, "value", [key, row.stateProof], r => {
      check(row.member === r.present && (row.value ?? "0x") === r.record, "Different value returned");
      return row.value;
    });
  },
  values(b: VerifiedPaths, names: readonly Hex[]) {
    const rows = names.map(k => b.get(k));
    check(rows.length > 0 && rows.length <= 64, "Expected 1 to 64 keys");
    return fact(b, "values", [names, rows.map(row => row.stateProof)], r => {
      check(rows.length === r.records.length && rows.every((row, i) => (row.value ?? "0x") === r.records[i]),
        "Different values returned");
      return rows.map(row => row.value);
    });
  },
  identity(b: VerifiedPaths, wallet: Hex) {
    const principal = activePrincipal(b, wallet);
    return fact(b, "identity", [wallet, identityProofs(b, wallet, principal)], r => {
      check(r.bound === (principal !== null) && r.principal === (principal ?? ZERO), "Different identity returned");
      return principal;
    });
  },
  rating(b: VerifiedPaths, principal: Hex, rating: Rating) {
    const local = ratingTotal(b, principal, rating);
    return fact(b, "rating", [...ratingFields(principal, rating), b.get(keys.rating(principal, rating)).stateProof],
      r => {
        check(r.present === (local !== null) && r.score === (local?.score ?? 0n) && r.raters === (local?.raters ?? 0n),
          "Different rating returned");
        return local;
      });
  },
  walletTdh(b: VerifiedPaths, wallet: Hex, opening: Opening) {
    const { proofs, local } = tdhProofs(b, wallet, opening);
    return fact(b, "walletTdh", [wallet, proofs], r => {
      const { cycle, ruleId, standing: s } = local;
      check(Number(r.cycle) === cycle && r.ruleId === ruleId && r.standing.cid === s.cid
        && r.standing.identityTDH === s.identityTDH && r.standing.walletTDH === s.walletTDH
        && Number(r.standing.walletCount) === s.walletCount, "Different TDH returned");
      return { cycle, ruleId, ...s };
    });
  },
  mainStage(b: VerifiedPaths) {
    return typed(b, "mainStage", [], keys.mainStage, 19, (v, r) => {
      check(dataSlice(v, 4) === r.decisionId, "Different main stage returned");
      return identifier(r.decisionId);
    });
  },
  outcome(b: VerifiedPaths, id: Hex, atMs: bigint) {
    return typed(b, "outcome", [id, atMs], keys.outcome(id, atMs), 7, (v, r) => {
      const count = Number(dataSlice(v, 13, 17)), end = 17 + count * 69;
      check(count <= 16 && dataLength(v) === end + 46 && dataSlice(v, 8, 9) === "0x02"
        && dataSlice(v, end + 40, end + 41) === "0x03" && dataSlice(v, end + 45) === "0x01",
      "Expected a native final decision");
      const outcomeHash = hex(dataSlice(v, end, end + 32), 32);
      const settledHeight = BigInt(dataSlice(v, end + 32, end + 40));
      check(settledHeight > 0n && settledHeight <= b.block.height && r.settledHeight === settledHeight
        && r.outcomeHash === outcomeHash && r.winners.length === count, "Different outcome returned");
      const winners = (r.winners as Result[]).map((w, i) => {
        const at = 17 + 69 * i;
        const entryId = hex(dataSlice(v, at, at + 32), 32);
        const rank = Number(dataSlice(v, at + 32, at + 33));
        const score = fromTwos(dataSlice(v, at + 33, at + 49), 128);
        check(rank === i + 1 && Number(w.rank) === rank && w.entryId === entryId && w.score === score,
          "Different winner returned");
        return { entryId, rank, score };
      });
      return { outcomeHash, settledHeight, winners };
    });
  },
  balance(b: VerifiedPaths, holder: Holder, asset: Hex) {
    return typed(b, "balance", [...holderFields(holder), asset], keys.balance(holder, asset), 1, (v, r) => {
      check(dataLength(v) === 20 && BigInt(dataSlice(v, 4)) === r.amount, "Different balance returned");
      return BigInt(r.amount);
    });
  },
  unit(b: VerifiedPaths, work: Hex, classIndex: number, serial: bigint) {
    return typed(b, "unit", [work, classIndex, serial], keys.unit(work, classIndex, serial), 12, (v, r) => {
      const holder = hex(r.holder, 20), status = Number(r.status), flags = Number(r.flags);
      check(dataLength(v) === 337 && BigInt(dataSlice(v, 4, 16)) === 0n && dataSlice(v, 16, 36) === holder
        && Number(dataSlice(v, 36, 37)) === status && Number(dataSlice(v, 37, 39)) === flags
        && status >= 1 && status <= 3 && (status === 1) === (BigInt(holder) !== 0n), "Different unit returned");
      return { holder, status, flags };
    });
  },
};

function entryProofs(b: VerifiedPaths, wallet: Hex, category: Hex) {
  const subject = activePrincipal(b, wallet);
  check(subject && identifier(category) !== AGGREGATE_REP, "Expected a bound wallet and a specific category");
  const proof = b.get(keys.rating(subject, { matter: "rep", category }));
  return [b.block.blockRoot, identityProofs(b, wallet, subject), proof.stateProof];
}

/** Application calldata. The example applications enforce their own policy on Ethereum. */
export const apps = {
  mint(b: VerifiedPaths, wallet: Hex, opening: Opening, evidence: Hex = "0x") {
    return encode(appsAbi, "mint", [evidence, b.block.blockRoot, tdhProofs(b, wallet, opening).proofs]);
  },
  enter(b: VerifiedPaths, wallet: Hex, category: Hex) {
    return encode(appsAbi, "enter", entryProofs(b, wallet, category));
  },
  advanceAndEnter(b: VerifiedPaths, wallet: Hex, category: Hex, evidence: Hex) {
    return encode(appsAbi, "advanceAndEnter", [hex(evidence, 1, 4 * 1024 * 1024), ...entryProofs(b, wallet, category)]);
  },
  open(b: VerifiedPaths, proposalId: Hex) {
    return encode(appsAbi, "open", [b.block.blockRoot, b.get(keys.proposal(proposalId)).stateProof]);
  },
};
