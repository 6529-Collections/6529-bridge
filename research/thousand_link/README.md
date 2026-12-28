# Checking a finalized block with 1,000 synthetic validators

[ThousandLink](ThousandLink.sol) checks one update on local chain 31337. Anyone can relay the evidence. Only the source validators can give the selected state authority through their ordinary votes.

## Build and test offline

Use Foundry 1.7.1 with Solidity 0.8.37 already installed. Run these commands in a POSIX shell from the repository root.

```sh
forge build --offline --no-cache -j 2 research/thousand_link/ThousandLink.sol
FOUNDRY_TEST=research/thousand_link forge test --offline --no-cache -j 2 --fuzz-seed 0x6529 --match-contract ThousandCodecTest
```

The reader artifact is `work/foundry-out/ThousandLink.sol/ThousandLink.json`. The [codec tests](ThousandCodec.t.sol) check how voter order, the bitmap and the ordered signature hashes affect the block root. They use arbitrary bytes and require no keys. For a signed replay, prepare the [prefix verifier](../thousand_prefix/README.md) and complete [role registration](../thousand_roles/README.md). Then use the [closed inputs](../thousand_input/README.md).

## What the reader checks

1. **Start at slot 264.** The old BLS electorate finalized this block. It commits to the next roster and the trial key registration. The constructor checks that the prefix reached 287 and that all ten role pages match the authorized roster. Check the initial source, deployed code and constructor inputs independently. The bootstrap hash binds the domain `6529.ThousandLink.v1`, the prefix plan, the role manifest and both verifier code hashes.
2. **Connect the selected block to the signed history.** `begin` opens blocks 264 and 287 in the history at 296. It then opens 296 and 304 in the history at 311. [State proofs](ThousandOpenings.sol) at 311 supply the finality record, participation and randomness. These checks prepare the next step. A history path alone cannot establish finality.
3. **Check each block from 312 through 320.** `openFrame` checks the selected proposer, RANDAO opening and signature, parent, transaction history, grouped vote body and signed header. It compares the computed finality record with the record in that state. At each epoch boundary the reader applies the native rules before counting votes carried into the new epoch. Those votes cannot raise the preceding tally.
4. **Verify every included vote.** `votes` checks consecutive slices against the complete ordered list and the hashes in the signed header. It checks each signature against the assigned key, physical leaf, duty slot, parent, source and target. Each active validator receives weight at most once per epoch. The next block waits for all signatures and the exact expected weight.

A replacement relay reads `progress(head)` and continues at the verified count. A complete frame can serve as a parent. Only `latest()` reports the accepted state. It stays at 264 until the last slice for 320 passes, then reports **296**. A caller can use `advance` with the final slice and check a separate state claim in the same transaction. A revert rolls back both.

## Assumptions

Block 312 records the finality of 296. The reader checks that the votes for 312 justify it at the next transition. It relies on enough honest voters checking the source execution before voting. It does not replay every application transaction. The source uses an experimental key registration, short hash-based signature keys and a projected state.

The trial requires a block in every slot, an all-active roster, one shared vote statement per block and inclusion in the next slot. Only the lowest assigned voter at slot 311 is absent. Other histories need separate verification. This experiment grants no authority over assets.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
