// Test the built CLI in separate processes. Never execute Markdown.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { dataLength } from "ethers/utils";
import { keccak256 } from "ethers/crypto";

const cwd = fileURLToPath(new URL("../", import.meta.url));
const readme = readFileSync(join(cwd, "README.md"), "utf8");
const cli = "dist/cli.js";
assert.ok(existsSync(join(cwd, cli)), "Build the SDK first with npm run build in sdk/");

// Keep the trusted argument list independent of the proof producer and the README.
const net = "0x1f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b";
const root = "0x43a24b25662f90fc07125a0a3a0643610de3f0c4918561766504401e10076092";
const principal = "0xad87ebe496a9a9c5d7b32b38868f0ce869ddc381d8182c4af984b19ea00e8204";
const nic = "dist/proof.json " + net + " " + root + " 237";
const proposal = "0x388286353d121b2d395c7c665530372a6a308ddd2ea59e56b6a4e31b226b32e3";
const payload = "0x9a4ee0b3b3014bdb2de14884f35cb515bb214a08f441266cd5df7ca3da9785e8";
const record = "set-record dist/record-proof.json dist/record-pins.json " + proposal + " " + payload;
const art = "dist/positive.json 0xbba7d395f170bb143ba61667a68af37dead6985f574efdaeca43d4ded484bd26 " +
  "0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0 232";
const subject = "0x940a0704c52a8f434ac3bf7fa23e2135d8747c59 Art";
const rater = "0xf3744651484906864a7fac966ae12a306c44e4ab6dd28b3342817e4cb1b92d7a";
const stock = "0xa788d2f19a9775a2913fe5615822017bef82634742ba375cad0f7df77599336e";
const wallet = "0x7a108fa28e2ed10e39fbee919b8a36d829026ebd";
const shsKey = "0x070401c08bd623d2be33093dad3e6b4c9a76ae507231fe4d9c50a3b42930cf3aae5d9c02" + "00".repeat(32);
const scope = "0x7a5a391a0c0be8979efd9a9cea4f313f16bfe55b0fc6a52c93a15501c7e54927";
const commands = [
  "examples/proofnic.mjs > dist/proof.json",
  cli + " verify " + nic,
  cli + " fact " + nic + " nic " + principal,
  cli + " --help",
  "examples/set-record.mjs evidence 0 > dist/record-proof.json",
  "examples/set-record.mjs pins 0 > dist/record-pins.json",
  cli + " " + record + " 1792546500",
  "examples/prooflive.mjs > dist/positive.json",
  "examples/compact.mjs prooflive > dist/positive-update.json",
  cli + " profile " + art + " " + subject + " " + rater,
  cli + " app " + art + " enter " + subject + " dist/positive-update.json",
  "examples/compact.mjs > dist/update.json",
  cli + " update dist/update.json",
  "examples/clock-pair.mjs",
  "examples/clock-pair.mjs pair > dist/clock-pair.json",
  "examples/clock-pair.mjs window > dist/clock-window.json",
  cli + " pair dist/clock-pair.json " + stock +
    " 0x0fdf65d58f08509a2611c674a4269853843928a14b79a75bfd940f5c387d9b09 7 30000 dist/clock-window.json",
  "examples/clock-pair.mjs direct > dist/clock-direct.json",
  cli + " update dist/clock-direct.json",
  cli + " pair ../fixtures/r19/compact/empty-start.json 0xef72f355ca5fb2e91dfa29b59ddbf07b025fc90c0de8a77325918d5b3d4b2fb8 " +
    "0xc47a7cd1d9242318f1ca4c67c8b53cfdd71eb2a72fd55bcd8d2d8acf3c47df46 55 300000",
  "examples/delayed.mjs",
  "examples/delayed.mjs update > dist/delayed-update.json",
  cli + " update dist/delayed-update.json",
  "examples/delayed.mjs claim > dist/delayed-claim.json",
  cli + " fact dist/delayed-claim.json " + stock +
    " 0x64ea170e84b48a243d041b8c5587b810deb188ccd991de7a3c62aad3fd1c3e05 86 tdh " + wallet,
  "examples/handover.mjs",
  "examples/handover.mjs update 391 > dist/handover-update.json",
  cli + " update dist/handover-update.json",
  cli + " fact fixtures/handover/362.json " + stock +
    " 0xc5eff004323d37c1c5fdbe2632a2e7e6139f7b6c34fcf42c1ae17614482b57f5 362 tdh " + wallet,
  cli + " fact fixtures/handover/391.json " + stock +
    " 0x35f96f94510609bcd2903381ff3d04fe4f96b28ee8aa196b9f53e5523bb76c18 391 tdh " + wallet,
  ...["registered", "rotation"].flatMap(name => {
    const arg = name === "rotation" ? " 584" : "";
    const file = "examples/" + name + ".mjs";
    const base = "dist/" + name;
    return [
      file, file + " update" + arg + " > " + base + "-update.json",
      cli + " update " + base + "-update.json",
      file + " latest" + arg + " > " + base + "-latest.hex",
      file + " proof" + arg + " > " + base + "-proof.json",
      cli + " path " + base + "-proof.json " + base + "-latest.hex " + shsKey,
    ];
  }),
  "examples/recovery.mjs",
  ...["prepare", "prepare", "advance"].flatMap((kind, i) => [
    "examples/recovery.mjs " + (i+1) + " > dist/recovery-" + (i+1) + ".json",
    cli + " recover dist/recovery-" + (i+1) + ".json " + scope + " " + kind,
  ]),
  "examples/recovery.mjs latest > dist/recovery-latest.hex",
  "examples/recovery.mjs proof > dist/recovery-proof.json",
  cli + " path dist/recovery-proof.json dist/recovery-latest.hex 0x0c1a",
];

function checkDocs(markdown) {
  const lines = markdown.split(/\r?\n/);
  const actual = [];
  let shell = false;
  for (const [i, line] of lines.entries()) {
    if (/^```/.test(line)) shell = line.trim() === "```sh";
    if (!shell || !/^\s*node\s+(examples|dist)\//.test(line)) continue;
    const expected = commands[actual.length];
    assert.ok(expected && line.trim() === "node " + expected,
      "sdk/README.md:" + (i+1) + " changed command " + (actual.length+1) +
      ". Compare its arguments and pins with test/readme.mjs.");
    actual.push(i+1);
  }
  assert.equal(actual.length, commands.length, "Missing offline SDK README example");
  return actual;
}
const lines = checkDocs(readme);
assert.throws(() => checkDocs(readme.replace(root, net)), /changed command/);
assert.throws(() => checkDocs(readme.replace("node examples/proofnic.mjs", "node examples/missing.mjs")), /changed command/);

const scratch = mkdtempSync(join(tmpdir(), "sdk-readme-"));
const generated = new Map();
function run(args, expected = 0) {
  const [file, ...rest] = args.split(" ");
  const result = spawnSync(process.execPath, [file, ...rest.map(a => generated.get(a) ?? a)], {
    cwd, shell: false, encoding: "utf8", timeout: 30000, maxBuffer: 12 * 1024 * 1024,
    stdio: ["ignore", "pipe", "pipe"],
  });
  assert.ifError(result.error);
  assert.equal(result.status, expected, file + " " + (rest[0] ?? "") +
    " unexpected exit status. " + result.stderr.slice(0, 140));
  if (!expected) {
    assert.equal(result.stderr.length, 0, "Unexpected stderr");
    return result.stdout;
  }
  assert.equal(result.stdout.length, 0, "Refusal printed a result");
  assert.match(result.stderr, /^6529-state failed\. [^\r\n]+\. See --help\.\r?\n$/);
  return result.stderr;
}
function save(file, text) {
  assert.match(file, /^dist\/[\w-]+\.(json|hex)$/);
  const path = join(scratch, file.slice(5));
  writeFileSync(path, text, { flag: "wx" });
  generated.set(file, path);
}
function exercise(cmd) {
  const [args, output] = cmd.split(" > ");
  const text = run(args);
  if (output) save(output, text);
  if (args === cli + " --help") {
    assert.match(text, /runs offline/);
    assert.match(text, /independently authenticated checkpoint/);
    for (const verb of new Set(commands.filter(c => c.startsWith(cli + " ")).map(c => c.split(" ")[1]))) {
      if (verb !== "--help") assert.ok(text.includes("  " + verb + " "), "Missing help for " + verb);
    }
    return;
  }
  if (output?.endsWith(".hex")) {
    assert.match(text.trim(), /^0x(?:[0-9a-f]{2})+$/);
    return;
  }
  const value = JSON.parse(text);
  if (output) return;
  if (!args.startsWith(cli + " ")) {
    switch (args) {
      case "examples/clock-pair.mjs":
        assert.equal(value.lagMs, "240000");
        break;
      case "examples/delayed.mjs":
        assert.equal(value.selected.height, "688");
        assert.deepEqual(value.steps.map(s => s.slot), ["712", "720", "728"]);
        break;
      case "examples/handover.mjs":
        assert.deepEqual(value.steps.map(s => s.walletTDH), ["25663", "25663", "26444"]);
        break;
      case "examples/registered.mjs":
        assert.equal(value.target.height, "296");
        assert.equal(value.advance.bytes, 78500);
        break;
      case "examples/rotation.mjs":
        assert.deepEqual(value.steps.map(s => s.to), ["552", "584", "592"]);
        break;
      case "examples/recovery.mjs":
        assert.equal(value.scope, scope);
        assert.deepEqual(value.actions.map(a => a.next), ["prepare", "prepare", "advance", "complete"]);
        break;
      default: assert.fail("Missing example assertion");
    }
    return;
  }
  switch (args.split(" ")[1]) {
    case "verify":
      assert.equal(value.status, "Paths match supplied checkpoint");
      assert.equal(value.block.blockRoot, root);
      assert.equal(value.block.height, "1895");
      assert.equal(value.proofs.length, 12);
      break;
    case "fact":
      if (args.includes(" nic ")) assert.deepEqual(value.value, { score: "36", raters: "1" });
      else assert.equal(value.value.standing.walletTDH, args.includes("/391.") ? "26444" : "25663");
      break;
    case "set-record":
      assert.equal(value.usage, "unknown");
      assert.equal(value.value, "0");
      assert.equal(value.eventId, "0x9f85451926e5eb5454fa94002c37ad376db96dec024f2b7e1ca4a8220b7c1713");
      assert.notEqual(value.consumeData, value.inspectData);
      break;
    case "profile":
      assert.equal(value.nic.score, "36");
      assert.equal(value.aggregateRep.score, "17");
      assert.equal(value.category.total.score, "17");
      assert.equal(value.personal.value, "17");
      assert.equal(value.personal.updatedHeight, "1804");
      break;
    case "app":
      assert.equal(value.method, "advanceAndEnter");
      assert.equal(dataLength(value.data), 42340);
      break;
    case "pair":
      assert.equal(value.current.slot, args.includes("empty-start") ? "439" : "56");
      assert.equal(value.current.epoch, args.includes("empty-start") ? "55" : "7");
      break;
    case "update":
      assert.equal(value.route, "bridge");
      assert.equal(value.value, "0");
      assert.equal(keccak256(value.data), value.digest);
      break;
    case "recover":
      assert.equal(keccak256(value.data), value.digest);
      assert.equal(value.kind, args.split(" ").at(-1));
      break;
    case "path":
      assert.equal(value.key, args.split(" ").at(-1));
      assert.ok(value.value.startsWith(value.key.slice(0, 6)));
      if (value.key === shsKey) assert.equal(value.value, "0x07040001" + "00".repeat(15) + "24" + "00".repeat(7) + "01");
      break;
    default: assert.fail("Missing CLI assertion");
  }
}

function boundaries() {
  const query = args => JSON.parse(run(cli + " " + args));
  let refused = 0;
  function refuses(args, match) {
    const message = run(cli + " " + args, 1);
    assert.match(message, match);
    assert.ok(!message.includes("do-not-echo"), "Input leaked into a diagnostic");
    refused++;
  }
  for (const bad of [nic.replace(net, root), nic.replace(root, net), nic.replace(" 237", " 238")]) {
    refuses("verify " + bad, /Different source, block or epoch/);
  }
  assert.equal(query("inspect dist/proof.json").status, "Unverified finality and paths");
  assert.equal(query("fact " + nic + " rep " + principal + " all").value, null);
  const bundle = JSON.parse(readFileSync(generated.get("dist/proof.json"), "utf8"));
  const present = bundle.proofs.filter(path => path.member);
  save("dist/present.json", JSON.stringify({ ...bundle, proofs: present }));
  refuses("fact " + nic.replace("proof.json", "present.json") + " rep " + principal + " all", /No proof for this key/);
  save("dist/repeat.json", JSON.stringify({ ...bundle, proofs: [...present, present[0]] }));
  refuses("verify " + nic.replace("proof.json", "repeat.json"), /Duplicate key/);
  assert.equal(query(record + " 1792550999").usage, "unknown");
  refuses(record + " 1792551000", /Outside SetRecord validity window/);
  generated.set("dist/do-not-echo.json", join(scratch, "do-not-echo.json"));
  refuses("update dist/do-not-echo.json", /Unable to read or decode input/);
  save("dist/do-not-echo.json", '{"bad":"do-not-echo"');
  refuses("update dist/do-not-echo.json", /Unable to read or decode input/);
  save("dist/oversize.json", " ".repeat(9 * 1024 * 1024 + 1));
  refuses("inspect dist/oversize.json", /regular file up to 9 MiB/);
  save("dist/implicit.json", '{"evidence":"0x01","minRewardWei":"1"}');
  refuses("update dist/implicit.json", /Unexpected update field/);
  return refused;
}

try {
  for (const [i, cmd] of commands.entries()) {
    try { exercise(cmd); }
    catch (err) { throw new Error("sdk/README.md:" + lines[i] + " failed (" + cmd.split(" ").slice(0, 2).join(" ") + ")", {cause: err}); }
  }
  const refusals = boundaries();
  console.log("SDK README passed", commands.length, "commands and", refusals, "expected refusals.");
} finally {
  rmSync(scratch, { recursive: true, force: true });
}
