# What other bridges test

A message can be valid while its delivery fails. A checkpoint can be available while an application refuses it. A transfer can leave one side before the other side credits it. We test the state between those events.

This comparison follows specific public tests at fixed revisions. We read the other projects' tests and ran our own. Their consensus rules, timing limits and contracts differ, so the comparisons below concern behavior.

## Decisions we can check

| Reference test | Practice | Where to check it here |
| --- | --- | --- |
| [Optimism messenger](https://github.com/ethereum-optimism/optimism/blob/107f14f685e73365880828d383bc8918b7d004ce/packages/contracts-bedrock/test/invariants/CrossDomainMessenger.t.sol#L159-L166) · `invariant_minGasLimits` | Record outcomes per message and check that success excludes failure. | [NETWORK](../../test/r19/NetworkModel.t.sol) checks consumption, the counter and exact amounts. A failed call rolls back. A second relay can retry. See `NET-1` and `NET-8`. The gas rules differ. |
| [Wormhole global accountant](https://github.com/wormhole-foundation/wormhole/blob/6c77a63b2cbc16b645f5a4398df3299392755b1f/cosmwasm/contracts/global-accountant/tests/submit_vaas.rs#L319-L355) · `reobservation` | Preserve a transfer's identity when evidence arrives again by another route. | [Message register](../../test/r19/MessageModel.t.sol) checks the same entry under later list roots. Changing a root or sender cannot create another delivery. See `MSG-2`. |
| [IBC packet keeper](https://github.com/cosmos/ibc-go/blob/f4282c1723b055e05521482ddbed7173727e92eb/modules/core/04-channel/keeper/packet_test.go#L281-L466) · `TestRecvPacket` | Exercise ordering separately from height and timestamp expiry. | [Vault](../../test/VaultLedger.t.sol) permits a return before an earlier delivery. NETWORK advances in sequence, including cancellations. [Escrow](../../test/r19/EscrowModel.t.sol) checks notice and expiry on one fixed list. See `VAULT-5`, `NET-3` and `ESC-8`. |
| [Hyperlane mailbox](https://github.com/hyperlane-xyz/hyperlane-monorepo/blob/017221139bf38094b34dcf59fc2056ce302bf0d9/solidity/test/Mailbox.t.sol#L483-L523) · duplicate and destination tests | Check destination scope and repeat delivery independently. | [Admission and delivery](../../test/r19/MessageModel.t.sol) bind the register, line, issuer and kind. [Gateway](../../test/r19/GatewayModel.t.sol) checks two relayers on the same line. See `MSG-1` and `GW-5`. |
| [Chainlink CCIP rate limiter](https://github.com/smartcontractkit/chainlink-ccip/blob/1373a14aec06369a7b93024cf5bffa54dbe49df1/chains/evm/contracts/test/libraries/RateLimiter/RateLimiter.consume.t.sol#L30-L53) · `test_Refill` | Advance time, then compare remaining capacity to an independent calculation. | [Gateway](../../test/r19/GatewayModel.t.sol) separates a hard supply cap from a cooldown. Time alone cannot create room under the cap. A failed mint cannot start the next cooldown. See `GW-2` and `GW-6`. |
| [Arbitrum ERC20 gateway](https://github.com/OffchainLabs/token-bridge-contracts/blob/267acf8b81ff4b4d2f637a5a30950f17781da2be/test-foundry/L1ERC20Gateway.t.sol#L82-L130) · `test_outboundTransfer` | Compare the sender's debit to the gateway's actual balance change. | [Two ERC1155 vaults](../../test/VaultLedger.t.sol) reconcile both holders, outstanding supply and amounts still moving in either direction, per ID. Every campaign ends by returning the outstanding balances. See `VAULT-1` through `VAULT-5`. |

The [rule catalogue](../spec/README.md) links each ID to a named check and explains which inputs are synthetic. The two-vault model scripts the message transport. It cannot establish real asset backing on a second network.

## Compare with Stream

We counted Solidity invariant functions under [Stream's test directory](https://github.com/6529-Collections/6529-stream/tree/c2824b4c6f1ee8736342edd5e516ad513d572494/test). We compared its [campaign settings](https://github.com/6529-Collections/6529-stream/blob/c2824b4c6f1ee8736342edd5e516ad513d572494/foundry.toml) with the [bridge settings](../../foundry.toml).

| Measure | Stream | Bridge |
| --- | ---: | ---: |
| Invariant functions in the comparison | 71 | 49 |
| Default sequences per invariant | 256 | 256 |
| Calls per default sequence | 128 | 128 |
| Deep sequences per invariant | 2,000 | 2,000 |
| Calls per deep sequence | 256 | 256 |
| Deep cases per ordinary fuzz test | 10,000 | 10,000 |

The [campaign checker](../../tools/check_campaigns.py) matches the default Forge transcript to the contract, file and function. It expects at least 49 campaigns, every declared invariant, full depth and zero handler reverts. It runs after Forge succeeds in [contract CI](../../.github/workflows/ci.yml). A complete run at this size represents 1,605,632 handler calls. It includes expected failures caught by the handler. The deeper run is a separate job.

Stream's [coverage file](https://github.com/6529-Collections/6529-stream/blob/c2824b4c6f1ee8736342edd5e516ad513d572494/tools/coverage-floors.json) sets defaults of 95% for lines and 85% for branches, with per-file settings. See [the coverage guide](keccak.md) for the verifier measurements. For optimized assembly in the verifier we count mapped instruction locations and conditional jumps. Those denominators differ from a Solidity line or branch report. A high line count can hide untested conditional outcomes.

[Documentation](../README.md)
