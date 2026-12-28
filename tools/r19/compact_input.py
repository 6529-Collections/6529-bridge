"""Replay one pinned synthetic history and open the compact finality inputs.

Use the same offline Validator source, input, pin and history digest as
checked_schedule.run_native_evidence. Use a fresh private output directory.
The separate 30-second synthetic profile requires --slot-ms 30000.
"""

from hashlib import sha256
from pathlib import Path

from checked_schedule import run_native_history as history

SOURCE = Path(__file__).with_suffix(".rs")


def install_reader(client):
    binary = client / "crates/chain-node/src/bin/compact_input"
    binary.mkdir(parents=True)
    digest = sha256()
    for filename, source in (("main.rs", SOURCE), ("native_history.rs", history.SOURCE)):
        data = source.read_bytes()
        (binary / filename).write_bytes(data)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return "chain-node", "compact_input", digest.hexdigest()


if __name__ == "__main__":
    history.run(history.arguments(__doc__, clock=True).parse_args(), install=install_reader)
