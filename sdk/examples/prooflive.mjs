// The local prooflive devnet produced a positive Art total and a separate personal rating.
import { decimalJSON } from "../dist/index.js";
import { prooflive } from "./proofnic.mjs";

console.log(decimalJSON(prooflive()));
