"""Reproduce ancestry and transaction witnesses from a pinned native replay.

Use the run_native_history positional arguments. Pass --module with the
coordinator's chain-block/src/history_proof.rs, and --ancestor HEIGHT or
--transaction HEIGHT:INDEX for each requested opening. The index is zero based.
The native proof module is hash-pinned and installed only in the temporary
source archive. Verification of signed transactions stays in the native library.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

if __package__:
    from . import run_native_history as history
else:
    import run_native_history as history

SOURCE = Path(__file__).with_name("native_opening.rs")
PROOF_SHA256 = "bd52a2bfe6ad19d8629287086c188c31d26c38edbd2736c7da57d82e7f7cc498"


def module_bytes(path):
    src = path.read_bytes().replace(b"\r\n", b"\n")
    if sha256(src).hexdigest() != PROOF_SHA256:
        raise ValueError("Unexpected native proof library")
    return src


def install_reader(client, module):
    # The pinned chain-block revision predates this one additive native module.
    library = client / "crates/chain-block/src"
    with (library / "history_proof.rs").open("xb") as file:
        file.write(module)
    with (library / "lib.rs").open("ab") as file:
        file.write(b"\npub mod history_proof;\n")
    binary = client / "crates/chain-node/src/bin/native_opening"
    binary.mkdir(parents=True)
    digest = sha256(module)
    for filename, source in (("main.rs", SOURCE), ("native_history.rs", history.SOURCE)):
        data = source.read_bytes()
        (binary / filename).write_bytes(data)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return "chain-node", "native_opening", digest.hexdigest()


def transaction(value):
    try:
        height, index = map(int, value.split(":"))
    except ValueError as error:
        raise argparse.ArgumentTypeError("Expected HEIGHT:INDEX") from error
    if not 0 < height < 2**64 or not 0 <= index < 2**16:
        raise argparse.ArgumentTypeError("Invalid transaction position")
    return [height, index]


def run(args):
    module = module_bytes(args.module)
    original = args.pin.read_bytes()
    pin = json.loads(original)
    if not (args.ancestor or args.transaction) or any(not 0 <= n < 2**64 for n in args.ancestor):
        raise ValueError("Specify at least one valid ancestor or transaction")
    pin.update(ancestorHeights=args.ancestor, transactionPositions=args.transaction,
               proofModuleSha256=PROOF_SHA256, basePinSha256=sha256(original).hexdigest())
    with tempfile.TemporaryDirectory() as temp:
        args.pin = Path(temp) / "request.json"
        args.pin.write_text(json.dumps(pin, sort_keys=True), encoding="utf-8")
        history.run(args, install=lambda client: install_reader(client, module))


if __name__ == "__main__":
    parser = history.arguments(__doc__, clock=True)
    parser.add_argument("--module", type=Path, required=True)
    parser.add_argument("--ancestor", type=int, action="append", default=[])
    parser.add_argument("--transaction", type=transaction, action="append", default=[])
    run(parser.parse_args())
