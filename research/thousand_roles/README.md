# Role registration for 1,000 synthetic validators

[ThousandDuties](ThousandDuties.sol) checks key assignments and signatures in a local simulation on chain 31337. The old electorate authorizes the keys through its ordinary votes. A relayer can submit public evidence. The contract has no owner or signing role.

## Key registration authority

The caller must independently check the BLS verifier, bootstrap and deployment. The [prefix replay](../thousand_prefix/replay.py) checks the signed history through slot 287. The old electorate finalized the state at slot 264 in the transition at slot 280. That state commits to the next roster and the trial registration record.

The native trial added an experimental registration write at slot 264. The replay checks the resulting signed state. It assumes the validators enforced the enrollment rules. The public client has no such activation.

## How enrollment works

1. The contract opens the record at key family `0x0c28` and day 20747 under the finalized root. It checks the network, clock, schedule, roster, slot range, number of seats and both complete commitments. The first commitment covers the ordered grant hashes. The second covers the opening heads and grant commitment.
2. Any relayer can supply a page of 100 assignments. Each row contains a 32-byte native key ID, three 40-byte role keys in vote, proposal and RANDAO order, then a 32-byte opening head. The contract checks every position against the ordered roster. It rejects duplicate role keys within and across pages. A failed page rolls back all its writes. A successful page stores the bytes in an immutable table.
3. The contract exposes a nonzero manifest only after all ten pages pass. A relay can resume in any order. The [installer](install.py) alternates senders and checks the result from a second sender before each call.

## What a checked duty means

The contract verifies the signature against the registered key, native digest and exact leaf for the physical slot. The assigned range covers slots 288 through 351. This trial accepts votes only in the next slot within that range. RANDAO mixes the committed opening. Signature bytes never supply randomness.

For each vote batch the contract recomputes the committee of 125 from the supplied seed and checks up to 48 strictly increasing indices. Each signer must belong to that committee and have positive active weight. A 125-signature group can travel in batches of 48, 48 and 29.

The link verifier must authenticate the seed, parent, source, target, complete vote list and first participation across batches. A checked signature or a successful batch alone establishes neither finality nor a state claim. This trial uses synthetic keys, a projected successor state and a short key range. It grants no authority over assets.

## Local measurements

The first 92 transactions installed and checked the predecessor. The next 12 transactions enrolled the keys. On Prague they used 117,923,389 gas and carried 266,952 bytes in total. The largest enrollment transaction used 11,238,056 gas. The longest input was 65,316 bytes.

The [independent checks](checks.py) exercise premature activation, malformed evidence, mixed roles, duplicate keys, repeated registration, page ordering and replacement relays. Refusal checks use local calls and contribute no transaction costs to these totals.

## Signed window through slot 320

The closed archive spans slots 288 through 320. The verifier checked 33 proposals, 33 RANDAO duties and 3,999 votes. The votes arrived in 32 groups and took 96 batch checks. The 37 refusal checks all returned the expected errors.

Seat 0 missed its vote for slot 311. Its weight was 200,001. Epoch 38 had 223,339,605 counted weight before slot 312. Processing the 124 votes inside slot 312 raised the previous epoch total to 254,672,499. Those votes arrive too late to influence the transition into slot 312.

The simulation measured six vote transactions for slots 312 and 313. The largest Prague transaction used 4,416,710 gas and carried 114,020 bytes. The other batches ran as local calls. The archive stops at slot 320. These checks make no claim about subsequent execution or finality.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
