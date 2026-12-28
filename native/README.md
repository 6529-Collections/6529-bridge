# Asset accounting on 6529chain

The Python ledger models how a deposit on one chain changes the balance a holder can spend on the other. The [asset custody model](../ASSETS.md) accounts for deposits, transfers and withdrawals. The [funding model](../research/paid_relay/NETWORK.md) accounts for checkpoint payments in a separate ledger. The model uses dummy assets, a synthetic Ethereum starting point and publicly known test keys.

The original model compared a zero outbox with a proposed bridge ledger. It exercises NFT handling locally. The [public Validator implementation](https://github.com/6529-Collections/6529-validator/blob/bd0c6069bf03b4440a83034741d14a91654fd318/crates/chain-block/src/frame/commit.rs) commits to Ethereum inputs and derives the outbox root from its own list. An empty list has a zero root. That implementation does not establish adoption of this model or authorize issuance.

## Review and reproduce

From the bridge directory, with its Python dependencies available, run `python -B -m unittest -v native.test_ledger`. [The tests](test_ledger.py) exercise all seven routes with synthetic Ethereum proofs, an independent Foundry ABI vector, replay across different witnesses, invalid finality, mismatched acknowledgements, duplicate NFTs, conflicting headers, overflow, and closure at the last usable height.

The [ledger](ledger.py) returns a new immutable state on success. A rejected step cannot mutate the previous state. Its input boundary matters.

* `relay(proof)` is the Ethereum submission step. It invokes [the light client and receipt verifier](../ethproof/__init__.py) with a pinned, local anchor and clock. The caller selects a witness. They have no field to choose the accepted root, destination or credited amount. The internal event reducer assumes that verification has already succeeded.
* `withdraw` and `transfer` run **after** upstream account authorization. The model checks account nonces, balances and asset identity. It receives the account and action from the consensus transition. It has no wallet authentication, identity resolution, fee or delegation logic.
* `decide` runs **after** the native decision rule has approved the entire action. A decision ID is consumed once and paired with the exact message leaf. The code binds the target, runtime code hash, value, gas budget, calldata, expected return hash and block deadline. [The Ethereum executor](../src/DecisionExecutor.sol) enforces its own immutable destination, code and selector. Native governance must preflight those constraints or a decision can be unexecutable.
* `seal` freezes a local state commitment and cumulative outbox. It cannot certify the result. [The checkpoint contract](../src/CheckpointBridge.sol) verifies the synthetic source quorum independently. Ethereum does not recompute the native account, decision or ledger transitions. The quorum must enforce them.

Python methods, including direct construction of model states, are local test machinery. Exposing them as RPC methods would bypass the missing native rules. In a validator the only public inputs would be fully authorized native transactions and untrusted Ethereum proofs, dispatched by consensus.

## Conservation and replay

Each immutable vault denotes one origin asset on one bridge domain. The genesis configuration pins the token address, standard and origin, rejects duplicate routes, and permits initial balances only for native originals. The domain commits the deployment and generation. Token ID is zero for fungibles. Each ERC-721 ID has at most one unit across the ledger, including pending credit and escrow. ERC-1155 IDs have independent supplies. All units are integers with unsigned 256-bit bounds. No decimal conversions occur.

| Origin | Import to 6529 | Export to Ethereum | Checked after each transition, per asset and ID |
| --- | --- | --- | --- |
| Ethereum ETH, ERC-20, ERC-721, ERC-1155 | Verified lock creates pending wrapped credit | Debit and destroy wrapped balance, append exact release | Available + pending = proven deposits less local burns |
| 6529 fungible, ERC-721, ERC-1155 | Verified wrapper burn moves escrow into pending credit | Debit into escrow, append exact wrapper mint | Available + pending + escrow = initial issuance |

The vault nonce identifies a lock or burn across all relayers and witnesses. The model retains its consumed set, account nonces, decision IDs, block history, historical message prefixes and seal chain. Each outgoing message uses a per-adapter nonce. The [vault](../src/AssetVault.sol) consumes only its own proved messages. In-flight claims make instantaneous cross-chain balances differ. Escrow can include value awaiting delivery.

## When funds become spendable

1. Anyone supplies a finalized Ethereum receipt proof. The model checks the configured emitter, indexed domain, signature, nonce, account, ID and amount. A valid incoming lock, wrapper burn or local transfer creates pending credit for the **next** seal. A local transfer of a native original uses the same conservative delay.
2. Seal (n) binds pending credits, account and reserve state, replay records, the previous commitment, and the current outbox. `messages(n)` and `path(n, index)` open that immutable prefix, even after new withdrawals. The [State.v2 envelope](commitment.py) uses the validator's exact field order. The inner application ledger, domain, timing and roster are experimental. Its outbox uses the F10 cumulative list shape with a distinct message leaf.
3. Ethereum must first accept the parent and its adjacent child in the synthetic protocol. A later Ethereum proof must open `CheckpointAccepted` from the exact bridge for the next unacknowledged height. The model recomputes the header digest, compares both roots, requires the child to be locally sealed and rejects an acknowledgement at or before the checkpoint's recorded Ethereum block. Only the credits included through that height become spendable. Newer credits stay pending.
4. On export, debiting and appending are atomic. A failed Ethereum delivery can be retried under the same proof while the message remains valid. Expiry alone grants no refund. A finalized Ethereum proof of the bridge's terminal Expired event after the deadline restores pending credit to the original debited account. This requires a previously acknowledged withdrawal, matching nonce, adapter, domain, leaf and deadline, then a further acknowledgement before spending. The refund record is removed. See [custody](../ASSETS.md) for the distinction from a never-credited deposit.

## Deliberate limits

The fixture admits a contiguous sequence of authenticated event blocks starting with block 101, a child of the pinned execution block. It accepts late logs for previously authenticated headers. Missing event blocks, skipped checkpoints and conflicting histories stop progress. A production carrier needs authenticated advancement across empty blocks, coverage and data availability rules, bounded state retention, and a live clock and trust anchor.

The local profile permits 64 cumulative entries and six seals. Only the first five can become final. After the fifth seal this model refuses any operation that needs a future settlement checkpoint. The Ethereum fixture closes deposit admission and new expiry events at the fifth justification, at its scheduled time or when the next link becomes stale, whichever comes first. Withheld or delayed evidence can still strand an earlier deposit. A live bridge would have to coordinate deposit admission, expiry proofs, exits and rollover on both chains. There is no clock-only override, emergency withdrawal or manual balance adjustment.

Finality still depends on Ethereum's consensus and BLS committee assumptions on the inbound path. On the outbound path this model depends on honest execution by the synthetic source quorum. A live implementation needs rule activation, post-quantum account and consensus authentication, independently verifiable roster transitions, a canonical ledger commitment, immutable route identity and proof of finality under the actual 6529 rules.
