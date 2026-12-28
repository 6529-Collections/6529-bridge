"""Check supplemental test signatures offline with leanVM or draft EIP-8483.

Use python -m checked_schedule.run_lean_reference in a separate bridge
environment with py-lean-pq==0.26.0 installed from a verified wheel.
Source: https://github.com/leanEthereum/leanVM/tree/bindings-v0.26.0/bindings/python

The fixtures supply signed messages. This checks neither BLS nor live finality.
"""

import argparse
from contextlib import ExitStack
from pathlib import Path

from reader.codec import check
from tools.r19 import daily_sync, native_daily, synchronized, validator_window
from tools.r19.daily_cost import chain
from tools.r19.draft_verifier import DraftVerifier
from tools.r19.sepolia import raw
from tools.r19.sync_signer import LeanReference, NATIVE_VERSION

# The six-day historical pin and the registry used by SynchronizedStandingTest.
DAILY = raw("e8dda2efc8b5b0137f39c6c84f293d2007e3de329201c84bb43e23e13afb3207")
REGISTRY = raw("1b7062b3d0a3fcbaaba9d115c906f91320e67c4b9b36456db3126f2728d812c9")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", action="store_true", help="test the draft's bytecode on a fresh Anvil")
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("daily", help="Six days and the separate key renewal")
    standing = modes.add_parser("standing", help="Three Rule 19 checkpoints")
    standing.add_argument("source", type=Path, help="Checked synthetic stream directory")
    standing.add_argument("records", type=Path, help="Matching Validator record directory")
    native = modes.add_parser("native-daily", help="Eight supplemental daily votes per seat")
    window = modes.add_parser("window", help="Eight supplemental checkpoints per seat")
    window.add_argument("fixture", type=Path)
    for command in (native, window):
        command.add_argument("pin", type=raw, help="Independently recorded starting pin in hex")
    args = parser.parse_args()
    with ExitStack() as stack:
        if args.draft:
            verifier = DraftVerifier(stack.enter_context(chain()))
            label = "EIP-8483 draft"
        else:
            verifier = LeanReference()
            label = f"py-lean-pq {NATIVE_VERSION}"
        run(verifier, args)
        print(f"{label} verified {verifier.accepted} supplemental signatures ({args.mode})")


def run(verifier, args):
    if args.mode == "daily":
        daily_sync.verify(verifier, daily_sync.FIXTURE.read_bytes(), DAILY)
        expected = 42
    elif args.mode == "standing":
        ids, duties = synchronized.inputs(args.source, args.records)
        pin = synchronized.verify(verifier, ids, duties, synchronized.PUBLIC.read_bytes())
        check(pin == REGISTRY, "different standing registry")
        expected = 15
    elif args.mode == "native-daily":
        native_daily.verify(verifier, native_daily.FIXTURE.read_bytes(), args.pin)
        expected = 48
    else:
        validator_window.verify(verifier, args.fixture.read_bytes(), args.pin)
        expected = 48
    check(verifier.accepted == expected, "unexpected signature count")


if __name__ == "__main__":
    main()
