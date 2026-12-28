# Signed decision history

The [decision account](../docs/protocol.md) uses this history to authorize two Ethereum instructions. The [independent reader](../reader/README.md) checks the certificates and instructions directly against the exported bytes.

[replay.json](replay.json) carries eight signed epochs from the local validator candidate. Two instances execute the same synthetic blocks. Each verifies the proposal, votes and state locally. Anyone can derive the fixture keys. These files cannot establish authority on a live network.

The candidate uses the real Rust block builder and execution engine with a test substitute for the original BLS layer. Each epoch adds a real SLH-DSA-SHA2-128s proposal and 12 votes. The rule requires strictly more than two thirds of the complete roster by weight. A single 94,494-byte certificate covers one adjacent link. The test changes the first seat's key at epoch 4 and the weights at epoch 8. Total weight is 749 through epoch 7 and 1,200 at epoch 8.

## What the evidence opens

* The genesis object includes the starting grants, account anchors, beacon head and schedule and policy commitments. Its tip is `0x69ed0da0e057a0ede889e8272e99bf98e30bf440298eedd3ba9bea78992870c7`. A verifier needs an independent starting pin.
* Epoch 1 records two calls from [input.json](input.json). The first sends 0.1 test ETH. The second calls `transfer` for 73 base units. The synthetic account's active control key signs consecutive authorizations, each bound to the policy, decision ID and message leaf. The deadline is 1794641600 in **fixture Unix seconds**. This models account authorization. It does not calculate a governance outcome or require relayers to sign.
* Each epoch carries the exact header, target, certificate, proposer signature, roster and 18 state words including the tag. Word 15, counting from zero, holds the cumulative outbox in the experimental commitment. The base header commits the same state with word 15 zero. The transition binds both. Each `paths[i]` opens message i under that epoch. The outbox root is `0xdf86bab14cd90e88e3e0b2e216b469abd59f83fe582589d50f3e6f6fdb4f9beb`.
* The future roster appears in `tomorrowRoster` at epochs 2 and 6. It must match the roster used at epochs 4 and 8 respectively. Verifying a signature against a relayer's unanchored roster would be insufficient. The fixture includes the resulting weights. Establishing their derivation requires native replay or equivalent proof.
* Each `registry-N.bin` is the public preimage of epoch N's signed `transition.registry`. The exporter compares both execution instances and checks its SHA-256 against the original registry commitment. The active control grant starts at genesis on day 20769. The pending change in epochs 1–3 rotates a **validator** key on day 20770. Verify the two calls against the active authorization head from epoch 1. The head changes at epoch 4 even though the control key stays the same.

## Reproduce locally

Use a new directory outside any checkout. The source is the local validator candidate `cb21e0e8138eeeb4a543bb566be7ae1c63879fb4` with `crates/chain-pq` tree `87dc6daf7661e5dd53bf217a1cae233a1633be61`. This is the 0.31.12 candidate base plus the native consensus patch. The example needs Rust 1.96.0, the validator's C toolchain and an already populated Cargo cache. The following PowerShell 7.6 commands start in this replay directory. Set `$repo` to the local validator repository containing that object.

```powershell
$ErrorActionPreference = "Stop"
$kit = $PWD.Path
$source = "cb21e0e8138eeeb4a543bb566be7ae1c63879fb4"
$dir = (New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid()))).FullName
git -C $repo archive $source | tar.exe -xf - -C $dir
if ($LASTEXITCODE) { throw "Archive failed" }
Set-Location $dir
git -c core.autocrlf=false apply --whitespace=error "$kit/export.patch"
if ($LASTEXITCODE) { throw "Replay patch failed" }
git -c core.autocrlf=false apply --whitespace=error "$kit/registry.patch"
if ($LASTEXITCODE) { throw "Registry patch failed" }
$env:CARGO_TARGET_DIR = Join-Path $dir "target"
$env:CARGO_BUILD_JOBS = "2"
$env:CARGO_INCREMENTAL = "0"
$env:CARGO_PROFILE_DEV_DEBUG = "0"
$env:CARGO_PROFILE_RELEASE_DEBUG = "0"
$env:CARGO_PROFILE_RELEASE_LTO = "false"
$env:CARGO_PROFILE_RELEASE_CODEGEN_UNITS = "16"
New-Item -ItemType Directory -Path evidence | Out-Null
cargo run -j 2 --offline --locked --release -p chain-pq --example validator_replay -- "$kit/input.json" evidence > evidence/replay.json
if ($LASTEXITCODE) { throw "Replay failed" }
foreach ($file in @("replay.json") + (1..8 | ForEach-Object { "registry-$_.bin" })) {
    if ((Get-FileHash "evidence/$file").Hash -ne (Get-FileHash "$kit/$file").Hash) { throw "Mismatch in $file" }
}
cargo test --locked --offline --release -j 2 -p chain-pq --test native -- --include-ignored --test-threads=1
if ($LASTEXITCODE) { throw "Original replay test failed" }
```

The second patch adds an optional directory argument. Use an empty output directory each time. Existing binary files are never overwritten. The two runs here, with and without registry export, gave the same 2,220,007-byte JSON, SHA-256 `a87fc54f2f53b4e1cd5018657597cb031f9f6d7cefa4f1aec40e690cbe50ae39`. Both ended at `0xc79604d522d35cf6f1ffcc12111455613be1530a6417f9d37628d79ba2b5e0ed`. No Ethereum execution takes place in the Rust exporter.
