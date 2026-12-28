import { inspectRecord, verifyBundle } from "./proof.js";
import { parseOpening, walletStanding } from "./tdh.js";
import { check, finalizedState, identifier, object, sameBlock, uint, ZERO,
  type Checkpoint, type FinalizedState, type Hex } from "./types.js";

export type FreshnessPin = Pick<Checkpoint, "network" | "blockRoot" | "epoch">;

export interface FreshnessPolicy {
  readonly maxAgeMs: bigint;
  /** Require the native block and, if selected, its applied TDH day to match the observation day. */
  readonly sameUtcDay: boolean;
  /** Require this wallet's daily opening. Never use a day label supplied by a relay. */
  readonly tdhWallet?: Hex;
}

interface Observation {
  readonly observedAtMs: bigint;
  /** Optional local receipt observation for comparison only. */
  readonly receiptAtMs?: bigint;
}

export interface FreshnessQuote extends Observation {
  /** Expected additional delay from observedAtMs, including any remaining wait for finality. */
  readonly remainingBudgetMs: bigint;
}

export interface FinalizedObservation extends Observation {
  readonly chainId: bigint;
  readonly bridge: Hex;
  readonly ethereumBlock: Hex;
}

/** The host must independently authenticate this entire reading at a finalized execution block. */
export interface TrustedFinalizedSnapshot {
  readonly chainId: bigint;
  readonly bridge: Hex;
  readonly ethereumBlock: Hex;
  readonly ethereumTimeMs: bigint;
  readonly verifiedAtMs: bigint;
  readonly state: FinalizedState;
}

const DAY_MS = 86400000n;

function fields(input: unknown, allowed: string[]) {
  check(Object.keys(object(input)).every(key => allowed.includes(key)), "Unexpected freshness field");
}

function evaluate(pin: FreshnessPin, payload: unknown, policy: FreshnessPolicy, clock: Observation) {
  fields(policy, ["maxAgeMs", "sameUtcDay", "tdhWallet"]);
  const maxAgeMs = uint(policy.maxAgeMs), sameUtcDay = policy.sameUtcDay;
  check(typeof sameUtcDay === "boolean", "Expected explicit UTC day policy");
  const input = object(payload);
  const block = inspectRecord(input.record);
  check(block.network === identifier(pin.network) && block.blockRoot === identifier(pin.blockRoot)
    && block.epoch === uint(pin.epoch), "Different source, block or epoch");
  const bundle = verifyBundle(block, input);
  const wallet = policy.tdhWallet === undefined ? null : identifier(policy.tdhWallet, 20);
  const tdhDay = wallet === null ? null : BigInt(walletStanding(bundle, wallet, parseOpening(input.leaf)).cycle);
  const sourceDay = block.nativeTimeMs / DAY_MS;
  check(tdhDay === null || tdhDay <= sourceDay, "Future TDH day");
  const ageLimit = uint(block.nativeTimeMs + maxAgeMs);
  const dayLimit = (sourceDay + 1n) * DAY_MS - 1n;
  // A lagging cycle can never qualify on this source block under a same-day policy.
  const lastEligibleMs = sameUtcDay && tdhDay !== null && tdhDay !== sourceDay ? null
    : sameUtcDay && dayLimit < ageLimit ? dayLimit : ageLimit;
  function at(atMs: bigint) {
    check(atMs >= block.nativeTimeMs, "Future native block");
    const fresh = lastEligibleMs !== null && atMs <= lastEligibleMs;
    return { atMs, ageMs: atMs - block.nativeTimeMs, fresh,
      remainingMs: lastEligibleMs !== null && atMs < lastEligibleMs ? lastEligibleMs - atMs : 0n };
  }
  const observed = at(uint(clock.observedAtMs));
  const receipt = clock.receiptAtMs === undefined ? null : at(uint(clock.receiptAtMs));
  check(receipt === null || receipt.atMs <= observed.atMs, "Future receipt observation");
  return { at, result: { block, maxAgeMs, sameUtcDay, sourceDay, wallet, tdhDay, lastEligibleMs, observed, receipt } };
}

/** Advisory even if a receipt has arrived or the expected remaining wait is zero. */
export function quoteFreshness(pin: FreshnessPin, payload: unknown, policy: FreshnessPolicy, clock: FreshnessQuote) {
  fields(clock, ["observedAtMs", "receiptAtMs", "remainingBudgetMs"]);
  const { at, result } = evaluate(pin, payload, policy, clock);
  const remainingBudgetMs = uint(clock.remainingBudgetMs);
  const projected = at(uint(result.observed.atMs + remainingBudgetMs));
  return { stage: "advisory" as const, ready: false as const, ...result, remainingBudgetMs, projected };
}

/** Conditional on host authentication. Checks the accepted state and its age, never transaction success. */
export function finalizedFreshness(pin: FreshnessPin, payload: unknown, policy: FreshnessPolicy,
  clock: FinalizedObservation, trusted: TrustedFinalizedSnapshot) {
  fields(clock, ["observedAtMs", "receiptAtMs", "chainId", "bridge", "ethereumBlock"]);
  fields(trusted, ["chainId", "bridge", "ethereumBlock", "ethereumTimeMs", "verifiedAtMs", "state"]);
  const { at, result } = evaluate(pin, payload, policy, clock);
  const chainId = uint(clock.chainId, 256), bridge = identifier(clock.bridge, 20);
  const ethereumBlock = identifier(clock.ethereumBlock);
  check(chainId > 0n && chainId === uint(trusted.chainId, 256) && bridge === identifier(trusted.bridge, 20)
    && ethereumBlock === identifier(trusted.ethereumBlock), "Different finalized destination");
  const state = finalizedState(trusted.state);
  check(state.continuation !== ZERO, "Missing verifier context");
  sameBlock(state, result.block);
  const ethereumTimeMs = uint(trusted.ethereumTimeMs), verifiedAtMs = uint(trusted.verifiedAtMs);
  check(ethereumTimeMs % 1000n === 0n && result.block.nativeTimeMs <= ethereumTimeMs
    && ethereumTimeMs <= verifiedAtMs && verifiedAtMs <= result.observed.atMs, "Invalid finality timeline");
  return { stage: "host-finalized" as const, ready: result.observed.fresh, ...result,
    chainId, bridge, ethereumBlock, ethereumTimeMs, verified: at(verifiedAtMs) };
}
