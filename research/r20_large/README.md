# V29 resumable checkpoint rehearsal

The local Prague run checked 23 checkpoints of the closed 256f branch from genesis. Splitting each signed window after four frames reduced the largest successful transaction from 10,764,168 to 6,165,551 gas. On the reuse route with a 16-slot offset, that cost an additional 18,458,285 gas and 942,236 input bytes across the run.

The 1,024g result covers the six pre-vote inputs and genesis installation. The signed window cost at this size remains unmeasured. No signed 1,024g history enters these figures.

## Authority and handoff

[build.py](build.py) derives a separate verifier from the pinned packed [V28](../r20_wide/README.md) source tree. [template.json](template.json) and [inputs.json](inputs.json) pin inputs after CRLF conversion. [compiled.json](compiled.json) pins the build records, including each creation and runtime digest. The harness checks all seven shared storage layouts and the deployed modules. The controller is the fourteenth deployment at nonce 13 in a fresh test chain. Its runtime Keccak is `e22414fe6e56d8da298d0d852d50166af1096907646c7ea662c20fb46568cc54`. The bootstrap differs between profiles.

[Registry and daily tables](../r20_large_roster/transform.py) verify pages of up to 32 keys, the account bound to each key, the complete order and a two-byte account permutation. The harness interrupts installation after the first page and changes callers on every page. Registration by itself confers no authority. For each installed day, either the complete native list root and sums must match the authorized roster or the outgoing finalized state must prove the v2 pair commitment, roster and replacement weights. Each signing call supplies the exact authenticated nine bytes per row. The transient copy expires at transaction end.

[masks.py](masks.py) uses four 256-bit words for each participation set, two bytes per permutation position and the native grouped vote counts. It retains key ID translation across days. This is a bounded single-committee profile with eight slots per epoch, 300 seconds per slot, 288 slots per day, gapless headers and the recorded rule schedule. The verifier checks selected E, the prior state at E+15, realization at E+16 and signed support through E+23. Only E becomes the accepted checkpoint. In particular the outgoing roster must justify E5736 by slot 5759 and E6024 by slot 6047 before the corresponding day changes.

[flow.py](flow.py) and [transport.py](transport.py) implement the handoff. Pass the following inner ABI bytes to either `prepare(bytes)` for a partial result or `advance(bytes)` for the final result.

```python
encode([LINK + "[]", "bytes", "bytes", "uint8", "uint8"],
       [[link], rows, memo, start, stop])
```

Each call includes the complete same link. Process frames in the half-open interval from start to stop, beginning at zero with empty memo. Preparation ends before eight and emits `Prepared(bytes32 indexed scope,uint8 indexed stop,bytes32 indexed tag,bytes state)`. A subsequent caller takes that event's state as memo, uses its stop as the next start and checks `prepared(tag)`. The controller enforces these hashes with standard ABI encoding.

```solidity
scope = keccak256(abi.encode(address(this), bootstrap, uint32(29), accepted.blockRoot,
    supportedSlot, day, authorized[day], d.rowsHash, keccak256(abi.encode(links))));
tag = keccak256(abi.encode(scope, stop, keccak256(state)));
```

Progress consumes a persistent entry per distinct tag. The caller must recover the event data and original link and rows for a continuation. A caller can also restart at zero. No caller reserves the next position. Until completion the accepted state, support slot, successor authorization and overlap observations stay unchanged. Only `advance` ending at eight can publish. Previous tags remain stored but no longer match once the accepted head changes.

[drill.py](drill.py) checks two callers preparing to frames three and two independently, a second caller resuming three through five and the first completing from five. Early publication, completion by preparation and stale continuation all reverted. The regular run also rejects duplicate preparation, a changed memo, wrong cursor, changed link and a truncated weight list.

## Prague receipts

Gas used and input bytes include construction, identity and daily setup and all successful calls. Anvil used chain 31337, a 30,000,000 block gas limit, a 16,000,000 transaction limit, a 125,000-byte input bound and zero value. These are execution measurements on synthetic inputs. They do not estimate fees on a live chain.

| 256f route | Direct gas, 68 calls | Split gas, 91 calls | Direct bytes | Split bytes |
| --- | ---: | ---: | ---: | ---: |
| Full +8 | 299,131,632 | 317,583,989 | 1,094,286 | 2,036,522 |
| Full +16 | 299,239,582 | 317,691,867 | 1,094,286 | 2,036,522 |
| Reuse +8 | 298,185,535 | 316,643,892 | 1,098,766 | 2,041,002 |
| Reuse +16 | 298,297,485 | 316,755,770 | 1,098,766 | 2,041,002 |

Offsets apply to both post-activation selections, at 5760 and 6048 plus the stated offset. For the same offset all four paths produced identical ordered link digests, tallies, selected roots and V29 observations. All 256 seats were eligible. Seven committees supplied 224 votes per window. The +16 path ended at E6064 with 33,228,360 of 37,923,840 weight and root `053f748aca1af1542b131c10a4c1ced2530b75d37bc0b650468d6c21b2c2c7f6`.

On reuse +16, deployment cost 21,964,957 gas, eight pages 13,754,312, registration 766,380, twenty installations 18,019,740 and two replacements 809,248. Direct advances used 242,982,848 gas. The split used 138,219,486 for preparations and 123,221,647 for advances. Failed controls cost another 7,894,260 for 23 direct refusals and 19,048,725 for 28 split refusals.

The 1,024g genesis run took 48 successes, 83,497,064 gas and 376,766 input bytes. Thirty-two pages consumed 55,020,176 gas. Registration used 2,996,530 gas and the largest input at 84,100 bytes. Installation used 3,515,401 gas, the largest charge. Five refusals cost another 9,857,636 gas.

## Reproduction

Run from the checkout root with the offline Foundry tools, pinned Python environment and hidden launcher. Set `$V28` to the packed 256-seat V28 build directory and `$W` to a fresh external scratch directory. Set `$A256` to the closed 256f archive and `$A1024` to the pinned genesis input. Set `$Oracle` to the independent [256f reader](../r20_large_input/source.py) report. Reserve fresh child names on each run. Redirect each invocation into its own local log.

```powershell
$py = '../.venv/Scripts/python.exe'
$pin = '32033ef909a8c4018b321b06b1b1f657849f98262f8c82587d4e16e2865b3ed9'
python ../run.py $py -B -m research.r20_large.build $V28 "$W/b3" 256
python ../run.py $py -B -m research.r20_large.run $A256 "$W/b3" "$W/split" 256
python ../run.py $py -B -m research.r20_large.run $A256 "$W/b3" "$W/direct" 256 --stops 8
python ../run.py $py -B -m research.r20_large.compare "$W/split" $Oracle $pin --direct "$W/direct"
python ../run.py $py -B -m research.r20_large.drill $A256 "$W/b3" "$W/drill1"
python ../run.py $py -B -m research.r20_large.build $V28 "$W/b1024" 1024
python ../run.py $py -B -m research.r20_large.edges "$W/b1024" "$W/edge1"
python ../run.py $py -B -m research.r20_large.run $A1024 "$W/b1024" "$W/gen1024" 1024 --genesis
```

[compare.py](compare.py) checks the pinned builds, individual calldata hashes, published claims, refusal selectors and receipt totals against each run and the independent predictions. For these eight paths its JSON object serialized with Python `json.dumps(result, sort_keys=True).encode()` has SHA-256 `163d50315d60c4949f01685f2c6e4bb926039f4e6741c79bd6de0ea1a9ebda0b`. Local timestamps and block identifiers varied across repeated genesis runs. [edges.py](edges.py) compares the complete shuffled permutation at both sizes in four epochs using synthetic seeds. These eight checks exercise the high indices separately from the signed replay.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
