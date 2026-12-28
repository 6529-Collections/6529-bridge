# Native settlement of checkpoint 304

Ethereum has accepted height 296. The selected prover quotes 200 $6529 to prove height 304 and 180 $6529 for the relayer who publishes it. An application that reads the resulting checkpoint supplies its own state proof and pays separately for that read.

The table compares independent executions of the same job with synthetic balances. In each execution the job can settle once. The [bonded trial](BONDED.md) adds bidding before proof generation and rewards for supplying evidence of a missed delivery.

| Source and outcome | Prover | Relayer | Refunds | Free reserve after settlement |
| --- | ---: | ---: | ---: | ---: |
| Regular delivery | 200 | 180 | 0 | 8,595.396 |
| Regular miss | 0 | 0 | 0 | 8,975.396 |
| Accelerated delivery | 200 | 180 | 620 | 8,975.396 |
| Accelerated at the deadline | 0 | 0 | 1,000 | 8,975.396 |
| Accelerated miss | 0 | 0 | 1,000 | 8,975.396 |

Figures are gross test amounts in $6529. The relayer still needs ETH for Ethereum and a native balance for any evidence it submits.

## What happened in order

1. The day settles. The trial directs 0.10% of 8,975,396 coins into the checkpoint reserve. It takes that share from issuance before dividing the remainder between proposers and voters. The reserve has a 60,000 cap. The next day has six four-hour windows. The second window allows up to 1,495.899333333333333334.
2. For faster service three users deposit 300, 200 and 500. This job uses their deposits alone. The regular job uses the reserve alone. The same proof can serve several requests.
3. The 380 bid beats 430. A 320 offer expires at selection and 1,600 exceeds both budgets. The test checks every arrival order. The winner commits to the exact report and proof. Anyone can deliver.
4. The paid gate verifies the Keccak proof on a local Ethereum chain. It records the caller, time and output. The test adds twelve empty blocks before the final call to land on block 32, a height the Validator samples. A miss instead mines an empty block at expiry.
5. The [Ethereum test](finalized.py) checks a simulated finalized beacon update and the exact execution header. It verifies the contract account, runtime and storage. For a delivery it also opens the log in a successful receipt. The [native comparison](settled.py) checks balances against the same header and refuses a second payment.
6. A paid job credits the selected prover and the successful relayer. The three requesters receive 186, 124 and 310 back on success. A proven miss restores all funds. Missing evidence leaves the money locked. The exclusive cutoff applies to the time of delivery.

## Scope

The test uses the [4,096-seat synthetic Keccak checkpoint](../indexed/README.md#what-the-verifier-assumes). It assumes the source authority and role enrollments at the trial anchor. It uses a prepared proof. The 10 minutes between opening and delivery on this clock do not measure proof generation.

The Ethereum light client starts at a pinned synthetic bootstrap. It verifies an update signed by 342 of 512 public test committee keys. These belong to the Ethereum simulation. They never authorize 6529chain state. Each case uses its own synthetic genesis domain. The execution header hash binds the local Prague header. The simulated beacon tree uses placeholders for the SSZ transaction and withdrawal list roots. There is no independent Ethereum consensus history. The test cannot establish public Ethereum finality.

## Repeat the bridge checks

Use the [offline setup](../indexed/README.md) and a new output path.

```sh
python -B -m unittest research.paid_relay.test_settled
python -B -m research.paid_relay.native_pair grid.json --integrated --grid
python -B -m research.paid_relay.settled grid.json
```

The five local cases each reject seven invalid finality inputs. The tests change the execution hash, height, participation, finality branch, bootstrap, signing domain and state root separately. The proof generator and the Rust checkout are outside this CI test.

The paired Rust exercise uses separate fixtures with disposable signing wallets. Keep the exact approved inputs with the corresponding run. The ordinary replay above uses local test accounts instead.

```sh
python -B -m research.paid_relay.finalized signed32.json --miss signed32-miss.json --out heads.json
python -B -m research.paid_relay.settled signed32.json --miss signed32-miss.json
```

## What the native client checked

In the Validator experiment, day 20,746 starts issuance. The chosen rate, cap, dates and bids are test inputs. The client checks test signatures for deposits and bids. A tie goes to the lower address in this experiment. Each address gets one offer. The bridge model uses deposit labels for the same three amounts. The native test uses disposable signing wallets for the deposits.

The client checks the five resulting header hashes against the synthetic light client output. Native system input 0004 imports the header at least 720 seconds after its timestamp. Weight 50 of 100 failed and 75 passed. A repeat vote did not help. This is the ordinary Ethereum input path on 6529chain. No extra committee votes on the outbound checkpoint.

In each successful case the relayer starts with 100 coins to cover fees. It signs two native 0D02 transactions. One proves the gate account and the other proves delivery. Each of the following rows is a separate way to settle one job.

| Evidence | Native fees in $6529 | Reward less these fees |
| --- | ---: | ---: |
| Account and storage | 0.8749376 | 179.1250624 |
| Account and receipt | 0.9374272 | 179.0625728 |
| Account and proven absence | 0.8470848 | −0.8470848 |

The two delivery routes give the same gross credits. The fees exclude Ethereum gas and later wallet spending. The comparison covers eight paths across the five histories. Each path reopens the native file store seven times. The recipients and requesters make 23 signed transfers in total to check the credited funds.

A requester can also submit the absence proof. The first requester recovered all 300 coins and paid 0.8470848 from a separate balance. For a missed regular job, a volunteer paid the same fee to restore 380 to the reserve. The volunteer received nothing. Someone still needs an incentive to do that work. The model leaves a selected job locked until it gets evidence.

We left one regular job open for seven more daily settlements. The 380 stayed locked. When the reserve reached 60,000, it had 59,620 available for other work. The next settlement added zero. This checks that locked amounts count toward the cap.

The signed auction and request formats are experimental. The exercise uses the native ledger and ordinary proof and spend transactions. It does not activate the auction in a released node. The two chains exchange fixed artifacts in this test. The caller must be able to spend at its native address.

## One paid checkpoint on local Ethereum

Each measurement covers one advance from 296 to 304. It includes preparation and paid confirmation. The first two columns of gas are separate one-time costs in these tests. No application read or native transaction fee is included.

| Version | Install | First checkpoint at 296 | Paid update to 304 |
| --- | ---: | ---: | ---: |
| Integrated gate in the wallet trial | 58,134,228 | 6,632,115 | 5,504,087 |
| Higher compiler optimization setting | 59,009,416 | 6,630,467 | 5,499,884 |
| Deeper stored table | 147,002,208 | 6,632,115 | 5,525,874 |

The compiler change saves 4,203 gas on the update. It adds 873,540 gas through the first checkpoint. It would need 208 identical updates to pay back that difference. This short trial cannot show that many updates. Each version needs its own runtime pin.

The two calls send 37,924 and 96,804 bytes in the first two versions. The [calldata calculation](floor_cost.py) puts their combined Prague minimum at 5,360,140 gas. Getting below five million requires removing at least 9,004 nonzero bytes at that price or an equivalent mix. Execution must fit too. The [deeper table](deep_cache.py) removed 1,088 bytes. Its extra reads cost more than the saving.

## Time to produce a proof

The [range experiment](range_replay.py) uses a different verifier for the same height. We reran the last two stages with eight CPUs. Local Ethereum verified the new proof. That paid update cost 6,060,830 gas. The fastest proof and cheapest transaction are on separate paths.

| Work | Archived four CPUs | New eight CPUs |
| --- | ---: | ---: |
| Second stage | 491.547 s | 278.406 s |
| Final stage including setup | 273.875 s | 145.235 s |
| Both stages | 765.422 s | 423.641 s |

Adding the earlier 3,537.968 seconds of archived work gives 3,961.609 seconds for the mixed schedule. This sum excludes queuing, transfers and chain delays. Only the last two stages ran again in this test. The accelerated example allows 2,399 seconds from input availability. It would miss that deadline starting from scratch. The signed trial used a prepared proof. Even the scheduled auction requires the proof hash at selection, so a prover must start before it knows it won.

In a separate run with eight CPUs we shared the table across two proofs. The last stage for 304 took 109.811 seconds after setup. Both proofs passed the local verifier. These measurements cover only the final stage. The total paid update used 6,059,186 gas.

## Reproduce the extra comparisons

In the Validator test checkout, the signed header inputs are `grid.json` and `miss.json`. The finality output is `heads.json`. Keep the two native logs separate. Use the first two commands in that checkout and the remaining commands in the bridge checkout.

```sh
cargo test --locked --offline -p chain-exec --test checkpoint_pay reserve_or_user -- --show-output > "$PRIMARY"
cargo test --locked --offline -p chain-exec --test checkpoint_pay together -- --show-output > "$DETAIL"
python -B -m research.paid_relay.settled signed32.json --miss signed32-miss.json --rust-log "$PRIMARY" --cleanup-log "$DETAIL"
python -B -m research.paid_relay.floor_cost
python -B -m research.paid_relay.combined cached --tuned
```

The following optional runs need the archived width-35 fixed table, the range verifier builds and the archived proof directories. The paired run reads the sibling directory `joint-s2-eight` and both timing receipts. It uses the archived first checkpoint. The warm run reuses setup across two proofs and checks a separate pair of outputs.

```sh
python -B -m research.paid_relay.deep_cache "$WIDTH_TABLE"
python -B -m research.paid_relay.range_replay "$RANGE_BUILDS" "$WARM8" --warm --eight
python -B -m research.paid_relay.range_replay "$RANGE_BUILDS" "$STAGE3" --paired
```

[Checkpoint rewards](README.md) · [Research index](../README.md)
