# Security policy

This repository contains an experimental verifier and test assets. No version supports custody of real funds.

## Report a vulnerability

Keep suspected vulnerabilities out of public issues, pull requests and waves, including links to logs or test cases that reveal the problem.

Open [Report a vulnerability](https://github.com/6529-Collections/6529-bridge/security/advisories/new) or choose **Security** → **Report a vulnerability** in this repository. GitHub sends the report privately to the maintainers.

Include the commit you tested, the affected contract or file, and what you expected and observed. Describe the impact. For a checkpoint or payment discrepancy, name the test fixture and the first check or balance that differed. Include steps to reproduce it locally with synthetic data if you can.

Never send private keys, recovery phrases or access tokens. Remove personal details and confidential data from logs and screenshots before sharing them. Do not move real assets to demonstrate a finding.

## Authority and scope

The [checkpoint verifier](docs/architecture.md) and the [decision account](docs/protocol.md) use separate histories. A checkpoint authenticates a state commitment. The decision account controls an Ethereum balance and checks the authority behind an instruction before spending it.

### Decision account

The initial snapshot must come from an independently verified source. Its tip, chain ID and destination account bind the protocol to one history. A separate fork can choose its own starting state. Verify the deployed bytecode, constructor inputs and address independently before treating an instance as canonical.

* Source validators attest a transition. The contract checks their signatures and the full voting denominator. It relies on them to run the native rules correctly. The Ethereum verifier does not derive voting power from historical Ethereum ownership or replay native transaction execution.
* The native test issuer uses a control grant in the signed registry. Its signature alone cannot move anything. A relayer cannot choose the beneficiary or install an authority. There is no owner override, proxy, upgrade key, pause key or emergency release.
* A valid decision can spend the entire decision account balance and grant lasting allowances. A runtime hash pins a proxy's code but cannot freeze the implementation behind it. A target can change storage or external dependencies before a call. Source governance must assess those effects.
* A missing signer, unavailable proof or unexecutable instruction can delay later actions. Each instruction has a terminal expiry path. Unavailability of the underlying proof can still strand funds.
* Ethereum receipts rely on a recent trusted beacon checkpoint, a fork schedule, sync committee signatures and the light client assumptions. The Ethereum side still relies on BLS. An old checkpoint cannot silently become current.

## Limits of the Keccak trial

The [single-call experiment](docs/results/continuation.md) starts from a synthetic history. The reader relies on the previous gate checks and the saved voting state at 320. It accepts one specific continuation from 296 to 304 under the same authority. It cannot establish the starting roster, handle arbitrary gaps or authorize a key change on its own. A delivery record on a local chain establishes no right to real funds. The [review guide](docs/audit/community-review.md) separates these assumptions from the payment tests.

## Before a live trial

Require an adopted source rule and governance authorization, independently reproducible genesis and transition evidence, live validator inputs, and a tested Ethereum checkpoint rotation process. Prove the identity and TDH rules used for each asset. Test loss of data, delays, equivocation and interrupted recovery. Verify cost and liveness at full validator scale.

Use independently reproduced builds and inspect code, constructor data and addresses. Commission independent reviews of the cryptography, contracts and cross-chain accounting. Resolve findings and repeat those reviews after material changes. The [review checklist](REVIEWING.md) records what can be checked today.

An off-chain incident response can warn users and stop submitting new traffic. It has no power to authorize an alternative root or transfer escrow.
