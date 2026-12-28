# Experimental leanXMSS verifier

[init.bin](init.bin) contains the 798 bytes decoded from [ethereum/lean-xmss at 85ea0cc2](https://github.com/ethereum/lean-xmss/blob/85ea0cc29991a8fd3a25fc9ccba0f1282253f468/evm/bytecode/leanxmss_initcode.hex). This copy uses the upstream [MIT license](LICENSE-MIT). Its SHA-256 is `b650aff7368fbf37de4dd72d8d2828e10326a4421df7d2b3443a3b18e8be3d0f`.

The [local test](../../../test/r19/sepolia/SynchronizedStanding.sol) pins the creation bytes and the resulting 780-byte runtime by Keccak-256. The [reference signer](../../../tools/r19/sync_signer.py) separately pins the upstream Python file. Neither item belongs in a release. The upstream [warning](https://github.com/ethereum/lean-xmss/blob/85ea0cc29991a8fd3a25fc9ccba0f1282253f468/README.md) describes an ongoing audit and rules out production use.

## Separate compatibility test

[eip8483.bin](eip8483.bin) contains the 926 creation bytes from [lean-xmss at 627950c6](https://github.com/ethereum/lean-xmss/blob/627950c605b243fa4abbf5942ec8037e30951586/evm/bytecode/leanxmss_initcode.hex). The same [MIT license](LICENSE-MIT) applies. Its SHA-256 is `bfbbced864e785f7a2adf69dd15424220a35c4330bbdf50b76fbbebb27fa3860`. The resulting 908-byte runtime has the Keccak-256 hash in the [EIP-8483 draft](https://eips.ethereum.org/EIPS/eip-8483#verifier-bytecode).

The [comparison](../../../tools/r19/draft_verifier.py) uses only the single-signature function on a fresh local chain. The existing feeds continue to require the original verifier. We did not register keys or test Ethereum consensus.
