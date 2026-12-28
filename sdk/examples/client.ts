import {
  AGGREGATE_REP, appliedCycle, apps, boundPrincipal, Bridge, categoryId, facts, keys, proofPage,
  recoveryRoute, retrieve, verifyClockPair,
  type ClockPair, type ClockPairPin, type ClockWindow,
  type Checkpoint, type FeeCaps, type Hex, type Opening, type ProofSource,
  type RecoveryRoute, type Snapshot, type VerifiedBundle,
} from "@6529/bridge-state";

/** An independent operator can answer queries from its own verified files. */
export function archiveSource(archive: VerifiedBundle): ProofSource {
  return async request => proofPage(archive, request);
}

/**
 * The application chooses its own freshness policy. All reads below use the same snapshot.
 * A missing proof or an inactive person rejects the read. An absent rating returns null.
 */
export async function profile(
  snapshot: Snapshot, source: ProofSource, wallet: Hex, opening: Opening, categoryName: string,
) {
  const { state } = snapshot;
  const binding = keys.binding(wallet);
  const first = await retrieve(state, [binding, keys.meta], source);
  const principal = boundPrincipal(first, wallet);
  if (!principal) return null;

  const day = appliedCycle(first);
  const nic = { matter: "nic" } as const;
  const category = categoryId(categoryName);
  const rep = { matter: "rep", category } as const;
  const all = { matter: "rep", category: AGGREGATE_REP } as const;
  const bundle = await retrieve(state, [
    binding, keys.person(principal), keys.meta, keys.day(day), keys.rating(principal, nic), keys.rating(principal, rep),
    keys.rating(principal, all),
  ], source);

  const active = await snapshot.read(facts.identity(bundle, wallet));
  if (active !== principal) throw new Error("Different principal");
  const [tdh, total, categoryRep, aggregateRep] = await Promise.all([
    snapshot.read(facts.walletTdh(bundle, wallet, opening)),
    snapshot.read(facts.rating(bundle, principal, nic)),
    snapshot.read(facts.rating(bundle, principal, rep)),
    snapshot.read(facts.rating(bundle, principal, all)),
  ]);
  return { blockRoot: state.blockRoot, nativeTimeMs: state.nativeTimeMs, principal, tdh, nic: total,
    category, categoryRep, aggregateRep };
}

/** Each payload is for the corresponding application. The caller chooses and pins its destination. */
export function prepareMint(bundle: VerifiedBundle, wallet: Hex, opening: Opening, evidence: Hex = "0x") {
  return apps.mint(bundle, wallet, opening, evidence);
}

export function prepareEntry(bundle: VerifiedBundle, wallet: Hex, categoryName: string, evidence: Hex = "0x") {
  const id = categoryId(categoryName);
  return evidence === "0x" ? apps.enter(bundle, wallet, id) : apps.advanceAndEnter(bundle, wallet, id, evidence);
}

export function prepareExhibit(bundle: VerifiedBundle, proposal: Hex) {
  return apps.open(bundle, proposal);
}

/** Run again after each call, even when another operator sent it. This reads only. */
export async function resumeRecovery(bridge: Bridge, request: RecoveryRoute) {
  const route = recoveryRoute(request);
  return route.next(await bridge.recovery(route.days));
}

/** Only request a simulation. A caller may separately authorize Bridge.submit after reviewing costs. */
export async function previewRelay(
  bridge: Bridge, operator: Hex, target: Checkpoint, evidence: Hex, caps: FeeCaps,
) {
  const { state: from } = await bridge.snapshot("latest");
  return bridge.preview({ operator, from, target, evidence }, caps);
}

/** Bind the local simulation to E. The host independently observes C and the replay clock. */
export async function previewClockPair(
  bridge: Bridge, operator: Hex, pin: ClockPairPin, pair: ClockPair, window: ClockWindow,
  evidence: Hex, caps: FeeCaps,
) {
  if (bridge.deployment.chainId !== 31337n) throw new Error("Local replay only");
  const { earlier } = verifyClockPair(pin, pair, window);
  return previewRelay(bridge, operator, earlier, evidence, caps);
}
