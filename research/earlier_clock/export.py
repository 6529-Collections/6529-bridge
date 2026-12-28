"""Collect Finality, Meta and TDH day 20746 paths for every block of a closed 30s prefix.

Run python -m research.earlier_clock.export VALIDATOR WORK ARCHIVE PIN.json NEW_OUTPUT.
The pinned Validator replays the sealed input offline. Its disposable reader adds
three verified StateProof paths per block before publishing the complete directory.
"""

from hashlib import sha256

from checked_schedule import run_native_history as history
from research.delay_inputs.__main__ import REVISION
from tools.r19 import compact_input


def install_reader(client):
    original = compact_input.SOURCE.read_text(encoding="utf-8")
    anchor = "    let first = epoch > last;"
    if original.count(anchor) != 1:
        raise ValueError("Unexpected compact reader block selection")
    source = original.replace(anchor, """    rows.insert(
        format!("block-{}.json", h.height),
        openings(held, vec![keys::finality(), keys::meta(), keys::tdh_day(20_746)])?,
    );
""" + anchor)
    binary = client / "crates/chain-node/src/bin/earlier_clock"
    binary.mkdir(parents=True)
    digest = sha256()
    for name, data in (("main.rs", source.encode()), ("native_history.rs", history.SOURCE.read_bytes())):
        (binary / name).write_bytes(data)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return "chain-node", "earlier_clock", digest.hexdigest()


def main():
    if history.STOCK_VALIDATOR != REVISION:
        raise ValueError("Unexpected stock Validator revision")
    args = history.arguments(__doc__).parse_args()
    args.slot_ms = 30000
    history.run(args, install=install_reader)


if __name__ == "__main__":
    main()
