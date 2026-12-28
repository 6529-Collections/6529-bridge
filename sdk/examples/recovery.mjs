// Closed synthetic history. These projected replies demonstrate calldata and
// scope binding. The matching Forge test checks them against the local EVM.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { getCreateAddress } from "ethers/address";
import { AbiCoder } from "ethers/abi";
import { dataLength, dataSlice, toBeHex } from "ethers/utils";
import { STATE_FIELDS, bridgeAbi, decimalJSON, facts, recoveryAbi, recoveryRoute, recoveryScope,
  splitRecoveryLinks, verifyPaths } from "../dist/index.js";
import { checkpoint } from "./compact.mjs";

const coder = AbiCoder.defaultAbiCoder();
const startType = "(bytes32,bytes32,bytes32,bytes32,bytes32[18],bytes," + STATE_FIELDS + ")";
const pointType = "(bytes32," + STATE_FIELDS + ")";
const roots = [
  "0xdce50b06ae99b446189dca6c7391a83afd929d18e1584efb97e913e230e8bf2b",
  "0x78726ee39efd35e98a51eddcd24da70c3a88039479166e7b635c62826b7bd906",
  "0xebb7098918d302240427c1dee90032a2939795a3f8f9745aa4d6c29c8257f28d",
  "0xf86c248648b7af201199f6069ad1474d9e4e94383f44676ae6ece94252af9fab",
];
const local = () => getCreateAddress({ from: toBeHex(0x652903, 20), nonce: 0 }).toLowerCase();

function read(path, expected) {
  const bytes = readFileSync(new URL("../../fixtures/r19/" + path, import.meta.url));
  assert.equal(createHash("sha256").update(bytes).digest("hex"), expected);
  return bytes;
}

export function recoveryClock(address = local()) {
  const file = read("native/clock.abi", "98ed14b03b372d8a3e9e5f01da491873d7b76551f86bee8441a49d435fc5db15");
  const [start] = coder.decode([startType], file);
  const bootstrap = "0xd18034e9a174b62fd6a526229c0e95e2a6c238ff93b4107795ecb2cbc3ddada3";
  const from = checkpoint(start[6], start[2], bootstrap);
  return { address, from, bootstrap, scope: recoveryScope(31337n, address, bootstrap, from) };
}

export function recovery(address = local()) {
  const file = read("compact/recovery/prooflive.abi", "767b87e65af02f3a38a99a6810b4180874413efebd90862cdadf4875dddf8723");
  const [start, initial, links] = coder.decode([startType, pointType, "bytes"], file);
  const bootstrap = "0x7775db279f0758843f43b8f50d30ee644b554b77f40cd765ff8fbb94c249a4b9";
  const from = checkpoint(initial[1], roots[0], bootstrap);
  assert.equal(start[2], from.blockRoot);
  const input = { origin: from.blockRoot, destination: roots[3], slotMs: 300000, links };
  const route = recoveryRoute(input);
  const [path] = coder.decode([recoveryAbi.getFunction("prepare").inputs[1]], links);
  const points = path.map(([selected], i) => checkpoint(selected[1], roots[i + 1], bootstrap));
  assert.deepEqual(points.map(p => p.epoch), [33n, 69n, 72n]);
  const target = points[2];
  const rosters = [from.rosterRoot, path[0][0][1][12], path[1][0][1][12]];

  // Synthetic RPC replies before each action and after the only publication.
  const statuses = [0, 1, 2, 3].map(done => {
    const published = done === 3 ? target : from;
    const scope = recoveryScope(31337n, address, bootstrap, published);
    const days = route.days.map((day, i) => ({
      day, installed: done > 0 && i <= done ? rosters[i] : null,
      authorized: !i || done === 3 ? rosters[i] : null,
      progress: i && i <= done && done < 3
        ? { height: points[i - 1].height, root: points[i - 1].blockRoot, roster: rosters[i] } : null,
    }));
    return { scope, ethereumBlock: toBeHex(done + 1, 32), published, publishedThrough: done === 3 ? 20748 : 20746, days };
  });
  const actions = statuses.map(route.next);
  assert.deepEqual(actions.map(a => a.kind), ["prepare", "prepare", "advance", "complete"]);
  assert.equal(actions[2].target.blockRoot, target.blockRoot);
  const row = { key: "0x0c1a", stateProof: path[1][5][8], member: true };
  const paths = verifyPaths(target, [row], [row.key]);
  const value = paths.get(row.key).value;
  assert.equal(dataLength(value), 149);
  assert.equal(dataSlice(value, 0, 4), "0x0c1a0001");
  return { address, from, bootstrap, target, input, route, statuses, actions, row, points,
    query: facts.value(paths, row.key), value, links: splitRecoveryLinks(links) };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { address, statuses, actions, row, target, links } = recovery();
  const [mode] = process.argv.slice(2);
  if (mode === "latest") console.log(bridgeAbi.encodeFunctionResult("latest", [target]));
  else if (mode === "proof") console.log(decimalJSON(row));
  else if (["1", "2", "3"].includes(mode)) console.log(decimalJSON({ link: links[Number(mode) - 1] }));
  else {
    assert.equal(mode, undefined, "Expected link number 1, 2, 3, latest or proof");
    console.log(decimalJSON({
      scope: statuses[0].scope, address, chainId: 31337,
      description: "Synthetic projections. Applications read latest() from the pinned verifier.",
      actions: actions.map(({ kind, day, data, digest }, i) => ({
        publishedHeight: statuses[i].published.height, publishedThrough: statuses[i].publishedThrough,
        next: kind, day, bytes: data && dataLength(data), digest,
      })),
    }));
  }
}
