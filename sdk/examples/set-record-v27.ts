import {
  inspectSetRecordV27, readSetRecordSnapshotV27, verifySetRecordV27,
  type Hex, type SetRecordEvidence, type SetRecordTrieVerifier, type SetRecordV27Context,
} from "@6529/bridge-state";

/** The application pins the Ethereum header independently and supplies its trie reader. */
export async function previewRecordV27(context: SetRecordV27Context, proof: unknown,
  verifyTrie: SetRecordTrieVerifier, root: Hex, evidence: SetRecordEvidence) {
  const snapshot = await readSetRecordSnapshotV27(context, proof, verifyTrie);
  if (snapshot.stored !== null) {
    const inspection = inspectSetRecordV27(context, snapshot, root, evidence);
    return { status: "Already recorded at this block" as const, inspection };
  }
  return verifySetRecordV27(context, snapshot, root, evidence);
}
