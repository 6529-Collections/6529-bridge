# One native identity and payment receipt

This offline check follows a dummy wallet and principal through a successful native transfer of one fake unit. It produces a receipt. **The receipt grants no permission to execute a call or release assets on Ethereum.** It is separate from the two Ethereum calls in the other replay.

From the bridge root, use Python 3.12, the locked `eth-hash` and `pycryptodome` packages and OpenSSL with SLH-DSA-SHA2-128s support. Put OpenSSL on PATH or set `OPENSSL` to the absolute executable path.

```sh
python -B identity/verify.py
python -B -m unittest -v identity.test_identity
```

The [checker](verify.py) accepts only [the original transcript](execution-v2.json) with SHA-256 `f469f7d028cf89b004cf7a21bbb569d681bc0eb98c6cff07ac31bd28eca69ca9`. The expected final tip is `0xd5a33c7b3dda2129904a3fda1348895e2cbba2d12d70df2b265bb236ea453efc`.

1. The checker rebuilds the EIP-712 transfer from the signed wire fields and recovers the secp256k1 wallet. It checks the transaction and result against the first native block. Four sparse Merkle proofs bind the wallet to the payer, show nonce 1, and confirm both post-transfer balances. From 100 fake units the payer spent 1 plus a fee of 0.25092255.
2. The checker replays signed grants and proofs of key possession, verifies the payer's separate SLH-DSA control signature and checks the resulting registry commitment. The issuer signs the receipt separately. Its 128 bytes concatenate the transaction ID, result leaf, native block root and account approval digest.
3. The verifier checks eight linked native blocks and experimental commitments, randomness openings, proposer draws and signatures, weighted certificates and roster proofs. The key changes at epoch 4 and voting weight rises from 749 to 1,200 at epoch 8. The single retained receipt opens at index zero under the final outbox. The [tests](test_identity.py) also mutate the decoded evidence directly so a file hash mismatch cannot mask missing proof checks.

The fixture starts with synthetic accounts and grants. Its original BLS layer uses a test substitute. The checker verifies signed commitments and selected state proofs. It assumes the test genesis balances, trusts the certified state for other execution and fee rules, and does not independently derive TDH from Ethereum. The keys are reproducible, the transfer is fictitious and these checks establish no live authority.
