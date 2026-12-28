"""Open multiple state keys at one finalized checkpoint in an offline history.

Use the run_native_history arguments. The pin must also contain stateKeys,
an ordered array of 1 to 64 distinct lowercase 0x-prefixed keys of 2 to 128
bytes. Supply the selected head that observes finalization. The claims.json
output names the earlier finalized record, never the unfinalized head.
"""

from hashlib import sha256
from pathlib import Path

if __package__:
    from . import run_native_history as history
else:
    import run_native_history as history

SOURCE = Path(__file__).with_name("native_claims.rs")


def install_reader(client):
    # Reuse Validator's normal library features without enabling test-chain.
    binary = client / "crates/chain-node/src/bin/native_claims"
    binary.mkdir(parents=True)
    digest = sha256()
    for filename, source in (("main.rs", SOURCE), ("native_history.rs", history.SOURCE)):
        data = source.read_bytes()
        (binary / filename).write_bytes(data)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return "chain-node", "native_claims", digest.hexdigest()


if __name__ == "__main__":
    history.run(history.arguments(__doc__).parse_args(), install=install_reader)
