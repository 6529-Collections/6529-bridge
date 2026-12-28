import { keccak256 } from "ethers/crypto";
import { bridgeAbi, encode } from "./abi.js";
import { check, hex, type Hex } from "./types.js";

/** Evidence is opaque to a sender. Only the selected verifier interprets its format. */
export function delivery(evidence: Hex) {
  check(arguments.length === 1, "Expected direct delivery only");
  const bytes = hex(evidence, 1, 4 * 1024 * 1024);
  const data = encode(bridgeAbi, "advance", [bytes]);
  return { data, digest: keccak256(data) as Hex, value: 0n };
}
