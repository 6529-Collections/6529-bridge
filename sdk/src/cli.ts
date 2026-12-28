#!/usr/bin/env node
import { readFileSync, statSync } from "node:fs";
import { command } from "./commands.js";

function read(path: string): string {
  const info = statSync(path);
  if (!info.isFile() || info.size > 9 * 1024 * 1024) throw new Error("Expected a regular file up to 9 MiB");
  return readFileSync(path, "utf8").replace(/^\uFEFF/, "");
}

try {
  console.log(command(process.argv.slice(2), read));
} catch (error) {
  // Do not echo JSON, command arguments, or provider data on errors.
  const message = error instanceof Error && error.name === "Error" && !("code" in error)
    ? error.message : "Unable to read or decode input";
  console.error("6529-state failed. " + message + ". See --help.");
  process.exitCode = 1;
}
