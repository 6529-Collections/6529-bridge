// Portable schema checks using synthetic V31 publications. The signed archive is a separate test.
import assert from "node:assert/strict";
import test from "node:test";
import { keccak256 } from "ethers/crypto";
import { id } from "ethers/hash";
import { concat, dataSlice, toBeHex } from "ethers/utils";
import { ZERO, decimalJSON, walletAtExport, walletExportAbi, walletOpening } from "../dist/index.js";

const word = x => toBeHex(x, 32);
const words = values => concat(values.map(word));
const h = (name, ...items) => keccak256(concat([id("6529." + name), words(items)]));
const network = "0x363532392d6272696467652d6f7574626f756e642d6c61622d303032342d3031";
const daily = "0x25e6b17a932ef0ac9ee3d4931c7fa43f6a90758493f8939617d28dbfe043a070";
const controller = {
  address: "0x0dcd1bf9a1b36ce34237eeafef220932846bcd82",
  runtimeHash: "0x289d5766340bf40a22be2e04a44e6d1885cebcf069b9f4bb5e4c1c61dbaf1681",
};
const origin = {
  chainId: 31337n, verifierVersion: 31, controller, network,
  reader: { address: "0x9a676e781a523b5d0c0e43731313a708cb607508",
    runtimeHash: "0x1bf134d5a95134b12fb9a57efe9fd0c6d76d67c12c4d9d0a79b44a668ff3bc69" },
  bootstrap: "0x047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83",
  anchorRoot: "0xc56c7a9abe73b724445a829f30e58f7b822eff4c725935998da14cae9dfc8828",
  scheduleRoot: "0x9460088f1cf365effafe7a4495ebdef78ff7b521e8b2590743561bc256595b9d",
  ethereumBlock: id("test block"),
};
const wallets = [
  { wallet: toBeHex(10, 20), standing: { cid: id("group"), identityTDH: 91n, walletTDH: 60n, walletCount: 2 } },
  { wallet: toBeHex(11, 20), standing: { cid: id("group"), identityTDH: 91n, walletTDH: 40n, walletCount: 2 } },
  { wallet: toBeHex(12, 20), standing: { cid: ZERO, identityTDH: 12n, walletTDH: 12n, walletCount: 1 } },
];
const [a, b, c] = wallets.map(({ wallet, standing }) => h("TdhWalletLeaf.v1", wallet, ...Object.values(standing)));
const top = h("MerkleNode.v1", h("MerkleNode.v1", a, b), c);
const walletRoot = h("TdhWalletRoot.v1", 3, top);
const boundary = 20766n * 86400n;

function sample(index = 0, cycle = 20766, cutoffTimestamp = boundary - 1n, domain = daily) {
  const { wallet } = wallets[index];
  const tdhRuleId = id("test TDH rule");
  const header = { cycle, tdhRuleId, cutoffNumber: 1n << 58n, cutoffHash: id("cutoff"), cutoffTimestamp,
    walletCount: 3, identityCount: 2, totalTDH: 103n, tokenRoot: id("tokens"), tokenCount: 1 };
  const exportHash = h("TdhCycleRoot.v1", domain, cycle, BigInt(cycle) * 86400n, tdhRuleId, header.cutoffNumber,
    header.cutoffHash, cutoffTimestamp, walletRoot, 3, 2, 103n, header.tokenRoot, 1);
  const slot = 6064n, time = 20746n * 86400000n + slot * 300000n, roster = id("roster");
  const state = [network, 20, slot, time, slot / 8n, id("app"), id("registry"), ZERO, exportHash, id("exports"),
    id("input"), roster, ZERO, 0n, id("outbox"), id("history"), origin.scheduleRoot];
  const stateRoot = h("State.v2", ...state);
  const blockRoot = h("BlockRoot.v1", 1, stateRoot, id("fields"));
  const observation = words([network, blockRoot, stateRoot, slot / 8n, slot, slot, time, 20, origin.scheduleRoot,
    roster, id("continuation"), 31, slot + 16n, slot + 23n, roster]);
  const pin = { ...origin, publication: { blockRoot, commitment: keccak256(observation) } };
  const query = { blockRoot, ethereumBlock: origin.ethereumBlock, wallet, cycle, tdhRuleId, rule: 20 };
  return structuredClone({ pin, query, evidence: { observation, state, header, opening: walletOpening(wallets, wallet) } });
}
const read = ({ pin, query, evidence }) => walletAtExport(pin, query, evidence);

test("checks each direction and odd promotion, exact calldata and the four-word return", () => {
  assert.equal(walletExportAbi.getFunction("walletAtExport").selector, "0x47f2d8d8");
  for (const index of [0, 1, 2]) {
    const input = sample(index);
    const { query, evidence: { observation, state, header, opening } } = input;
    const { standing, siblings } = opening;
    const result = read(input);
    const output = words(Object.values(standing));
    const call = concat(["0x47f2d8d8", observation, words(state), word(query.wallet), words(Object.values(header)),
      word(44 * 32), output, word(index), word(6 * 32), word(siblings.length), ...siblings]);
    assert.equal(result.data, call);
    assert.equal(result.to, origin.reader.address);
    assert.equal(result.value, 0n);
    assert.equal(result.ethereumBlock, origin.ethereumBlock);
    assert.equal(result.block.nativeTimeMs - result.boundarySeconds * 1000n, 91200000n);
    assert.equal(result.boundarySeconds, boundary);
    assert.equal(result.cutoffSeconds, boundary - 1n);
    assert.equal(result.exportHash, state[8]);
    assert.equal(result.wallet, query.wallet);
    assert.deepEqual(result.decode(output), { cid: standing.cid, walletTDH: standing.walletTDH,
      consolidationTDH: standing.identityTDH, walletCount: standing.walletCount });
    assert.ok(Object.isFrozen(result) && Object.isFrozen(result.expected));
    assert.equal(read(JSON.parse(decimalJSON(input))).data, call);
    for (let n = 0; n < 4; ++n) {
      const changed = concat([dataSlice(output, 0, n * 32), word(123), dataSlice(output, n * 32 + 32)]);
      assert.throws(() => result.decode(changed));
    }
    assert.throws(() => result.decode(output + "00"));
    assert.throws(() => result.decode(dataSlice(output, 0, 127)));
  }
});

test("requires the V31 deployment, exact host publication and requested selectors", () => {
  for (const change of [
    x => { x.pin.chainId = 1n; }, x => { x.pin.verifierVersion = 30; },
    x => { x.pin.controller.address = x.pin.reader.address; },
    x => { x.pin.controller.runtimeHash = id("other code"); },
    x => { x.pin.reader.address = controller.address; }, x => { x.pin.reader.runtimeHash = id("other reader"); },
    x => { x.pin.network = daily; }, x => { x.pin.bootstrap = id("other"); },
    x => { x.pin.anchorRoot = id("other"); }, x => { x.pin.scheduleRoot = id("other"); },
    x => { x.pin.ethereumBlock = id("other"); }, x => { x.pin.publication.commitment = ZERO; },
    x => { x.pin.publication.blockRoot = id("other"); }, x => { x.pin.publication.commitment = id("other"); },
    x => { x.pin.frontier = x.pin.publication; delete x.pin.publication; },
    x => { x.query.rule = 19; }, x => { x.query.cycle++; },
    x => { x.query.tdhRuleId = id("other"); }, x => { x.query.wallet = wallets[1].wallet; },
    x => { x.query.wallet = toBeHex(0, 20); }, x => { x.evidence.observation += "00"; },
  ]) {
    const input = sample();
    change(input);
    assert.throws(() => read(input));
  }
});

test("checks V31 support and all 17 state words", () => {
  for (const [i, value] of [[0, daily], [3, 757], [4, 6072], [5, 6063], [6, 1], [7, 19], [8, id("other")],
    [9, id("other")], [10, ZERO], [11, 30], [12, 6079], [13, 6086], [14, id("other")]]) {
    const input = sample();
    const raw = input.evidence.observation;
    const changed = concat([dataSlice(raw, 0, i * 32), word(value), dataSlice(raw, i * 32 + 32)]);
    input.evidence.observation = changed;
    input.pin.publication.commitment = keccak256(changed);
    assert.throws(() => read(input));
  }
  for (let i = 0; i < 17; ++i) {
    const input = sample();
    const state = input.evidence.state;
    state[i] = typeof state[i] === "string" ? id("other") : 77;
    assert.throws(() => read(input));
  }
});

test("refuses invalid time, domain, header, wallet and proof even when the group is unchanged", () => {
  assert.throws(() => read(sample(0, 20766, boundary)));
  assert.throws(() => read(sample(0, 20768)));
  assert.throws(() => read(sample(0, 20766, boundary - 1n, network)));
  const input = sample();
  for (const key of Object.keys(input.evidence.header)) {
    const different = structuredClone(input), h = different.evidence.header;
    h[key] = typeof h[key] === "string" ? id("other") : 20;
    assert.throws(() => read(different));
  }
  for (const change of [
    p => { p.index++; }, p => { p.index = 3; }, p => { p.siblings.reverse(); },
    p => { p.siblings.pop(); }, p => { p.siblings.push(ZERO); },
    p => { p.standing.walletCount = 0; }, p => { p.standing.cid = ZERO; },
    p => { p.standing.walletTDH = 40n; }, p => { p.standing.walletTDH = 1n << 64n; },
    p => { p.standing.identityTDH++; }, p => { p.standing.walletTDH = 2 ** 56; },
  ]) {
    const different = structuredClone(input);
    change(different.evidence.opening);
    assert.throws(() => read(different));
  }
});
