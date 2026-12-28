import { getAddress } from "ethers/address";
import { keccak256 } from "ethers/crypto";
import { toQuantity } from "ethers/utils";
import { bridgeAbi, factsAbi, historyAbi, earlierAbi, packedAbi, transactionAbi,
  decode, decodeLatest, encode } from "./abi.js";
import type { Read } from "./facts.js";
import { readRecovery } from "./recovery.js";
import { intent, matchEvents, matchTransaction, quantity } from "./receipt.js";
import { check, finalizedState, hex, identifier, object, sameBlock, uint, ZERO } from "./types.js";
import type { Checkpoint, FinalizedState, Hex } from "./types.js";

/** An EIP-1193 provider supplied by the caller. No built-in RPC or key store. */
export interface Provider {
  request(request: { method: string; params: readonly unknown[] }): Promise<unknown>;
}

export interface ContractPin {
  readonly address: Hex;
  /** Keccak of deployed runtime code, including the instance's immutables. */
  readonly runtimeHash: Hex;
}

export interface Deployment {
  readonly chainId: bigint;
  readonly network: Hex;
  readonly bootstrap: Hex;
  readonly verifierVersion: number;
  readonly bridge: ContractPin;
  readonly facts?: ContractPin;
  readonly earlier?: ContractPin;
  readonly packed?: ContractPin;
  readonly history?: ContractPin;
  readonly transaction?: ContractPin;
}

export interface Snapshot {
  readonly ethereumBlock: Hex;
  readonly state: FinalizedState;
  read<T>(query: Read<T>): Promise<T>;
}

export interface Update {
  readonly operator: Hex;
  readonly from: FinalizedState;
  readonly target: Checkpoint;
  readonly evidence: Hex;
}

export interface FeeCaps {
  readonly gasLimit: bigint;
  readonly maxFeePerGas: bigint;
  readonly maxPriorityFeePerGas: bigint;
  readonly maxTotalFeeWei: bigint;
}

function address(value: Hex): Hex {
  return identifier(getAddress(value), 20);
}

function pin(value: ContractPin): ContractPin {
  return Object.freeze({ address: address(value.address), runtimeHash: identifier(value.runtimeHash) });
}

function sameState(expected: FinalizedState, actual: FinalizedState): void {
  sameBlock(expected, actual);
  check(expected.continuation === actual.continuation && expected.verifierVersion === actual.verifierVersion,
    "Verifier context changed");
}

const readers = { facts: factsAbi, history: historyAbi,
  earlier: earlierAbi, packed: packedAbi, transaction: transactionAbi };
type Block = { blockHash: Hex; requireCanonical: true };
type Tag = "finalized" | "safe" | "latest";

export class Bridge {
  readonly deployment: Deployment;

  constructor(private readonly provider: Provider, config: Deployment) {
    const chainId = uint(config.chainId, 256), version = Number(uint(config.verifierVersion, 32));
    check(chainId && version, "Invalid destination or verifier version");
    this.deployment = Object.freeze({
      chainId, network: identifier(config.network), bootstrap: identifier(config.bootstrap),
      verifierVersion: version, bridge: pin(config.bridge),
      ...(config.facts && { facts: pin(config.facts) }),
      ...(config.earlier && { earlier: pin(config.earlier) }),
      ...(config.packed && { packed: pin(config.packed) }),
      ...(config.history && { history: pin(config.history) }),
      ...(config.transaction && { transaction: pin(config.transaction) }),
    });
  }

  private rpc(method: string, ...params: unknown[]) {
    return this.provider.request({ method, params });
  }

  private async chain(): Promise<void> {
    check(await this.rpc("eth_chainId") === toQuantity(this.deployment.chainId), "Wrong Ethereum chain");
  }

  private async runtime(contract: ContractPin, block: Block): Promise<void> {
    const code = await this.rpc("eth_getCode", contract.address, block);
    check(keccak256(hex(code, 1, 1 << 20)) === contract.runtimeHash, "Unexpected contract runtime");
  }

  private call(contract: ContractPin, data: Hex, block: Block) {
    return this.rpc("eth_call", { to: contract.address, data }, block);
  }

  private async reader(kind: keyof typeof readers, block: Block): Promise<ContractPin> {
    const contract = this.deployment[kind];
    check(contract, "Missing " + kind + " pin");
    const abi = readers[kind];
    const bootstrap = "bootstrap";
    await this.runtime(contract, block);
    if (kind === "packed") {
      const reader = await this.reader("facts", block);
      const getter = await this.call(contract, encode(abi, "reader"), block);
      check(address(decode(abi, "reader", getter)[0]) === reader.address, "Packed reader mismatch");
      return contract;
    }
    const hash = await this.call(contract, encode(abi, bootstrap), block);
    check(decode(abi, bootstrap, hash)[0] === this.deployment.bootstrap, "Reader anchor mismatch");
    const source = await this.call(contract, encode(abi, "bridge"), block);
    check(address(decode(abi, "bridge", source)[0]) === this.deployment.bridge.address, "Reader source mismatch");
    return contract;
  }

  private async pinned(block: Block): Promise<FinalizedState> {
    const d = this.deployment;
    await this.runtime(d.bridge, block);
    const bootstrap = await this.call(d.bridge, encode(bridgeAbi, "bootstrap"), block);
    check(decode(bridgeAbi, "bootstrap", bootstrap)[0] === d.bootstrap, "Wrong bridge anchor");
    const state = decodeLatest(await this.call(d.bridge, encode(bridgeAbi, "latest"), block));
    check(state.network === d.network && state.verifierVersion === d.verifierVersion && state.continuation !== ZERO,
      "Unexpected source or verifier");
    return state;
  }

  /** All reads use one canonical block hash. An unsupported block tag fails explicitly. */
  async snapshot(tag: Tag = "finalized"): Promise<Snapshot> {
    check(["finalized", "safe", "latest"].includes(tag), "Unknown Ethereum block tag");
    await this.chain();
    const header = object(await this.rpc("eth_getBlockByNumber", tag, false));
    const block: Block = Object.freeze({ blockHash: identifier(header.hash), requireCanonical: true });
    const state = await this.pinned(block);
    const contracts = new Map<keyof typeof readers, Promise<ContractPin>>();
    const read = async <T>(query: Read<T>): Promise<T> => {
      const { target, data } = query;
      check(Object.hasOwn(readers, target), "Unknown contract");
      check(query.blockRoot === undefined || query.blockRoot === state.blockRoot, "Read targets a different checkpoint");
      await this.chain();
      const selected = contracts.get(target) ?? this.reader(target, block);
      contracts.set(target, selected);
      return query.decode(await this.call(await selected, data, block));
    };
    return Object.freeze({ ethereumBlock: block.blockHash, state, read });
  }

  /** Local compact recovery only. Prepared steps are separate from the application snapshot. */
  async recovery(days: readonly number[], tag: Tag = "latest") {
    check(this.deployment.chainId === 31337n && this.deployment.verifierVersion === 1, "Recovery is local only");
    const requested = [...days];
    const snapshot = await this.snapshot(tag);
    const block: Block = { blockHash: snapshot.ethereumBlock, requireCanonical: true };
    return readRecovery(snapshot, this.deployment, requested, async data => {
      await this.chain();
      return this.call(this.deployment.bridge, data, block);
    });
  }

  /** Simulate an exact, zero-value call from the proposed operator. This never submits. */
  async preview(update: Update, caps: FeeCaps) {
    const gasLimit = uint(caps.gasLimit), max = uint(caps.maxFeePerGas, 256);
    const priority = uint(caps.maxPriorityFeePerGas, 256);
    const worstFeeWei = gasLimit * max;
    check(gasLimit > 0n && max > 0n && priority <= max && worstFeeWei <= uint(caps.maxTotalFeeWei, 256),
      "Outside fee budget");
    const { from, target, operator, data, digest } = intent(this.deployment, update);
    const snapshot = await this.snapshot("latest");
    sameState(from, snapshot.state);
    const block: Block = { blockHash: snapshot.ethereumBlock, requireCanonical: true };
    const contract = this.deployment.bridge;
    const transaction = Object.freeze({
      chainId: toQuantity(this.deployment.chainId), from: operator, to: contract.address, data,
      value: "0x0", gas: toQuantity(gasLimit), maxFeePerGas: toQuantity(max),
      maxPriorityFeePerGas: toQuantity(priority),
    });
    const output = await this.rpc("eth_call", transaction, block);
    const result = decode(bridgeAbi, "advance", output);
    const next = finalizedState(result[0].toObject());
    sameBlock(target, next);
    check(next.verifierVersion === this.deployment.verifierVersion && next.continuation !== ZERO,
      "Unexpected next verifier context");
    return { transaction, digest, next, worstFeeWei, ethereumBlock: block.blockHash };
  }

  /** Explicit opt-in only. The injected wallet signs. A transaction hash is not a receipt. */
  async submit(update: Update, caps: FeeCaps): Promise<Hex> {
    const { transaction } = await this.preview(update, caps);
    await this.chain();
    return identifier(await this.rpc("eth_sendTransaction", transaction));
  }

  /** Reconcile the exact call and its events. A missing receipt can also mean a dropped transaction. */
  async receipt(transactionHash: Hex, update: Update) {
    const hash = identifier(transactionHash);
    const expected = intent(this.deployment, update);
    await this.chain();
    const raw = await this.rpc("eth_getTransactionReceipt", hash);
    if (raw === null) return { status: "unseen" as const, transactionHash: hash };
    const receipt = object(raw);
    const tx = await this.rpc("eth_getTransactionByHash", hash);
    const cost = matchTransaction(this.deployment, expected, hash, tx, receipt);
    const final = object(await this.rpc("eth_getBlockByNumber", "finalized", false));
    const canonical = object(await this.rpc("eth_getBlockByNumber", toQuantity(cost.blockNumber), false));
    check(identifier(canonical.hash) === cost.ethereumBlock && quantity(canonical.number) === cost.blockNumber,
      "Receipt block is no longer canonical");
    const finalHeight = quantity(final.number);
    const finalHash = identifier(final.hash);
    check(cost.blockNumber !== finalHeight || finalHash === cost.ethereumBlock, "Different finalized block");
    const finalized = cost.blockNumber <= finalHeight;
    if (receipt.status === "0x0") return { ...cost, status: "reverted" as const, finalized };
    const block: Block = { blockHash: cost.ethereumBlock, requireCanonical: true };
    const end = await this.pinned(block);
    matchEvents(this.deployment, expected, receipt);
    const same = end.height === expected.target.height;
    if (same) sameBlock(expected.target, end);
    else check(end.height > expected.target.height && end.epoch > expected.target.epoch
      && end.nativeTimeMs > expected.target.nativeTimeMs, "Receipt ahead of bridge");
    return { ...cost, status: finalized ? "finalized" as const : "included" as const,
      finalized, currentAtBlockEnd: same };
  }
}
