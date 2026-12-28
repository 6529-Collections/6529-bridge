// The local host sends its own authenticated observations on stdin. No provider or signing keys.
import { readFileSync } from "node:fs";
import { decimalJSON, resumeRelayV29 } from "../dist/index.js";

try {
  const input = readFileSync(0, "utf8");
  if (input.length > 900000) throw new Error("Oversized V29 offer");
  const offer = JSON.parse(input);
  if (Object.keys(offer).sort().join(",") !== "initial,pins,preparation,recheck,stop") {
    throw new Error("Expected a single V29 offer");
  }
  const { pins, preparation, initial, recheck, stop } = offer;
  const result = await resumeRelayV29(pins, preparation, initial, () => recheck, stop);
  console.log(decimalJSON(result));
} catch (error) {
  const reason = error?.name === "Error" && !("code" in error) ? error.message : "Invalid V29 inputs";
  console.log(JSON.stringify({ status: "rejected", reason }));
  process.exitCode = 1;
}
