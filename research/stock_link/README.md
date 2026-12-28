# Separate daily handovers from checkpoint publication

This local experiment extends the [30-second delayed verifier](../../test/r19/compact/DelayedClock.sol) for the sealed stock6529y history. Anyone can prove the next handover. A successful preparation records the authority needed for the next day and leaves the public checkpoint unchanged. A different caller can publish a shorter verified path and still use those authorities later.

## Reproduce

Use Python with the [repository dependencies](../../requirements-ci.lock), Foundry 1.7.1 and a cached Solidity 0.8.37 compiler. Run from the checkout root. Choose a fresh `WORK` outside the checkout and the input directory. Set `PUBLIC` to the closed synthetic stock6529y export containing the tip at slot 20,232.

```sh
python -B -m research.stock_link "$WORK" --stock "$PUBLIC"
```

Omit `--stock` to compile without an archive. Use `--test` to run the four local window and calendar checks alone. The signed replay includes those checks plus two interruption tests. All builds use offline mode and two jobs. The verifier accepts only chain ID 31337. The experiment uses no live node or signing keys.

The [builder](build.py) normalizes CRLF to LF and checks [source hashes](sources.json) before generating Solidity in the new directory. The compact import contains only its original `Start` and `Point` definitions. The [memory roster transformation](../long_slim/build.py) keeps key, point, weight, flag and roster commitment checks. The builder verifies the four changed source hashes and [four creation and runtime code pairs](build.json). NativeEvidence and NativeBody retain their previous bytecode. The runtime hashes in the build file cover compiler templates before constructor substitution.

The generated artifacts are under `WORK/work/foundry-out`. The generated verifier has 43,762 bytes of creation code before arguments, 45,618 bytes including the pinned arguments and 22,313 bytes of deployed code. The opening helper has 10,307 bytes of deployed code. Each constructor and runtime fits the ordinary Prague size limits.

## Separate stock6529z genesis

Use another fresh directory `Z_WORK` to compile against the [independently pinned Z tuple](../stock_windows/origins.py).

```sh
python -B -m research.stock_link "$Z_WORK" --profile z --test
```

The default remains stock6529y. The builder changes only the constructor's single genesis digest. The [Z pins](build-z.json) replace the derived DelayedClock source hash and creation code hash for this build. It checks the original [compiler template and helper hashes](build.json) without changes. The constructor still fixes the network and bootstrap in deployed code. These initialized values differ between profiles.

Use `build(work, profile="z")` to return the separate artifact directory. Use the [matching evidence reader](../stock_windows/README.md) with the same profile for Z links. The `--stock` interruption test requires Y and refuses to combine with Z. Both builds use chain 31337 and identical calendar limits. The four local checks exercise window logic and calendar bounds. Signed acceptance requires a separate replay with the matching genesis.

## Authority and continuity

The constructor pins the new genesis tuple and the code hash of DelayOpenings. The annual clock runs from slot zero through 1,054,152 inclusive. Each day has 2,880 slots of 30 seconds. Rules 1 through 18 take effect on their respective days, then rule 18 stays in effect. Every state must match its activated schedule root. At and after slot offset 2,640 a state must name the next roster and its exact first slot.

Both `prepare(bytes)` and `advance(bytes)` take the ABI encoding of a single delayed link. The [encoder](../stock_recovery/builder.py) appends one field, `bytes priorAncestry`, after the signed suffix. The [wrapper](dispatch.sol.in) selects the operation and calls the same verifier. Only the verifier can invoke that internal entry point.

For a candidate E the existing two history proofs connect the published checkpoint A to E and E to the actual parent P of the target. These remain required on every call. The stored origin of E's voting roster is a separate ancestor. The opening helper takes that origin's root and height from the verifier. When they match A, the extra field must be empty. Otherwise the field must authenticate this exact origin under E's transaction history. The helper checks the selected state commitment and uses the verifier's network for both paths. A caller cannot supply a substitute origin.

Preparation requires a fresh successor root and the exact authorized old roster. The signed target T must already have finalized E. The verifier checks the native transition at T and counts included votes on T. It stops at the first sufficient transition into T+1 or T+2, before admitting the votes in that transition's block H. The selected state, parent and every signed frame must agree on the announced next root. All evidence through H must stay on the old roster day. The new roster never authorizes itself.

A successful handover records the next root and the authorizing block's root, height and epoch. A repeated preparation reverts. A publication can also establish a previously unknown successor. It must agree with any earlier authorization and cannot replace its origin. Only publication updates `latest()` and emits `Advanced`. The `Authorized` event records a voting authority and gives no authority over claims or settlement.

## Participation and storage

The verifier requires the complete current list every time. It retains the first checked roster root and ordered key IDs for each voting day. The [three proposer windows](participation.sol.in) use the six native participation records from T−7 through T−2. Each observation commits to the bitmap size and bits. Repeated observations must agree. A window crossing midnight uses historical key IDs to map votes into the current order. The proposer calculation uses current weights, account ordering, the retention floor and the native backup rules.

The verifier stores one ID word per key, one list length and one installed root per opened day. Each new authorization adds three words including the first origin. From rule 3 a link can introduce at most six previously unseen participation commitments. Storage grows within the finite calendar. There is no eviction of prior days. The underlying rules still require an available prior roster and its complete preimages.

## Interruption tests and limits

The [signed test](Interruption.t.sol.in) uses the [pinned payloads](fixtures.json) reconstructed from slot 20,232. Seven callers prepare seven successive authorities from genesis. The last preparation realizes E2490 at T2493 and needs the second transition at H2495. Another caller publishes day 1 at height 2,880. All seven authorizations and their original certificates remain unchanged.

The contract rejects a repeated preparation, the stale publication proof built from genesis and a fresh proof omitting its prior authority path. A later caller then publishes day 7 at height 20,160 with the updated ancestry. The second test publishes height 2,640 directly, then advances to height 2,880. The first publication is also the exact roster origin. Supplying a redundant authority path reverts.

The [window tests](Window.t.sol.in) use the generated function bodies with synthetic ID lists. They cover all three masks, removed and introduced keys, prior bitmap bounds, active weight, contradictory observations and the last permitted slot. These tests exercise index changes independently of the signed fixture.

The experiment assumes native finality safety, independently pinned genesis and at least one fully validating honest signer in each counted endorsement. It does not execute the full native state transition. Unsupported delays, missing preimages and evidence spanning a day boundary can prevent progress. The tests cover the first seven handovers. The full year remains untested in this suite. Forge test gas spans multiple calls. Use separate local receipts for transaction costs.

[Long interruptions](../continuity.md#long-interruptions) · [Research index](../README.md)
