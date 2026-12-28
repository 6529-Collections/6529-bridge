# A record for each additional daily signature set

A local 6529chain application can keep a short daily record and ask an archive for the signatures. It needs both to verify an old day from scratch. Our two-term test checks what the archive has to keep, how the signing keys change and which TDH counts.

The Validator still checks its BLS certificate. The extra signatures come from disposable test keys. They do not alter block validity, vote weights, balances or control of an account. The [local contract](../../test/r19/sepolia/DailyLane.sol) starts with an independent digest of the first key assignments and the checked native days. The contract checks the extra signatures. It cannot authenticate a future roster or independently establish native or Ethereum finality.

## How the handover works

1. Sort the six native key fingerprints. Assign a different synchronized public key to each. Pin a digest covering the network, first day, eight-day term, ordered fingerprints and public key hashes.
2. Obtain the day's native certificate and verify the roster, grants and eligible weights independently. The trial used six full local checks per day. Its Ethereum inputs are synthetic.
3. For each day sign the day number and a digest. The digest covers the network, day, scheduled leaf, previous statement, full roster with weights, any next key commitment and the exact native day fields. The [Python reader](../../tools/r19/daily_lane.py) and Solidity verifier require the scheduled leaf in each supplied signature.
4. Only the eighth day can commit the next term. Day nine opens that commitment with six fresh keys. The old keys cannot return. Day sixteen ends the trial and closes the second set of keys.
5. Keep a 193-byte record. It contains the checkpoint, roster digest, signed statement, signed and eligible weights, signer bitmap, byte count and digest of the archived object. The next statement binds the previous statement digest. Different sufficient subsets can produce different receipts for the same statement without splitting the following day's duties.

The Python tests consider all 63 nonempty subsets on day 20,746. Four signers with weight 72,168 of 115,934 failed. Four with 82,861 passed. Exactly two thirds failed on a separate equal-weight example. Every denominator includes the entire eligible roster. These checks implement a proposed daily threshold. Block finality uses its own rule.

## Costs for 16 days

The [closed network fixture](../../fixtures/r19/daily-lane.abi) covers days 20,746 through 20,761. Each complete side object is 13,689 bytes, including six signatures. Sixteen objects occupy 219,024 bytes. Their retained records occupy 3,088 bytes. Storing an enrollment, the roster and its native evidence costs extra.

The [measurement](../../tools/r19/daily_lane_cost.py) sends the same statements to two fresh local Anvil instances. The second selects the heaviest sufficient subset each day. A second local sender delivers the first day of term two. Both runs check each stored receipt digest. The initial deployment on each used 1,812,562 gas under Prague.

| Shares sent | Count | Call bytes | Prague gas for updates | Amsterdam data floor |
| --- | ---: | ---: | ---: | ---: |
| All six per day | 96 | 240,704 | 9,474,897 | 15,645,056 |
| Four per day | 64 | 168,000 | 6,712,200 | 10,992,000 |

These exclude deployment from the update totals. The [Amsterdam calculation](settlement-window.md#what-a-sponsor-would-have-to-cover) is a lower bound for the input size under those assumptions. The experiment says nothing about the cost of proving the roster itself. Using the heaviest keys for a cost comparison confers no preference in enrollment or compensation.

## Repeat offline

Use the [pinned reference](synchronized-standing.md) as `REFERENCE`. The service pin includes all 16 checked day hashes. The enrollment pin identifies the initial public key assignments.

```sh
FILE=fixtures/r19/daily-lane.abi
PIN=73dda1803f0102ed5653e65305f395ceda233f9af9836bfb03dfb5216b454e0f
KEYS=1a361fd65cb9e3d8003790b655440153e102bab4b5b2b9bf5bf56c19098dfa43
python -B -m unittest tools.r19.daily_lane_test
python -B -m tools.r19.daily_lane_check "$FILE" "$PIN" "$KEYS" --reference "$REFERENCE"
forge test --offline -j 2 --match-path test/r19/sepolia/DailyLane.t.sol
python -B -m tools.r19.daily_lane_cost "$FILE" "$PIN" "$KEYS" --reference "$REFERENCE"
```

The schedule tests use an exact byte lookup for the shares. The separate reference command and contract test perform the cryptographic verification. For the original six-day exercise see [daily key renewal](daily-keys.md). For larger rosters see [proving measurements](prover-scale.md).

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
