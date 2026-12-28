// Trial 03 projections. RotationLink replays native evidence on local chain 31337.
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { keccak256 } from "ethers/crypto";
import { concat, dataLength, dataSlice, hexlify, toBeHex } from "ethers/utils";
import { bridgeAbi, decimalJSON, delivery, hex, identifier, verifyPaths } from "../dist/index.js";
import { coder, digest, fixture, frame, link, prior, project, readNic, start, tag } from "./shs.mjs";

const read = (name, expected) => fixture("03", name, expected);
const entry = "(bytes32,bool,bool,bytes32,bytes,bytes,uint64)";
const grants = "(uint32,bytes32,(bytes32,uint64,uint64,bytes[3])[])";
const setup = "(" + grants + ",bytes32[]," + entry + "[],bytes,bytes)";
const carry = "(bytes32," + setup + "," + frame + "," + link + ")";
const roots = [
  "0xeb0d56ac10d3f89d9e9270a53514be701dca32f2a3eef8604783a33c57ad0a47",
  "0x1b70cd0492d0277c8c4fd48302d5c11666d204e32695ec26191f3f84c786fcca",
  "0x6e322b897341a5a9ffe3e5231d942e5d12c824eb03d2c9fb0f819f03ff7ca11e",
  "0xaa2fac8112cada8d997990239724882e66b7b6ed4b7eafe7bbecbe6de3d88adb",
];

// Hash the runtime of the particular local classes used for this deployment.
// The linked Solidity test compares these to the code installed in the EVM.
export function rotationPin(plan, rosterRuntime, openingsRuntime) {
  const codeHash = code => keccak256(hex(code, 1, 24576));
  return digest(["bytes32", "bytes32", "bytes32", "bytes32"],
    [tag("RotationLink.v1"), identifier(plan), codeHash(rosterRuntime), codeHash(openingsRuntime)]);
}

function prefix() {
  const bytes = read("prefix", "9d8516b367a65c80224607f2db3e73975d0250c3cfac555e827c39c7fcbeb981");
  const [initial] = coder.decode([start], bytes);
  const anchor = digest([start], [initial]);
  assert.equal(anchor, "0xb816f79dd1ae643bcd1c31617a5fadcfaddbb79c99eb041964cda7a6b29050a8");
  const network = initial[6][0], schedule = initial[4];
  const config = digest(["bytes32", "bytes32", "bytes32", "bytes32", "uint64", "uint16", "uint16"],
    [tag("NativeShsConfig.v1"), network, initial[1], schedule[17], 288, 1, 1]);
  assert.equal(config, "0xbf41e3f30404715cab489017f0061c36bd74eaa6b69010307bf0b93728cfb1b8");
  const plan = digest(["bytes32", "bytes32", "bytes32"], [tag("RegisteredShsWindow.v1"), anchor, config]);
  return { network, schedule, config, plan };
}

// Open both records at the fixing checkpoint before each switch. The EVM
// independently reconstructs each list, grants and opening heads.
function registration(config, source, next, fields, bytes, day, count) {
  const [[[number, rosterRoot], , entries, rosterProof, registrationProof]] = coder.decode([setup], bytes);
  const slot = source.height + 24n;
  assert.deepEqual([number, rosterRoot, entries.length], [BigInt(day), next.rosterRoot, count]);
  assert.deepEqual([fields[12], fields[13]], [rosterRoot, slot]);
  const rows = [registrationProof, rosterProof].map((stateProof, index) => ({
    key: concat([index === 0 ? "0x0c28" : "0x0c17", toBeHex(day, 4)]), stateProof, member: true,
  }));
  const paths = verifyPaths(source, rows);
  const record = paths.get(rows[0].key).value;
  const roster = paths.get(rows[1].key).value;
  assert.equal(dataSlice(record, 0, 68), concat(["0x0c280001", config, rosterRoot]));
  assert.equal(dataSlice(record, 132), concat([toBeHex(count, 4), toBeHex(slot, 8), toBeHex(slot + 288n, 8)]));
  assert.equal(dataSlice(roster, 0, 36), concat(["0x0c170001", rosterRoot]));
  assert.equal(dataSlice(roster, 68, 72), toBeHex(count, 4));
  return { paths, day, slot, count, rosterRoot, totalWeight: BigInt(dataSlice(roster, 76, 84)) };
}

export function rotation() {
  const { network, schedule, config, plan } = prefix();
  const previous = read("prior", "092781b5635004ed888e4889ee41dc32e49f4a53ea0ff8e8c7a8f547984f475f");
  const [[first]] = coder.decode([prior + "[4]"], previous);
  const data = read("links", "f2cba2f4dd75f01dc772b6f16a9094820f539a8f01c43b5e1d8aa785ca4146fc");
  const [starts, epochs, updates] = coder.decode(["uint64[]", "uint64[]", "bytes[]"], data);
  assert.deepEqual([...starts], [264n, 552n, 584n]);
  assert.deepEqual([...epochs], [69n, 73n, 74n]);
  assert.deepEqual(updates.map(evidence => dataSlice(evidence, 0, 1)), ["0x01", "0x02", "0x03"]);
  const [[old]] = coder.decode([link], dataSlice(updates[0], 1));
  const [[, assignment, , [rotated]]] = coder.decode([carry], dataSlice(updates[1], 1));
  const [[last]] = coder.decode([link], dataSlice(updates[2], 1));
  const checkpoints = [first, old, rotated, last].map((point, i) => project(point, roots[i], 5));
  for (const point of checkpoints) {
    assert.equal(point.network, network);
    assert.equal(point.scheduleRoot, schedule[point.rule - 1]);
  }
  const [origin, before, after, end] = checkpoints;
  assert.equal(after.rosterRoot, end.rosterRoot);
  assert.notEqual(before.rosterRoot, after.rosterRoot);
  const one = read("day1", "9526b756e785fea2d57a46482ccadcdeb05cf72a8b63e0fc682ca622b57b5a28");
  const two = read("day2", "e80ad2d53122644eccfbedcd1c612dcc80a63135ebc75564fc9dfbee7dc43565");
  assert.equal(coder.encode([setup], [assignment]), hexlify(two));
  const duties = [
    registration(config, origin, before, first[0], one, 20747, 6),
    registration(config, before, after, old[0], two, 20748, 5),
  ];
  // Skip the signed frame array in this SHA-pinned ABI. Only two raw NIC
  // openings are supplied by the fixture. Neither can be reused at height 592.
  const suffix = read("suffix", "bfae691c68715f353a8c42e6d9212cbf6ad758541dd1c10fedb04da42de75faf");
  const [frameOffset, older, newer] = coder.decode(["uint256", "bytes", "bytes"], suffix);
  assert.equal(frameOffset, 96n);
  const claims = [readNic(before, older), readNic(after, newer)];
  const steps = updates.map((evidence, i) => {
    const from = checkpoints[i], target = checkpoints[i + 1];
    assert.deepEqual([from.height, target.epoch, target.height], [starts[i], epochs[i], epochs[i] * 8n]);
    return { from, target, evidence, claim: claims[i], duty: duties[i] };
  });
  return { plan, config, checkpoints, steps };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { plan, config, checkpoints, steps } = rotation();
  const [mode, height, extra] = process.argv.slice(2);
  if (mode === undefined) {
    console.log(decimalJSON({
      scope: "Synthetic local trial 03. Only the native verifier accepts checkpoints.",
      plan, config, start: checkpoints[0].blockRoot,
      steps: steps.map(({ from, target, evidence, claim, duty }) => {
        const call = delivery(evidence);
        return {
          from: from.height, to: target.height, blockRoot: target.blockRoot,
          advance: { bytes: dataLength(call.data), digest: call.digest },
          roster: duty && { day: duty.day, count: duty.count, slot: duty.slot, weight: duty.totalWeight },
          nic: claim && { key: claim.row.key, ...claim.nic, bytes: dataLength(claim.query.data),
            digest: keccak256(claim.query.data) },
        };
      }),
    }));
  } else {
    const step = steps.find(entry => String(entry.target.height) === height);
    assert.ok(step && !extra, "Use update, latest or proof followed by a target height");
    if (mode === "update") console.log(decimalJSON({ evidence: step.evidence }));
    else if (mode === "latest") console.log(bridgeAbi.encodeFunctionResult("latest", [step.target]));
    else {
      assert.ok(mode === "proof" && step.claim, "Proofs exist only for heights 552 and 584");
      console.log(decimalJSON(step.claim.row));
    }
  }
}
