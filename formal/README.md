# Stateful tests, symbolic execution and arithmetic proofs

The stateful tests run the local contracts with four synthetic certificates. The symbolic tests start from a smaller assumption, one already finalized message. The arithmetic proofs check the quorum rule and a model of custody independently. None establishes live finality, the correctness of the validators or the safety of moving real assets.

This separation follows the [Provenance symbolic test guide](https://github.com/6529-Collections/6529-provenance/blob/55fc35ff7201369cd9ff14dd9557df0a414ac5f7/docs/testing.md#symbolic-proofs). Like the [Stream arithmetic checks](https://github.com/6529-Collections/6529-stream/blob/6d8c051883f7f586a4de066fef9a996c09d897f7/docs/testing/formal.md), the model checks that the premises admit examples before ruling out violations. Here Z3 checks a handwritten model. There is no extraction of Solidity expressions or second solver.

## Run all three checks

From the repository root, use Python 3.12 with the versions in [requirements.txt](requirements.txt), Forge 1.7.1 and Solidity 0.8.37. The runner uses the Z3 executable that ships with the Python package. It keeps the two sets of compiler artifacts separate and limits each build and solver to two workers.

```sh
python formal/verify.py --work ../work/r2-fv
```

[verify.py](verify.py) runs Z3, checks Solidity formatting, runs Forge and reads the Halmos results from `proofs.json` in the work directory. A missing check, a counterexample, a blocked path, a truncated loop or a check with no successful path fails the run. Forge runs the `test` and `invariant_` functions. Halmos runs the `check_` functions. Running Forge alone skips the symbolic checks.

## Stateful settlement

[Invariant.t.sol](../test/Invariant.t.sol) uses the same [fixture](../test/Integration.t.sol) as the integration tests. The actual [checkpoint contract](../src/CheckpointBridge.sol) verifies the four certificates and finalizes the third header. The handler then works with ten claims, seven vaults, two asset holders and one decision executor.

The handler checks its own expected balances, owner, custody, issued units, nonce and terminal result against contract state after each step. It tests a bad opening, altered payload, direct consumption, rejected execution, successful retry and replay. One randomly selected asset claim waits until expiry. The other six settle in varying orders. Later calls move tokens between holders, return assets, try overdraws and repeat claims. The run requires activity in each history, including at least one transfer and one return.

The configuration requests 64 histories of 64 calls with seed `0x6529`. An unexpected handler revert fails the run. Expected inner failures must leave the tracked state unchanged. The campaign covers sampled histories over the signed fixture. It cannot cover every order, callback, competing checkpoint or asset implementation.

## Symbolic scope

[Symbolic.t.sol](../test/Symbolic.t.sol) includes a test-only subclass that sets a one-leaf header as finalized. This assumption isolates the real membership, consumption, expiry and vault code from the cost of signature verification. A separate Forge test preloads a staged bitmap and checks the threshold in `submit` for all 128 subsets of the seven-key fixture. Neither shortcut is available in the source contracts.

| Check | Inputs and property |
| --- | --- |
| ETH and ERC-20 custody | Positive deposits up to 2^96 wei or 2^128 token units. Try every release amount of the respective 96-bit or 128-bit width. Rejection or replay must preserve backing. |
| Rejected ETH recipient | For each positive deposit up to 2^96 wei, a failed payment restores consumption and escrow. The same proof can then succeed. |
| ERC-20 representation | All 256-bit mint and burn amounts. Outstanding supply, issued units, balance and deposit nonce must agree, including zero and excess requests. |
| ERC-721 and ERC-1155 | All 256-bit IDs. A transferred NFT can be burned only by its new owner. A multi-token burn cannot use a neighboring ID. Quantities use a 128-bit seed and burn request. |
| Claim identity | All 64-bit nonces and heights and 32-bit positions against one leaf. A recomputed payload digest cannot change a committed positive quantity up to 2^96. |
| Time and expiry | All 64-bit block numbers and deadlines. Delivery and expiry share one terminal bit. A separate check varies the 64-bit timestamp before the first header. |
| Odd outbox | For three arbitrary leaves, the last leaf needs exactly one matching sibling. An extra sibling fails. |
| Native roster | Two arbitrary 64-bit weights, with only the first key bound and voting. The second seat counts in the denominator. Zero weights, an overflowing total and equality at two thirds must fail. |

Halmos models Keccak with collision assumptions. Its 0.3.3 implementation omits concrete preimages longer than 128 bytes from the symbolic hash constraints. The substitution checks keep both 192-byte message preimages symbolic. Forge separately runs concrete matches and mismatches. The checks use fixed callers, code and data shapes except where varied explicitly. They assume the test fixture's starting balances and block environment. They do not prove the cryptographic primitives or bound real gas consumption.

## Arithmetic

[properties.py](properties.py) partitions a fixed roster into voters common to two certificates, voters unique to each and everyone else. With nonnegative integral weights and positive total, Z3 rules out two strict supermajorities sharing at most one third of the weight. This implies an honest overlap only if at most one third can equivocate and honest voters follow the same voting rule. It gives no overlap guarantee across different rosters. With an inclusive threshold the solver finds a case sharing exactly one third.

For the fixture weights `3, 3, 3, 3, 3, 2, 1`, enumeration finds 19 passing subsets. Across all 361 ordered pairs the smallest shared weight is 9 of 18.

The custody model checks one original asset and ID at a time. Original escrow equals pending credits plus spendable representations plus returns awaiting release. Z3 checks the empty state and rules out violations of this equation and the 256-bit bounds under eight modeled transitions. Each transition has a satisfiable precondition. A control that credits a mint without debiting pending units breaks the equation. This model assumes each quantity belongs to the right claim and each event is applied once. Code that enforces those premises and a mechanism for eventual settlement remain separate obligations.
