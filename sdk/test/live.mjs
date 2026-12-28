import assert from "node:assert/strict";
import test from "node:test";
import { keccak256 } from "ethers/crypto";
import { dataLength } from "ethers/utils";
import {
  AGGREGATE_REP, Bridge, activePrincipal, apps, categoryId, categoryRecord, decimalJSON, delivery, facts,
  keys, pack, packedValues, personalRating, ratingTotal, verifyBundle, verifyValue, walletStanding,
} from "../dist/index.js";
import { command } from "../dist/commands.js";
import { archiveSource, prepareEntry, prepareMint, profile } from "../dist/examples/client.js";
import { prooflive } from "../examples/proofnic.mjs";
import { compact } from "../examples/compact.mjs";
import { harness } from "./provider.mjs";

const input = prooflive();
const { wallet, principal, category, leaf } = input;
const rater = "0xf3744651484906864a7fac966ae12a306c44e4ab6dd28b3342817e4cb1b92d7a";
const update = compact("prooflive");
const { from, target, evidence } = update;
const bundle = verifyBundle(target, input);
const art = { matter: "rep", category }, all = { matter: "rep", category: AGGREGATE_REP };
const files = { INPUT: input, UPDATE: { evidence }, EXTRA: { evidence, unknown: true } };
const run = (kind, ...params) => JSON.parse(command(
  [kind, "INPUT", target.network, target.blockRoot, String(target.epoch), ...params],
  key => decimalJSON(files[key]),
));

test("the prooflive profile binds an active principal and independent category, total and personal records", async () => {
  assert.deepEqual([from.height, from.epoch, target.height, target.epoch], [1743n, 218n, 1855n, 232n]);
  assert.equal(target.network, "0xbba7d395f170bb143ba61667a68af37dead6985f574efdaeca43d4ded484bd26");
  assert.equal(target.blockRoot, "0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0");
  assert.equal(bundle.proofs.length, 13);
  assert.equal(activePrincipal(bundle, wallet), principal);
  assert.equal(category, categoryId("Art"));
  assert.deepEqual(categoryRecord(bundle, category), { name: "art", createdHeight: 1804n });
  assert.deepEqual(ratingTotal(bundle, principal, all), { score: 17n, raters: 1n });
  assert.deepEqual(ratingTotal(bundle, principal, art), { score: 17n, raters: 1n });
  assert.deepEqual(personalRating(bundle, rater, principal, art),
    { value: 17n, updatedHeight: 1804n, viaGrant: null, index: 0 });
  assert.equal(personalRating(bundle, rater, principal, { matter: "nic" }).value, 36n);

  const { fixture, provider, deployment } = harness({ ...update, from: target });
  Object.assign(fixture, walletStanding(bundle, wallet, leaf), { principal, rep: 17n });
  const answer = await profile(await new Bridge(provider, deployment).snapshot(), archiveSource(bundle), wallet, leaf, "Art");
  const cli = run("profile", wallet, "Art", rater);
  assert.equal(answer.tdh.walletTDH, 24540n);
  assert.equal(answer.nic.score, 36n);
  assert.equal(answer.aggregateRep.score, 17n);
  assert.equal(answer.categoryRep.score, 17n);
  assert.equal(cli.category.total.score, "17");
  assert.equal(cli.personal.updatedHeight, "1804");
  assert.equal(cli.nic.score, "36");
  assert.equal(cli.tdh.standing.walletTDH, "24540");
  assert.equal(fixture.transferred.length, 0);
});

test("identical scores cannot substitute personal or aggregate REP for the category total", () => {
  const key = keys.rating(principal, art);
  for (const other of [keys.rating(principal, all), keys.personalRating(rater, principal, art)]) {
    assert.throws(() => verifyValue(target, key, bundle.get(other).stateProof));
  }
  assert.throws(() => personalRating(bundle, rater, principal, all));
  assert.throws(() => run("profile", wallet, "Music"));
  assert.throws(() => run("profile", wallet, "Art", principal));
  assert.throws(() => run("app", "enter", wallet, "Art", "EXTRA"));
  assert.throws(() => apps.advanceAndEnter(bundle, wallet, category, "0x"));
  assert.throws(() => apps.advanceAndEnter(bundle, wallet, AGGREGATE_REP, evidence));
  assert.throws(() => verifyBundle(from, input));
});

test("SDK and offline CLI match all four prooflive application calldata vectors", () => {
  const checks = [
    [prepareMint(bundle, wallet, leaf), run("app", "mint", wallet), 2404,
      "0xf97d7a1345eeb9f7dc73b5884886dc62aa2f33a5c2e2bda5ab639d77e91148c5"],
    [prepareMint(bundle, wallet, leaf, evidence), run("app", "mint", wallet, "UPDATE"), 41604,
      "0xb7c7daa44bd66346fcbe7896d49dbe9139a0c77353c5cd27a340879bf9d579b6"],
    [prepareEntry(bundle, wallet, "Art"), run("app", "enter", wallet, "Art"), 3076,
      "0xeffa26377d808e2a026f1e6a00b869678a59a1dd14d94f9c9c69cac1b7c284ff"],
    [prepareEntry(bundle, wallet, "Art", evidence), run("app", "enter", wallet, "Art", "UPDATE"), 42340,
      "0xde4fda723b3f6b86d6d3c69c832b052775da4602a15151b5fdf53a10e858f5be"],
  ];
  for (const [payload, cli, size, hash] of checks) {
    assert.equal(dataLength(payload), size);
    assert.equal(keccak256(payload), hash);
    assert.equal(cli.data, payload);
  }
});

test("thirteen paths retain the exact ABI bytes of the independent packed reader and compact verifier", () => {
  const names = bundle.proofs.map(row => row.key);
  for (const [data, size, hash] of [
    [delivery(evidence).data, 39268, "0x45dc3b59b8143abfede7163e651d311c5fffb7511ffc6dbafac53442afce81f9"],
    [pack(bundle, names), 5436, "0x0d79c30e647daaa186ebfac8c93b7b6d9c6ecf3afbc294a430cc541f2c403370"],
    [packedValues(bundle, names).data, 7364, "0x93e6573fe99d6b7bb5665f35ce657ec5ce6ff1d7632af263564a099c0a55bb70"],
    [facts.values(bundle, names).data, 15012, "0x3693929de836c91cee0a8858334c6e29b0f5c306d4202d0065de379e808550b5"],
  ]) {
    assert.equal(dataLength(data), size);
    assert.equal(keccak256(data), hash);
  }
});
