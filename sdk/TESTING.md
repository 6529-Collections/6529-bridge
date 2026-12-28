# Test the SDK examples

Use the [SDK setup](README.md#run-the-example) to install the locked dependencies and build with Node 22.12 or later. From the `sdk` directory, run the offline checks.

```sh
node test/sdk.test.mjs
node test/readme.mjs
```

The [example test](test/readme.mjs) checks every `node examples/` and `node dist/` command in the SDK guide's `sh` blocks. It compares the documented commands against a separate list, then runs the fixed argument lists directly. Markdown supplies no executable code. Each child process uses the built CLI or a fixture generator. A temporary directory holds the generated files, so the test leaves your example outputs alone.

| Scenario | What to look for |
| --- | --- |
| Help, inspection and verification | Help explains the trust boundary. Inspection alone marks the record unverified. The pinned example verifies twelve paths. |
| Claims | An absent reputation record returns JSON `null`. A missing proof fails. The Art example distinguishes a personal rating from the total. |
| Authorization | A local record is valid up to the exclusive expiry. The CLI cannot tell whether another caller has already used it. |
| Delivery | The SDK encodes the direct verifier call. Receipt checks bind the sender, verifier, calldata, gas cost and checkpoint. |
| Checkpoints | The examples cover a missed boundary, delayed support, a new roster and two projected hash-based signature histories. |

A passing run ends with a summary of the documented commands and expected refusals. Each expected refusal must return status 1, write no result to standard output and print the expected diagnostic on standard error.

If a command drifts, compare the reported line in [the guide](README.md) with the test case. Check the fixture pins and the CLI arguments before changing either file. The test uses synthetic checkpoints. It cannot establish native finality, authenticate a live Ethereum response or confirm a relay received payment. The [contract tests](../docs/testing.md) cover separate behavior.

[Integration guide](../docs/integrators/README.md)
