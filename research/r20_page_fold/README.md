# V39 daily list installation

V39 cuts the cost of opening all 20 full daily lists at 1,024 seats by 51,208,700 gas in the signed Prague rehearsal. The first installation saves 2,560,435 gas. The other 19 save 48,648,265 gas together. The two later openings through the pair plan still follow the existing reuse path.

## What changed

Pass V38's generated `R20Roster.sol` to [transform.roster(text)](transform.py) before setting the version and module pins. Only the full installation routine changes. The caller still supplies a day and the authenticated roster root. The directory binds the ordered compressed public keys and accounts to immutable pages validated during registration. The caller must independently establish finality and the correct daily authorization.

[Fold.sol.inc](Fold.sol.inc) reads each identity page once. It checks the directory and page lengths, including the shorter last page. For each key ID and account it consumes exactly one nine-byte row in the same position. A row contains a big-endian uint64 weight and one flag byte. Flag 0 contributes to the total alone, 1 also contributes to first weight and 2 also contributes to active weight. Other values fail. Each leaf commits the ID, account, weight and both booleans.

The routine uses a 9,408-byte scratch buffer for a page, a hash preimage and two levels of 32 hash and sum pairs each. A full page spans five binary reductions. An odd final node moves up unchanged. A partial final page has no later sibling until the page boundary. Carrying its top through any remaining levels therefore gives the same result as the full ordered tree. The second reduction combines the page tops with the same ordered node encoding.

All weights are nonnegative. A wide sum can cover 1,024 uint64 weights without wrapping. A total that fits uint64 bounds every subtree sum. The routine checks the total, active and first sums before narrowing and preserves the arithmetic panic on overflow. The existing final check requires a positive total and the exact root over day, count, tree top and the three sums. The code assumes no flag pattern or daily weight increment. Vote checks, eligibility, pair reuse, row hashing and roster storage stay unchanged.

## Results

[closed.json](closed.json) records fresh local receipts from both sealed 1,024-seat controller runs. Each run reproduced 104 charges, including 91 successes and 13 refusals. Every call after deployment used the same bytes in both versions. [closed.py](closed.py) also checks the sender, nonce, timestamp, receipt status, emitted log digest and expected refusal selector.

| Signed controller calls | V38 gas | V39 gas |
| --- | ---: | ---: |
| First installation | 3,587,227 | 1,026,792 |
| Next 19 installations | 68,165,353 | 19,517,088 |
| All 20 installations | 71,752,580 | 20,543,880 |
| Final publication | 9,458,940 | 9,458,354 |

The replay compares 172 raw storage words, including all 22 authorizations and all 110 roster words. It verifies the two reused days still point to the first supplying day. The other compared words cover the bootstrap, network, schedule, height, accepted and published fields and support slot. The two version words must equal their respective verifier versions. The first 11 fields of `latest()` match. The script independently recomputes each version-bound observation at slot 6,064, realized at 6,080 and supported through 6,086.

[report.json](report.json) covers a separate library comparison. [reference.py](reference.py) reads the sealed [V36 inputs](../r20_directory/README.md) and reconstructs key IDs, account order and daily leaf records. The flat native reduction and the page reduction both match the current and successor commitments across 22 days at each size. The original accepted inputs supply the signed roots. This reference does not independently verify signatures.

[Meter.sol.inc](Meter.sol.inc) uses fixed test roots supplied at construction and exposes no checkpoint or authorization API. It stages and registers the actual identities and then opens all 22 days with the full routine. This prices the alternative full openings on the last two days separately. These charges include the meter's own call overhead and exclude controller routing.

| Library meter | V38 gas | V39 gas |
| --- | ---: | ---: |
| 256 seats, first 20 | 18,319,720 | 7,220,380 |
| 256 seats, last two | 1,832,026 | 722,092 |
| 1,024 seats, first 20 | 71,944,160 | 20,251,100 |
| 1,024 seats, last two | 7,194,464 | 2,025,158 |

[check.py](check.py) compares the five raw day words against independent expectations after every successful opening. It adds 23 synthetic lengths from 1 to 1,023, including odd tails, zero weights, a maximum weight and mixed flags. Each size profile includes 19 refusal controls. These cover unsupported sizes, missing pages, unknown days, duplicate installs, malformed rows, invalid flags, changed accounts, incorrect weights, zero totals and overflow. Every refused installation preserves the prior day words.

[build.py](build.py) compiles the modules separately from the meter to keep the compiler inputs fixed. With the V38 version and host pins held constant, all 14 ABIs and storage layouts match. Only Tables changes bytecode, shrinking from 6,819 to 6,612 runtime bytes. The largest module stays at 10,022 bytes under the 10,100-byte budget. The controller runs above use their own version and code pins.

## Reproduction

Use the frozen V38 and V39 run directories, the V36 inputs and two new output directories outside the checkout. Run from the repository root with the hidden launcher, noninteractive input and captured output. The programs check the input digests. They use offline Forge with Solidity 0.8.37 and fresh loopback Anvil instances on chain 31337 with Prague rules. All calls carry zero value and use a 16 million gas allowance with a 125,000-byte input cap. These simulations say nothing about fees or authority on a public chain.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_page_fold.check $V38 $Unit36 $Scratch
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_page_fold.closed $V38 $V39 $Unit36 $Replay
```

Compare the generated `report.json` and `closed.json` with the snapshots here. The scratch outputs retain the per-call figures and the two storage comparisons.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
