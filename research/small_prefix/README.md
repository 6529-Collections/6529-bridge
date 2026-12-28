# Local 1,000-seat BLS predecessor

This experiment reads the archived Trial 05 bootstrap and the eight signed slots 280–287. It verifies the same genesis, active and first flags, weighted native rosters, 264 and 279 state openings, three ancestry paths, finality, proposal and reveal signatures, committees, vote multiplicities and participation as the frozen reweight prefix. The only final checkpoint published is slot 264. The later slot 287 is the SHS parent. This short path still relies on native execution by validators, the independently selected lab bootstrap and the trial's specific uninterrupted epoch. It performs no general fork choice or active-network operation.

## Split

The controller constructor takes the original bootstrap tuple, expected digest, enrollment and eight fixed helper addresses in the order shown in `build.json`. It verifies each runtime hash before using the helper, including before checking the genesis anchor. All eight helpers have empty storage layouts and no immutables. The relay keeps ownership of state. Named selectors use read-only external calls to pinned contracts. The receipt binds the controller, bootstrap, head and exact payload. There is no delegatecall, upgrade function or operator role. The store is still created by the controller from pinned SeatBook initcode. This preserves the original assignment of the sole writer and excludes imported store contents.

Each of the 32 pages per day has 32 seats except the final eight. The native weighted tree promotes unpaired nodes unchanged. Five siblings plus the two totals take 216 bytes. Day two supplies new weights against the unchanged full membership and opens to the independently authorized root. Any change in membership is outside this profile. Relay senders alternate. One submits prepare and another completes.

## Evidence

The earlier ordered journal and this variant had identical 23,556-byte prepare and 15,332-byte complete calls, submitters, six decoded events, 41 shared function signatures and all three original constructor inputs. ShortProofs is deployed separately in place of startProofs. Eight wrong-helper trials and 24 per-slot negative checks refused. These extra checks were local simulations and are excluded from transaction totals. A clean compiler pass reproduced all ten creation and runtime hashes. Two independent Prague runs matched all 76 calls including gas, input and event hashes. Transcript file digests can differ because each local chain has new timestamps.

The independent Amsterdam execution-specs run 01 used commit `16898000911c1e3caa57be08509536c10ae92d3e` and charged 1,530 gas per new state byte. The prefix-only cross-check bound the first 76 calls to the smaller journal, read the per-call receipts, verified logs, input hashes, state continuity and artifact hashes, and recomputed the state charges. State bytes include code, 120 per new account and 64 per new slot.

| Phase | Calls | Charged gas | Largest before refund |
| --- | ---: | ---: | ---: |
| Eight helpers, window, store | 10 | 108,886,303 | 15,293,989 |
| Initial pages | 32 | 295,330,741 | 9,696,604 |
| Prepare | 1 | 10,923,788 | 10,923,788 |
| Complete | 1 | 13,269,836 | 13,281,452 |
| New weights | 32 | 29,022,647 | 1,174,528 |
| Entire prefix | 76 | 457,433,315 | 15,293,989 |

The window created 8,184 runtime bytes, one account and 21 slots. Its 14,761,440 state gas plus 532,549 execution left 706,011 of 16,000,000. Total prefix state charge was 401,940,180 and total input was 365,007 bytes. Proof submission, role registration and consumption after this predecessor are measured separately. These estimates concern a synthetic fork configuration only.

## Reproduction

Set `BRIDGE_SHS_ARCHIVES` to the directory containing the sealed seat archives and their `old-openings-279` companion directory.

From the trial root run the Python module `research.small_prefix.split` and then `research.small_prefix` in a fresh output tree. For the clean comparison use modules `research.small_prefix.split --small-prefix-rebuild` and `research.small_prefix.compare --small-prefix-rebuild` in a fresh reproduction tree. The comparison requires the exact frozen original and split journals. `research.small_prefix.eels` reads the retained Amsterdam records without rerunning the fork.

The evidence directory at `../finality/small-prefix` contains `calls.jsonl`, `result.json`, `reproduction/comparison.json` and `eels-summary.json`. The initial compile included an unused import in DutyView. It was removed for the clean standalone rebuild. This affects only the compiler metadata. Both builds reproduced all ten exact creation and runtime bytecode pairs, and the independent run uses the original pinned artifacts.

[Deployment and transaction limits](../signatures.md#deployment-and-transaction-limits) · [Research index](../README.md)
