# Reuse checked BLS public keys

This local trial compares three ways to verify the same nine ballots from the same native history. Each reader starts from its own pinned synthetic genesis. The [original](../../test/r19/scale/UnitLink.sol) decodes the participants' keys for each ballot. [PageVote](../scale_points/README.md) stores checked public points in immutable pages. [FastVote](../scale_fast/README.md) also uses the [size-aware draw](../scale_draw/README.md) and a cheaper addition path for counts of zero and one. Other counts retain the full multiscalar multiplication check.

All three enforce the same native weights, strict threshold and participation rules for the selected link. The local contract advances once, to height 48. An application opens the finality record under the new root. Its subject is the earlier checkpoint named in that record. Neither the application nor a page of keys establishes native finality on its own.

## Reproduce

Follow the [repository setup](../../docs/testing/approach.md#reproduce). Run the first two checks without a separate history. They consume the [portable capsule](../../fixtures/r19/compact/scale-1000.abi), which has SHA-256 `9a098425c4f83d5b54d444d76b3f76a740582c9bbe3589daed07d284a02f7750`.

```sh
python -B -m unittest -v undefined
forge test --offline -j 2 --match-path 'test/r19/scale/*' --out work/scale-review --cache-path work/scale-review-cache
```

The full comparison also needs the original signed 72-block export, including the roster, profile and proofs. Set `ARCHIVE` to its directory and `RUN` to an empty directory outside the checkout. Use the same archive throughout. The cache builds each require a new directory. Each command starts a fresh local chain when it needs one.

```sh
forge build --offline -j 2 test/r19/scale/UnitLink.sol test/r19/state/StateFacts.sol --out work/scale-replay --cache-path work/scale-replay-cache
python -B -m tools.r19.scale_link "$ARCHIVE" work/scale-replay "$RUN/scale-reference.json" --proof "$RUN/scale-1000.abi"
python -B -m research.scale_cached "$ARCHIVE" "$RUN/scale-reference.json" "$RUN/scale-page.json" --build "$RUN/scale-page"
python -B -m research.scale_cached "$ARCHIVE" "$RUN/scale-reference.json" "$RUN/scale-fast.json" --build "$RUN/scale-fast" --fast
```

The computed capsule above matches the checked-in one only on the 1,000-key history. The other trials use 11,781 keys, or 13,796 keys from 6,898 two-key wallets. Each requires its own initial list. The [comparison](../population_budget/README.md) reports deployment, enrollment and update gas separately. At 1,000 keys FastVote spent 10,677,822 gas on the work specific to the update and 76,963,246 in total to reach it. Repeating that update cost assumes reuse of the original pages. Changing the roster requires another authorization. New keys need new pages.

[Validator set costs](../continuity.md#validator-set-costs) · [Research index](../README.md)
