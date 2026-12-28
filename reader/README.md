# Independent native replay reader

This Python reader starts from a fixed test genesis, authenticates the eight adjacent certificates exported by Rust and checks the two synthetic Ethereum instructions. It never imports a validator crate or the bridge's native ledger. Anyone can reproduce the test keys. The reader has no mainnet mode, network calls, signing code or ability to move assets.

## Run from the repository root

Use Python 3.12 with the repository's [locked dependencies](../requirements.lock). The signature checks used OpenSSL 3.5.6 from Git for Windows. The reader finds it at the standard installation path, or accepts an absolute path to a trusted OpenSSL binary with SLH-DSA-SHA2-128s support in the local `OPENSSL` environment variable.

```powershell
python -B -m reader replay/replay.json --registries replay
python -B -m unittest -v reader.test_reader
```

Both commands passed. The first verified all eight public registry preimages byte for byte against Rust. The second passed 11 tests, including rejection of altered grants, retired keys, invalid proposals, substituted vote targets, changed state fields, altered Merkle paths, reordered or repeated voters, insufficient weight, execution after expiry and repeated execution. In a reduced final certificate, 800 of 1,200 failed and 850 passed. Even a bad final signature after the threshold fails the whole certificate.

| Replay result | Value |
| --- | --- |
| Fixed synthetic genesis | `0x69ed0da0e057a0ede889e8272e99bf98e30bf440298eedd3ba9bea78992870c7` |
| Epochs 1–7 | 749 signed out of 749 total in each |
| Epoch 8 | 1,200 signed out of 1,200 total |
| Final derived tip | `0xc79604d522d35cf6f1ffcc12111455613be1530a6417f9d37628d79ba2b5e0ed` |
| Final experimental state | `0x057fdd9c69341a11d9227aa00ee1650b66edca2392aa569ce87ee76e4bd5fb9b` |
| Simulated delivery | 100,000,000,000,000,000 wei followed by 73 test token units |

The final tip and state in the table are test expectations. [The verifier](reader.py) derives them from the input. The CLI accepts no replacement trust root.

## What gets checked

1. Rebuild the authority table from account roots and signed grants. Verify possession, role separation, grant order, delayed activation, key non-reuse and the complete active and pending registry commitment. Recompute the policy, schedule binding, genesis block, roster and beacon seed. The result must match the pinned genesis.
2. Reconstruct each block root from the header, parent and native commitment. The native outbox word is zero. The experimental state inserts the cumulative message root into word 15. Check the precommitted hash opening, derive the weighted proposer from the preceding mix, and verify the proposal signature.
3. Compute both the native Merkle sum roster root and the SHA-256 roster with its granted public keys. Bind tomorrow's list at epochs 2 and 6. Require it unchanged at epochs 3 and 7 and switch at epochs 4 and 8. The first handover activates a validator key change. The second reflects six test accounts of weight 200, with a 3-to-1 split for the issuer and equal splits elsewhere.
4. Recreate the exact 192-byte vote target. Parse the full PNC1 certificate, enforce increasing signer indices and verify every submitted SLH-DSA-SHA2-128s signature using OpenSSL with the empty context. Require strictly more than two thirds of **all** roster weight. The complete replay checks 96 votes, eight proposals, 14 grant authorizations, 14 possession proofs, one native wallet approval and two control signatures. The [codec](codec.py) caches successful checks only for identical key, message and signature bytes.
5. Rebuild the decision operation, issuer control nonce and head, and both cumulative lists. Check each leaf, all message paths and the committed decision IDs. The [destination simulation](execution.py) allows only the two local call types on chain 31337. It checks the adapter, recipient, ABI re-encoding, runtime expectation, gas field, value, token selector, result hash, deadline, nonce order and single-use IDs. Failed delivery leaves local balances and consumption unchanged. Expiry is mutually exclusive with execution.

## Trust boundary

The [Rust export](../replay/export.patch) is based on the local 6529validator candidate `cb21e0e8138eeeb4a543bb566be7ae1c63879fb4`. The reader independently reconstructs the commitments and signatures. The optional [registry export](../replay/registry.patch) is used only for comparison. The account roots, clock, schedule, authority rules, test key set and ETH destination belong to that fixture. Its account statements are synthetic. The base-chain BLS and RANDAO stand-ins are checked for consistency only and contribute no security.

The reader assumes the test data for the scheduled wallet action and TDH shares. It verifies their resulting seats and the native root approval. It does not re-execute the block bodies, derive TDH from Ethereum, establish wallet enrollment, prove data availability or detect competing histories. A valid quorum still attests those application state transitions. The reader does not demonstrate zero knowledge or a general validity proof.

The in-memory execution simulation takes test code observations and return bytes as inputs. It neither runs the EVM nor persists spent messages across processes. It references a narrower set of synthetic instructions than a general destination account. Its test timestamps are in seconds. Production requires independently authenticated starting state, live consensus, validated authority and roster changes, actual destination execution and durable replay protection.
