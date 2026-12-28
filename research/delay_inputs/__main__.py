"""Export parent proofs for delayed compact endorsements on the stock 30s schedule.

Run from the repository root with python -m research.delay_inputs VALIDATOR WORK
ARCHIVE PIN.json NEW_OUTPUT. Use a local Validator repository, private scratch
space and a closed signed archive with its independently supplied history pin.
The reader checks the full native history before publishing any openings.
"""

from hashlib import sha256

from checked_schedule import run_native_history as history
from tools.r19 import compact_input

REVISION = "756669ad3bce2bfc89af45da0f9fca295fac6674"


def install_reader(client):
    # Extend the existing reader only inside the temporary build archive.
    # Keep its proof.verify, block selection, replay and publication unchanged.
    original = compact_input.SOURCE.read_text(encoding="utf-8")
    insertion = "    let mut wanted = vec![\n        keys::finality(),"
    if original.count(insertion) != 1:
        raise ValueError("Unexpected compact parent proof selection")
    extra = """
        keys::participation(t - 2),
        keys::checkpoint(t - 3),
        keys::checkpoint(t - 4),"""
    # capture only runs for t >= 4. StateProof also authenticates absence
    # after pruning. An absent checkpoint cannot establish an older root.
    main = original.replace(insertion, insertion + extra)
    binary = client / "crates/chain-node/src/bin/delay_inputs"
    binary.mkdir(parents=True)
    digest = sha256()
    for filename, data in (("main.rs", main.encode()), ("native_history.rs", history.SOURCE.read_bytes())):
        (binary / filename).write_bytes(data)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return "chain-node", "delay_inputs", digest.hexdigest()


def main():
    if history.STOCK_VALIDATOR != REVISION:
        raise ValueError("Unexpected stock Validator revision")
    args = history.arguments(__doc__).parse_args()
    args.slot_ms = 30000
    history.run(args, install=install_reader)


if __name__ == "__main__":
    main()
