// Local timing subprocess. Expose only elapsed nanoseconds for the exact stale reply.
import { createHash } from "node:crypto";
import { createInterface } from "node:readline";
import { pathToFileURL } from "node:url";

const [modulePath, network, root, digest, expected] = process.argv.slice(2);
const { command } = await import(pathToFileURL(modulePath).href);
const args = ["freshness", "bundle", network, root, "232", "policy", "finalized", "observation", "snapshot", digest];
process.stdout.write("loaded\n");
for await (const line of createInterface({ input: process.stdin })) {
  const files = JSON.parse(line);
  const start = process.hrtime.bigint();
  const raw = command(args, name => files[name]);
  const ns = process.hrtime.bigint() - start;
  const hash = createHash("sha256").update(raw + "\n").digest("hex");
  if (hash !== expected || JSON.parse(raw).ready !== false) throw new Error("Unexpected SDK response");
  process.stdout.write(ns + "\n");
}
