import { copyFileSync, mkdirSync } from "node:fs";

/** Copy the local verifier and its readers to a separate Forge project. */
export function delayLab(name, contract) {
  const lab = new URL("../work/" + name + "/", import.meta.url);
  function copy(path, destination = path) {
    const out = new URL(destination, lab);
    mkdirSync(new URL(".", out), { recursive: true });
    copyFileSync(new URL("../../" + path, import.meta.url), out);
  }
  copy("foundry.toml");
  copy("sdk/test/" + contract + ".t.sol", "test/sdk/" + contract + ".t.sol");
  for (const file of ["Outbox", "StateV2", "r19/StateProof", "r19/WalletTdhReader", "r19/ICheckpoints"]) {
    copy("src/" + file + ".sol");
  }
  for (const file of ["CheckpointBls", "compact/CompactLink", "compact/LinkProofs", "compact/DelayedClock",
    "compact/DelayOpenings", "native/NativeBody", "native/NativeEvidence", "native/NativeFfg",
    "native/NativeRoster", "state/IStateBridge", "state/NativeHistory", "state/StateFacts"]) {
    copy("test/r19/" + file + ".sol");
  }
  return { lab, copy };
}
