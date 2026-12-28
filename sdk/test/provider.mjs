import assert from "node:assert/strict";
import { keccak256 } from "ethers/crypto";
import { bridgeAbi, delivery, factsAbi, historyAbi, recoveryAbi, ZERO } from "../dist/index.js";

export const addr = byte => "0x" + byte.repeat(20);
export const digest = byte => "0x" + byte.repeat(32);
export const operator = addr("12");
export const caps = {
  gasLimit: 12000000n, maxFeePerGas: 2_000_000_000n, maxPriorityFeePerGas: 1000n, maxTotalFeeWei: 24_000_000_000_000_000n,
};

const addresses = { bridge: addr("11"), facts: addr("22"), history: addr("33") };
const code = { bridge: "0x610001", facts: "0x610002", history: "0x610003" };
const blockHash = digest("55");

/** A deterministic, in-memory provider. No network, signing or transaction occurs. */
export function harness(transition) {
  const { from, target, bootstrap, evidence } = transition;
  const contract = name => ({ address: addresses[name], runtimeHash: keccak256(code[name]) });
  const deployment = {
    bootstrap, network: from.network, chainId: 31337n, verifierVersion: from.verifierVersion,
    bridge: contract("bridge"), facts: contract("facts"), history: contract("history"),
  };
  const update = { from, target, evidence, operator: transition.operator ?? operator };
  const fixture = {
    chain: "0x7a69", anchor: bootstrap, state: from, next: target, source: addresses.bridge,
    readerAnchor: bootstrap, calls: [], transferred: [], code: { ...code },
  };
  const provider = {
    async request({ method, params }) {
      fixture.calls.push({ method, params });
      const [first, block] = params;
      if (method === "eth_chainId") return fixture.chain;
      if (method === "eth_getBlockByNumber") return { hash: blockHash };
      if (method === "eth_sendTransaction") {
        fixture.transferred.push(first);
        return digest("77");
      }
      assert.deepEqual(block, { blockHash, requireCanonical: true });
      function name(address) {
        const match = Object.keys(addresses).find(key => addresses[key] === address);
        assert.ok(match);
        return match;
      }
      if (method === "eth_getCode") return fixture.code[name(first)];
      assert.equal(method, "eth_call");
      const kind = name(first.to);
      if (kind === "bridge" && fixture.recovery) {
        const read = recoveryAbi.parseTransaction(first);
        if (read) {
          const result = (...values) => recoveryAbi.encodeFunctionResult(read.name, values);
          const { scope, publishedThrough, days } = fixture.recovery;
          if (read.name === "scope") return result(scope);
          if (read.name === "publishedThrough") return result(publishedThrough);
          const row = days.find(d => BigInt(d.day) === read.args[0]);
          assert.ok(row);
          if (read.name === "installed" || read.name === "authorized") return result(row[read.name] ?? ZERO);
          assert.equal(read.name, "progress");
          return result(row.progress?.height ?? 0n, row.progress?.root ?? ZERO, row.progress?.roster ?? ZERO);
        }
      }
      const api = { bridge: bridgeAbi, facts: factsAbi, history: historyAbi }[kind];
      const tx = api.parseTransaction(first);
      assert.ok(tx);
      const result = (...values) => api.encodeFunctionResult(tx.name, values);
      switch (tx.name) {
        case "bootstrap": return result(kind === "bridge" ? fixture.anchor : fixture.readerAnchor);
        case "bridge": return result(fixture.source);
        case "latest": return result(fixture.state);
        case "advance": return result(fixture.next);
        case "identity": return result(fixture.principal, true);
        case "value":
          assert.equal(first.data, fixture.query.data);
          return result(fixture.value !== null, fixture.value ?? "0x");
        case "walletTdh": return result(fixture.cycle, fixture.ruleId, fixture.standing);
        case "rating":
          if (tx.args[2] === 2n) return result(36n, 1n, true);
          return fixture.rep === undefined ? result(0n, 0n, false) : result(fixture.rep, 1n, true);
        default: throw new Error("Unexpected method " + tx.name);
      }
    },
  };
  return { fixture, update, deployment, provider };
}

/** Model complete RPC direct delivery receipts. */
export function included(transition) {
  const { deployment, update, provider: base, fixture } = harness(transition);
  const { target, operator } = update;
  const hash = digest("77");
  const location = { blockHash, blockNumber: "0x20", transactionHash: hash };
  const route = { from: operator, to: addresses.bridge };
  const transaction = {
    ...location, ...route, hash, chainId: "0x7a69", input: delivery(update.evidence).data,
    value: "0x0", gas: "0xb71b00",
  };
  const logs = [];
  function event(abi, address, name, values) {
    const raw = abi.encodeEventLog(abi.getEvent(name), values);
    logs.push({ ...location, ...raw, address, removed: false });
  }
  event(bridgeAbi, addresses.bridge, "Advanced", [target.blockRoot, target.height, target.stateRoot, target.nativeTimeMs]);
  const receipt = { ...location, ...route, logs, status: "0x1", gasUsed: "0xabcd", effectiveGasPrice: "0x1234" };
  const final = { hash: blockHash, number: "0x20" };
  const canonical = { ...final };
  Object.assign(fixture, { receipt, transaction, final, canonical, state: target });
  const provider = {
    async request(request) {
      const { method, params } = request;
      if (method === "eth_getBlockByNumber") return params[0] === "finalized" ? fixture.final : fixture.canonical;
      if (method === "eth_getTransactionByHash") return fixture.transaction;
      if (method === "eth_getTransactionReceipt") return fixture.receipt;
      return base.request(request);
    },
  };
  return { provider, deployment, fixture, update, hash };
}
