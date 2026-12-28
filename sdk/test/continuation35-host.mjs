// One offline test offer. The host authenticates deployment code, public preparation logs and both reads.
import { readFileSync } from "node:fs";
import { planContinuation, decimalJSON } from "../dist/index.js";

try {
  // The lab selects the deployment before reading any relay offer.
  const version = Number(process.argv[2] ?? 35);
  const { pin, preparation, initial, recheck, path } = JSON.parse(readFileSync(0, "utf8"));
  const job = planContinuation(version, pin, preparation);
  process.stdout.write(decimalJSON(await job.plan(initial, () => recheck, path)) + "\n");
} catch {
  process.stderr.write("Rejected continuation input\n");
  process.exitCode = 1;
}
