# Contributing

Choose the claim your change affects. For a checkpoint, start with the [verifier architecture](docs/architecture.md). For worker compensation, follow the [funding and settlement rules](research/paid_relay/README.md). For an application, identify the [record it reads](docs/integrators/README.md) or the [instruction it executes](docs/protocol.md).

Describe any change to authority, value or finality in a design decision and explain the effect on users. Get maintainer agreement on the intended behavior before changing it. Keep contracts, test vectors, reference implementations and specifications together.

Use the [test guide](docs/testing.md) to reproduce the relevant result and the [review process](docs/review-process.md) to plan the pull request. Contributors using coding agents must also follow the [repository instructions](AGENTS.md).

Use short branches and a pull request. Include evidence from [the checks](REVIEWING.md) and identify any assumption a test replaces. Use generated test keys only. Never commit credentials, personal paths, production signing material or deployment output.

Use Solidity 0.8.37 and Foundry 1.7.1. Prefer custom errors and explicit widths. Emit events for changes to externally relevant state. Keep funding and settlement separate. Never introduce a privileged root setter, generic call path from vault custody or authority to bypass verification. Keep new proof experiments outside the execution path until reviewed.

Run 6529 Writer 0.10.2 on the changed documentation. Keep review policy on the trusted base branch and credentials outside this repository. Independent human review is required before any decision to use real assets.
