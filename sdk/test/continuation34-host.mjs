// Offline integration driver for a host that independently authenticates both reads.
import { readFileSync } from "node:fs";
import { continuation34 } from "../dist/continuation34.js";
import { decimalJSON } from "../dist/types.js";

try {
  const { pin, preparation, initial, recheck, path } = JSON.parse(readFileSync(0, "utf8"));
  const job = continuation34(pin, preparation);
  const result = await job.plan(initial, () => recheck, path);
  process.stdout.write(decimalJSON(result) + "\n");
} catch {
  process.stderr.write("Rejected V34 continuation input\n");
  process.exitCode = 1;
}
