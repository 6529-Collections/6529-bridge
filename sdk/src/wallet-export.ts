/** Historical wallet-list membership under an independently authenticated V31 publication. */
import { AbiCoder, Interface } from "ethers/abi";
import { keccak256 } from "ethers/crypto";
import { id } from "ethers/hash";
import { STATE_FIELDS, STANDING, encode } from "./abi.js";
import type { ContractPin } from "./client.js";
import { SET_RECORD_OBSERVATION } from "./set-record.js";
import { parseOpening } from "./tdh.js";
import { check, finalizedState, hex, identifier, object, uint, type Hex, type Opening } from "./types.js";

const coder = AbiCoder.defaultAbiCoder();
const headerType = "(uint32,bytes32,uint64,bytes32,uint64,uint32,uint32,uint64,bytes32,uint32)";
const openingType = "(" + STANDING + " standing,uint32 index,bytes32[] siblings)";
export const walletExportAbi = new Interface([
  "function walletAtExport(" + SET_RECORD_OBSERVATION + "," + STATE_FIELDS + ",address,"
    + headerType + "," + openingType + ") view returns (" + STANDING + ")",
]);

// The host must authenticate these same values on the selected deployment.
const controller = "0x0dcd1bf9a1b36ce34237eeafef220932846bcd82";
const runtime = "0x289d5766340bf40a22be2e04a44e6d1885cebcf069b9f4bb5e4c1c61dbaf1681";
const readerRuntime = "0x1bf134d5a95134b12fb9a57efe9fd0c6d76d67c12c4d9d0a79b44a668ff3bc69";
const bootstrap = "0x047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83";
const anchor = "0xc56c7a9abe73b724445a829f30e58f7b822eff4c725935998da14cae9dfc8828";
const network = "0x363532392d6272696467652d6f7574626f756e642d6c61622d303032342d3031";
const schedule = "0x9460088f1cf365effafe7a4495ebdef78ff7b521e8b2590743561bc256595b9d";
const daily = "0x25e6b17a932ef0ac9ee3d4931c7fa43f6a90758493f8939617d28dbfe043a070";

/** The host authenticates both contracts, their wiring and observation(blockRoot) at one block. */
export interface WalletExportPin {
  readonly chainId: bigint;
  readonly verifierVersion: 31;
  readonly controller: ContractPin;
  readonly reader: ContractPin;
  readonly network: Hex;
  readonly bootstrap: Hex;
  readonly anchorRoot: Hex;
  readonly scheduleRoot: Hex;
  readonly ethereumBlock: Hex;
  readonly publication: { readonly blockRoot: Hex; readonly commitment: Hex };
}

/** Specify the source rule and the daily TDH rule independently. */
export interface WalletExportQuery {
  readonly ethereumBlock: Hex;
  readonly blockRoot: Hex;
  readonly rule: 20;
  readonly cycle: number;
  readonly tdhRuleId: Hex;
  readonly wallet: Hex;
}

export interface WalletExportHeader {
  readonly cycle: number;
  readonly tdhRuleId: Hex;
  readonly cutoffNumber: bigint;
  readonly cutoffHash: Hex;
  readonly cutoffTimestamp: bigint;
  readonly walletCount: number;
  readonly identityCount: number;
  readonly totalTDH: bigint;
  readonly tokenRoot: Hex;
  readonly tokenCount: number;
}

export interface WalletExportEvidence {
  /** Canonical abi.encode(Observation), independent of the host's publication lookup. */
  readonly observation: Hex;
  readonly state: readonly [
    networkId: Hex, ruleVersion: number, height: bigint, nativeTimeMs: bigint, epoch: bigint,
    appStateRoot: Hex, registrationRoot: Hex, tdhAccountingRoot: Hex, tdhExportHash: Hex,
    tdhExportAcc: Hex, ethInputRoot: Hex, rosterRoot: Hex, nextRosterRoot: Hex,
    nextRosterHeight: bigint, outboxRoot: Hex, txHistoryAcc: Hex, ruleScheduleRoot: Hex,
  ];
  readonly header: WalletExportHeader;
  readonly opening: Opening;
}

function exact(raw: unknown, keys: string[]) {
  const row = object(raw);
  check(Object.keys(row).length === keys.length && keys.every(k => Object.hasOwn(row, k)),
    "Unexpected wallet export fields");
  return row;
}

function published(pin: WalletExportPin, query: WalletExportQuery, observation: Hex) {
  exact(pin, ["chainId", "verifierVersion", "controller", "reader", "network", "bootstrap", "anchorRoot",
    "scheduleRoot", "ethereumBlock", "publication"]);
  exact(pin.controller, ["address", "runtimeHash"]);
  exact(pin.reader, ["address", "runtimeHash"]);
  exact(pin.publication, ["blockRoot", "commitment"]);
  const ethereumBlock = identifier(query.ethereumBlock), blockRoot = identifier(query.blockRoot);
  const to = identifier(pin.reader.address, 20), readerHash = identifier(pin.reader.runtimeHash);
  check(uint(pin.chainId) === 31337n && uint(pin.verifierVersion, 32) === 31n
    && identifier(pin.controller.address, 20) === controller && identifier(pin.controller.runtimeHash) === runtime
    && identifier(pin.bootstrap) === bootstrap && identifier(pin.anchorRoot) === anchor
    && identifier(pin.network) === network && identifier(pin.scheduleRoot) === schedule
    && to !== controller && readerHash === readerRuntime
    && identifier(pin.ethereumBlock) === ethereumBlock, "Different V31 deployment or destination block");
  const bytes = hex(observation, 480), commitment = identifier(pin.publication.commitment);
  check(blockRoot === identifier(pin.publication.blockRoot) && keccak256(bytes) === commitment,
    "Different V31 publication");
  const [observed] = coder.decode([SET_RECORD_OBSERVATION], bytes);
  check(coder.encode([SET_RECORD_OBSERVATION], [observed]) === bytes, "Noncanonical V31 observation");
  const block = finalizedState(observed.selected.toObject());
  const { slot } = block;
  check(block.blockRoot === blockRoot && block.network === network && block.verifierVersion === 31
    && block.scheduleRoot === schedule && block.rule === 20 && uint(query.rule, 32) === 20n
    && slot >= 5472n && slot === block.epoch * 8n
    && slot === block.height && block.nativeTimeMs === 20746n * 86400000n + slot * 300000n
    && slot + 23n < 6336n && slot % 288n <= 264n && observed.realizedAt === slot + 16n
    && observed.supportedThrough === slot + 23n && observed.votingRoster === block.rosterRoot,
  "Different V31 source or support window");
  identifier(block.continuation);
  return Object.freeze({ observed, block, commitment, to, readerHash, ethereumBlock });
}

function stateOpening(block: ReturnType<typeof finalizedState>, input: WalletExportEvidence["state"]) {
  check(Array.isArray(input) && input.length === 17, "Expected all 17 StateFields");
  const fields = input.map((field, i) => i === 1 ? uint(field, 32)
    : [2, 3, 4, 13].includes(i) ? uint(field) : hex(field, 32));
  const digest = keccak256(coder.encode(["bytes32", STATE_FIELDS], [id("6529.State.v2"), fields]));
  check(digest === block.stateRoot && fields[0] === network && fields[1] === BigInt(block.rule)
    && fields[2] === block.height && fields[3] === block.nativeTimeMs && fields[4] === block.epoch
    && fields[11] === block.rosterRoot && fields[16] === block.scheduleRoot, "Different V31 state");
  return { fields, exportHash: identifier(fields[8]) };
}

function walletRoot(wallet: Hex, opening: Opening, size: number) {
  let cursor = opening.index, used = 0;
  check(cursor < size, "Wallet index outside the export");
  let item = keccak256(coder.encode(["bytes32", "address", STANDING],
    [id("6529.TdhWalletLeaf.v1"), wallet, opening.standing]));
  const node = id("6529.MerkleNode.v1");
  // An odd final node is promoted unchanged. Avoid signed JS bitwise conversions of u32 indices.
  for (let width = size; width > 1; width = Math.ceil(width / 2)) {
    if (cursor % 2 || cursor + 1 < width) {
      const other = opening.siblings[used++];
      check(other, "Missing wallet sibling");
      item = keccak256(coder.encode(["bytes32", "bytes32", "bytes32"],
        cursor % 2 ? [node, other, item] : [node, item, other]));
    }
    cursor = Math.floor(cursor / 2);
  }
  check(used === opening.siblings.length, "Unused wallet sibling");
  return keccak256(coder.encode(["bytes32", "uint64", "bytes32"],
    [id("6529.TdhWalletRoot.v1"), size, item]));
}

function dailyExport(query: WalletExportQuery, header: WalletExportHeader, opening: Opening, nativeTimeMs: bigint) {
  exact(header, ["cycle", "tdhRuleId", "cutoffNumber", "cutoffHash", "cutoffTimestamp", "walletCount",
    "identityCount", "totalTDH", "tokenRoot", "tokenCount"]);
  const wallet = identifier(query.wallet, 20), cycle = Number(uint(query.cycle, 32));
  const rule = identifier(query.tdhRuleId), boundarySeconds = BigInt(cycle) * 86400n;
  const cutoffSeconds = uint(header.cutoffTimestamp), count = Number(uint(header.walletCount, 32));
  check(cycle > 0 && uint(header.cycle, 32) === BigInt(cycle) && identifier(header.tdhRuleId) === rule
    && cutoffSeconds < boundarySeconds && boundarySeconds * 1000n <= nativeTimeMs,
  "Different TDH cycle, rule or time");
  const values = [cycle, rule, uint(header.cutoffNumber), hex(header.cutoffHash, 32), cutoffSeconds, count,
    uint(header.identityCount, 32), uint(header.totalTDH), hex(header.tokenRoot, 32), uint(header.tokenCount, 32)];
  const root = walletRoot(wallet, opening, count);
  // The native daily domain is independent of the network in StateFields.
  const digest = keccak256(coder.encode([
    "bytes32", "bytes32", "uint32", "uint64", "bytes32", "uint64", "bytes32", "uint64",
    "bytes32", "uint32", "uint32", "uint64", "bytes32", "uint32",
  ], [id("6529.TdhCycleRoot.v1"), daily, cycle, boundarySeconds, ...values.slice(1, 5), root, ...values.slice(5)]));
  return { wallet, cycle, tdhRuleId: rule, boundarySeconds, cutoffSeconds, digest, values };
}

/**
 * Confirm the historical wallet leaf and build a view call at the host's pinned block.
 * The ABI's identityTDH is the daily consolidation total. No principal or ownership is inferred.
 */
export function walletAtExport(pin: WalletExportPin, query: WalletExportQuery, evidence: WalletExportEvidence) {
  exact(query, ["ethereumBlock", "blockRoot", "rule", "cycle", "tdhRuleId", "wallet"]);
  exact(evidence, ["observation", "state", "header", "opening"]);
  const { observed, block, to, readerHash, ethereumBlock, commitment } = published(pin, query, evidence.observation);
  const { fields, exportHash } = stateOpening(block, evidence.state);
  exact(evidence.opening, ["standing", "index", "siblings"]);
  exact(evidence.opening.standing, ["cid", "identityTDH", "walletTDH", "walletCount"]);
  const proof = parseOpening(evidence.opening);
  const day = dailyExport(query, evidence.header, proof, block.nativeTimeMs);
  check(day.digest === exportHash, "Different TDH export or wallet opening");
  const data = encode(walletExportAbi, "walletAtExport", [observed, fields, day.wallet, day.values, proof]);
  const expectedBytes = coder.encode([STANDING], [proof.standing]);
  const { cid, identityTDH, walletTDH, walletCount } = proof.standing;
  const expected = Object.freeze({ cid, consolidationTDH: identityTDH, walletTDH, walletCount });
  return Object.freeze({
    chainId: 31337n, to, readerHash, value: 0n, data, ethereumBlock, commitment, block, exportHash,
    wallet: day.wallet, cycle: day.cycle, tdhRuleId: day.tdhRuleId, boundarySeconds: day.boundarySeconds,
    cutoffSeconds: day.cutoffSeconds, expected,
    decode(output: unknown) {
      check(hex(output, 128) === expectedBytes, "Different walletAtExport result");
      return expected;
    },
  });
}
