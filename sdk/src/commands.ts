import { sha256 } from "ethers/crypto";
import { toUtf8Bytes } from "ethers/utils";
import { decodeLatest } from "./abi.js";
import { windowFile } from "./application-window.js";
import { activePrincipal, apps, categoryId, categoryRecord, facts, personalRating, ratingTotal, type Rating } from "./facts.js";
import { finalizedFreshness, quoteFreshness } from "./freshness.js";
import { inspectRecord, proofRequest, verifyBundle, verifyPaths, type VerifiedBundle } from "./proof.js";
import { delivery } from "./relay.js";
import { resumeRelayV29Files } from "./relay-v29.js";
import { advanceRecovery, prepareRecovery } from "./recovery.js";
import { verifyClockPair } from "./pair.js";
import { verifySetRecordFiles } from "./set-record.js";
import { verifySetRecordV27Files } from "./set-record-v27.js";
import { parseOpening, walletOpening, walletStanding } from "./tdh.js";
import { AGGREGATE_REP, check, decimalJSON, hex, identifier, object, uint } from "./types.js";

const HELP = [
  "6529-state runs offline. It has no key store or RPC connection.",
  "  use-window FILE                                   Compare the inclusion and use times against local limits",
  "  inspect FILE                                      Read untrusted record metadata",
  "  verify FILE NETWORK ROOT EPOCH                     Check every state path",
  "  path PROOF LATEST KEY                              Check one path at an accepted checkpoint",
  "  set-record FILE PINS PROPOSAL PAYLOAD DESTINATION_SECONDS  Check the local Rule 20 authorization",
  "  set-record-v27 FILE CONTEXT SNAPSHOT SHA256 ROOT  Check the unused local V27 record against host pins",
  "  pair FILE NETWORK ROOT EPOCH SLOT_MS [WINDOW]      Check a prior record against pinned current",
  "  freshness FILE NETWORK ROOT EPOCH POLICY quote CLOCK  Estimate remaining time only",
  "  freshness FILE NETWORK ROOT EPOCH POLICY finalized CLOCK SNAPSHOT SHA256",
  "      Check age at an independently authenticated finalized destination snapshot.",
  "  profile FILE NETWORK ROOT EPOCH WALLET NAME [RATER]  Read TDH, NIC and REP",
  "  app FILE NETWORK ROOT EPOCH enter WALLET NAME [UPDATE]  Encode category admission",
  "  app FILE NETWORK ROOT EPOCH mint WALLET [UPDATE]     Encode a TDH mint",
  "  fact FILE NETWORK ROOT EPOCH value KEY             Encode StateFacts.value",
  "  fact FILE NETWORK ROOT EPOCH identity WALLET       Encode the active identity check",
  "  fact FILE NETWORK ROOT EPOCH nic PRINCIPAL         Read the stored NIC total",
  "  fact FILE NETWORK ROOT EPOCH rep PRINCIPAL ID|all  Read a REP total",
  "  fact FILE NETWORK ROOT EPOCH tdh WALLET            Check a wallet opening",
  "  request NETWORK ROOT KEY...                        Prepare a page of up to four keys",
  "  opening FILE WALLET                                Build an opening from ordered wallets",
  "  category NAME                                      Resolve a REP category ID",
  "  latest FILE                                        Decode hex output of latest()",
  "  update FILE                                        Encode direct checkpoint delivery",
  "  recover FILE SCOPE prepare|advance                 Encode one local recovery step",
  "  relay-v29 PREPARE PINS INITIAL RECHECK STOP        Reconstruct one local V29 continuation",
  "NAME is the category name. UPDATE is a JSON file of direct verifier evidence.",
  "LATEST is the independent hex response from the pinned bridge's latest() call.",
  "WINDOW contains the host's replay tip, native time and age limits.",
  "For set-record, PINS contains the trusted archive observation commitment and source configuration.",
  "For relay-v29, PINS selects the local controller, schedule and roots. Recheck current progress before use.",
  "POLICY and CLOCK are application JSON files. Pin SNAPSHOT's exact UTF-8 text independently.",
  "NETWORK, ROOT and EPOCH must come from an independently authenticated checkpoint.",
].join("\n");

function fact(bundle: VerifiedBundle, leaf: unknown, params: string[]) {
  const [kind, address, category] = params;
  if (kind === "value" && params.length === 2) {
    const key = hex(address, 2, 128);
    return { data: facts.value(bundle, key).data, value: bundle.get(key).value };
  }
  if (kind === "identity" && params.length === 2) {
    const wallet = identifier(address, 20);
    return { data: facts.identity(bundle, wallet).data, value: activePrincipal(bundle, wallet) };
  }
  if ((kind === "nic" && params.length === 2) || (kind === "rep" && params.length === 3)) {
    const principal = identifier(address);
    const rating: Rating = kind === "nic" ? { matter: "nic" }
      : { matter: "rep", category: category === "all" ? AGGREGATE_REP : identifier(category) };
    return { data: facts.rating(bundle, principal, rating).data, value: ratingTotal(bundle, principal, rating) };
  }
  if (kind === "tdh" && params.length === 2) {
    const wallet = identifier(address, 20);
    const opening = parseOpening(leaf);
    return { data: facts.walletTdh(bundle, wallet, opening).data, value: walletStanding(bundle, wallet, opening) };
  }
  throw new Error("Invalid fact arguments");
}

function profile(bundle: VerifiedBundle, leaf: unknown, params: string[]) {
  const [address, name, rater] = params;
  check((params.length === 2 || params.length === 3) && name, "Expected wallet, category and optional rater");
  const wallet = identifier(address, 20);
  const principal = activePrincipal(bundle, wallet);
  check(principal, "Wallet is unbound");
  const id = categoryId(name);
  const category = { matter: "rep", category: id } as const;
  return {
    block: bundle.block, wallet, principal, tdh: walletStanding(bundle, wallet, parseOpening(leaf)),
    nic: ratingTotal(bundle, principal, { matter: "nic" }),
    aggregateRep: ratingTotal(bundle, principal, { matter: "rep", category: AGGREGATE_REP }),
    category: { id, record: categoryRecord(bundle, id), total: ratingTotal(bundle, principal, category) },
    ...(rater !== undefined && {
      rater: identifier(rater), personal: personalRating(bundle, identifier(rater), principal, category),
    }),
  };
}

function app(bundle: VerifiedBundle, leaf: unknown, params: string[], read: (path: string) => string) {
  const [kind, address, name] = params;
  check(kind === "mint" || kind === "enter", "Expected mint or enter");
  const minimum = kind === "mint" ? 2 : 3;
  check(params.length === minimum || params.length === minimum + 1, "Invalid application arguments");
  const wallet = identifier(address, 20);
  const file = params[minimum];
  let evidence: ReturnType<typeof hex> = "0x";
  if (file !== undefined) {
    const input = object(JSON.parse(read(file)));
    check(Object.keys(input).every(key => key === "evidence"), "Expected direct evidence only");
    evidence = hex(input.evidence, 1, 4 * 1024 * 1024);
  }
  const { blockRoot } = bundle.block;
  if (kind === "mint") return { method: kind, wallet, blockRoot, data: apps.mint(bundle, wallet, parseOpening(leaf), evidence) };
  const category = categoryId(name!);
  const call = evidence === "0x" ? { method: kind, data: apps.enter(bundle, wallet, category) }
    : { method: "advanceAndEnter", data: apps.advanceAndEnter(bundle, wallet, category, evidence) };
  return { ...call, wallet, blockRoot, category };
}

export function command(args: string[], read: (path: string) => string): string {
  const [action, ...params] = args;
  const json = () => object(JSON.parse(read(params[0]!)));
  switch (action) {
    case undefined:
    case "--help":
    case "-h":
      return HELP;
    case "category":
      check(params.length === 1, "Expected a single category name");
      return decimalJSON({ category: categoryId(params[0]!) });
    case "request": {
      const [network, root, ...keys] = params;
      return decimalJSON(proofRequest(identifier(network), identifier(root), keys.map(k => hex(k, 2, 128))));
    }
    case "use-window":
      check(params.length === 1, "Expected one application clock file");
      return decimalJSON(windowFile(json()));
    case "inspect":
      check(params.length === 1, "Expected one bundle");
      return decimalJSON({ status: "Unverified finality and paths", block: inspectRecord(json().record) });
    case "set-record": {
      check(params.length === 5, "Expected evidence, pins, proposal, payload and destination seconds");
      const [, pins, proposal, payload, seconds] = params;
      return decimalJSON(verifySetRecordFiles(JSON.parse(read(pins!)), json(),
        identifier(proposal), identifier(payload), uint(seconds)));
    }
    case "set-record-v27": {
      check(params.length === 5, "Expected evidence, host context, host snapshot, its SHA-256 and source root");
      const [, context, snapshot, digest, root] = params;
      return decimalJSON(verifySetRecordV27Files(read(snapshot!), identifier(digest),
        JSON.parse(read(context!)), identifier(root), json()));
    }
    case "freshness": {
      const [, network, root, epoch, policyFile, mode, clockFile, snapshot, digest] = params;
      check((mode === "quote" && params.length === 7) || (mode === "finalized" && params.length === 9),
        "Expected quote or finalized with an independent snapshot pin");
      const pin = { network: identifier(network), blockRoot: identifier(root), epoch: uint(epoch) };
      const policy = JSON.parse(read(policyFile!)), clock = JSON.parse(read(clockFile!));
      if (mode === "quote") return decimalJSON(quoteFreshness(pin, json(), policy, clock));
      const text = read(snapshot!);
      check(sha256(toUtf8Bytes(text)) === identifier(digest), "Different finalized snapshot");
      return decimalJSON(finalizedFreshness(pin, json(), policy, clock, JSON.parse(text)));
    }
    case "pair": {
      check(params.length === 5 || params.length === 6, "Expected current pins, slot length and optional window");
      const [, network, root, epoch, duration, fileName] = params;
      const slotMs = Number(uint(duration, 32));
      check(slotMs === 30000 || slotMs === 300000, "Unsupported slot length");
      const window = fileName === undefined ? undefined : object(JSON.parse(read(fileName)));
      if (window) check(Object.keys(window).every(key => [
        "nativeMs", "tipSlot", "maxLagMs", "maxSupportAgeMs", "maxAgeMs",
      ].includes(key)), "Unexpected window field");
      const file = json();
      check(Object.keys(file).length === 3, "Expected only earlier, current and path");
      const { proof, ...result } = verifyClockPair({
        network: identifier(network), blockRoot: identifier(root), epoch: uint(epoch), slotMs,
      }, {
        earlier: hex(file.earlier, 1042, 1242), current: hex(file.current, 1042, 1242),
        path: hex(file.path, 167, 167 + 64 * 32),
      }, window && {
        nativeMs: uint(window.nativeMs), tipSlot: uint(window.tipSlot), maxLagMs: uint(window.maxLagMs),
        maxSupportAgeMs: uint(window.maxSupportAgeMs),
        ...(window.maxAgeMs === undefined ? {} : { maxAgeMs: uint(window.maxAgeMs) }),
      });
      return decimalJSON({ status: "Ancestry verified against supplied current checkpoint",
        ...result, siblingCount: proof.siblings.length });
    }
    case "path": {
      check(params.length === 3, "Expected proof, latest() result and exact key");
      const key = hex(params[2], 2, 128);
      const block = decodeLatest(read(params[1]!).trim());
      const paths = verifyPaths(block, [json()], [key]);
      return decimalJSON({ blockRoot: block.blockRoot, key, value: paths.get(key).value, data: facts.value(paths, key).data });
    }
    case "verify":
    case "app":
    case "profile":
    case "fact": {
      check(action === "verify" ? params.length === 4 : params.length > 4, "Expected bundle, network, root and epoch");
      const [, network, root, epoch] = params;
      const bundle = json();
      const block = inspectRecord(bundle.record);
      check(block.network === identifier(network) && block.blockRoot === identifier(root)
        && block.epoch === uint(epoch), "Different source, block or epoch");
      const verified = verifyBundle(block, bundle);
      if (action === "app") return decimalJSON(app(verified, bundle.leaf, params.slice(4), read));
      if (action === "profile") return decimalJSON(profile(verified, bundle.leaf, params.slice(4)));
      if (action === "fact") {
        return decimalJSON({ blockRoot: block.blockRoot, ...fact(verified, bundle.leaf, params.slice(4)) });
      }
      return decimalJSON({ status: "Paths match supplied checkpoint", block,
        proofs: verified.proofs.map(({ key, member }) => ({ key, member })) });
    }
    case "latest":
      check(params.length === 1, "Expected the latest() return bytes");
      return decimalJSON(decodeLatest(read(params[0]!).trim()));
    case "opening": {
      check(params.length === 2, "Expected ordered wallet file and wallet");
      const rows = JSON.parse(read(params[0]!));
      check(Array.isArray(rows), "Expected ordered list");
      return decimalJSON(walletOpening(rows, identifier(params[1], 20)));
    }
    case "relay-v29": {
      check(params.length === 5, "Expected V29 preparation, pins, initial read, recheck and stop");
      const [, pins, initial, recheck, stop] = params;
      check(initial !== recheck, "Supply a separate V29 recheck");
      return decimalJSON(resumeRelayV29Files(JSON.parse(read(pins!)), json(), JSON.parse(read(initial!)),
        () => JSON.parse(read(recheck!)), stop));
    }
    case "recover": {
      const [, scope, kind] = params;
      check(params.length === 3 && (kind === "prepare" || kind === "advance"),
        "Expected one compact link, live scope and prepare or advance");
      const req = json();
      check(Object.keys(req).length === 1, "Expected a single link field");
      const link = hex(req.link, 96, 4 * 1024 * 1024);
      const encodeStep = kind === "prepare" ? prepareRecovery : advanceRecovery;
      return decimalJSON(encodeStep(identifier(scope), link));
    }
    case "update": {
      check(params.length === 1, "Expected one update request");
      const req = json();
      check(Object.keys(req).every(k => k === "evidence"), "Unexpected update field");
      const evidence = hex(req.evidence, 1, 4 * 1024 * 1024);
      return decimalJSON({ route: "bridge", ...delivery(evidence) });
    }
    default:
      throw new Error("Unknown command");
  }
}
