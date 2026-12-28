import type { Interface } from "ethers/abi";
import { getAddress } from "ethers/address";
import { bridgeAbi } from "./abi.js";
import type { Deployment, Update } from "./client.js";
import { delivery } from "./relay.js";
import { check, finalizedState, hex, identifier, object, type Hex } from "./types.js";

/** Normalize the exact sender, route and bytes before any asynchronous work. */
export function intent(config: Deployment, update: Update) {
  const from = finalizedState(update.from);
  const target = Object.freeze({ ...update.target });
  check(from.network === config.network && from.verifierVersion === config.verifierVersion,
    "Unexpected source or verifier");
  check(target.network === from.network && target.height > from.height && target.slot > from.slot
    && target.epoch > from.epoch && target.nativeTimeMs > from.nativeTimeMs
    && target.blockRoot !== from.blockRoot, "Not a newer checkpoint");
  const operator = identifier(getAddress(update.operator), 20);
  check(!("incentive" in update), "Expected direct delivery only");
  const { data, digest } = delivery(update.evidence);
  return { from, target, operator, destination: config.bridge, data, digest };
}

type Intent = ReturnType<typeof intent>;

export function quantity(value: unknown): bigint {
  check(typeof value === "string" && /^0x(?:0|[1-9a-f][0-9a-f]{0,63})$/.test(value), "Invalid RPC quantity");
  return BigInt(value);
}

export function matchTransaction(
  config: Deployment, expected: Intent, hash: Hex, raw: unknown, receipt: Record<string, unknown>,
) {
  const tx = object(raw);
  const ethereumBlock = identifier(receipt.blockHash);
  const blockNumber = quantity(receipt.blockNumber);
  check(identifier(tx.hash) === hash && identifier(receipt.transactionHash) === hash
    && identifier(tx.blockHash) === ethereumBlock && quantity(tx.blockNumber) === blockNumber,
    "Transaction and receipt disagree");
  check(quantity(tx.chainId) === config.chainId && identifier(tx.from, 20) === expected.operator
    && identifier(receipt.from, 20) === expected.operator && identifier(tx.to, 20) === expected.destination.address
    && identifier(receipt.to, 20) === expected.destination.address && quantity(tx.value) === 0n
    && hex(tx.input, 4, 5 * 1024 * 1024) === expected.data, "Unexpected relay transaction");
  check(receipt.status === "0x0" || receipt.status === "0x1", "Invalid receipt status");
  const gasUsed = quantity(receipt.gasUsed);
  check(gasUsed > 0n && gasUsed <= quantity(tx.gas), "Invalid receipt gas");
  return { transactionHash: hash, digest: expected.digest, ethereumBlock, blockNumber,
    gasUsed, gasCostWei: gasUsed * quantity(receipt.effectiveGasPrice) };
}

function events(
  receipt: Record<string, unknown>, address: Hex, abi: Interface, name: string,
) {
  check(Array.isArray(receipt.logs), "Missing receipt logs");
  const event = abi.getEvent(name)!;
  const output = [];
  for (const log of receipt.logs) {
    if (identifier(log.address, 20) !== address || log.topics?.[0] !== event.topicHash) continue;
    check((log.removed === undefined || log.removed === false)
      && identifier(log.transactionHash) === identifier(receipt.transactionHash)
      && identifier(log.blockHash) === identifier(receipt.blockHash), "Removed or mismatched log");
    check(Array.isArray(log.topics) && log.topics.length <= 4, "Invalid log topics");
    const topics = log.topics.map((v: unknown) => hex(v, 32));
    const data = hex(log.data, 0, 512);
    const result = abi.decodeEventLog(event, data, topics);
    const canonical = abi.encodeEventLog(event, result);
    check(canonical.data === data && canonical.topics.length === topics.length
      && canonical.topics.every((v, i) => v === topics[i]), "Noncanonical event");
    output.push(result);
  }
  return output;
}

export function matchEvents(config: Deployment, expected: Intent, receipt: Record<string, unknown>) {
  const { target } = expected;
  const advanced = events(receipt, config.bridge.address, bridgeAbi, "Advanced");
  const event = advanced[0];
  check(advanced.length === 1 && event && event.blockRoot === target.blockRoot && event.height === target.height
    && event.stateRoot === target.stateRoot && event.nativeTimeMs === target.nativeTimeMs, "Missing exact advancement");
}
