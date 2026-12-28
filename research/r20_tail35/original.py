"""Independent prefix feeder. The trusted host acknowledges each mined request."""

import json
import sys
from hashlib import sha256
from pathlib import Path


def main(folder, pin, end):
    manifest = (folder / "run.json").read_bytes()
    if sha256(manifest).hexdigest() != pin:
        raise ValueError("unapproved prefix")
    for row in json.loads(manifest)["receipts"]:
        n = row["number"]
        data = (folder / f"{n}.bin").read_bytes()
        if sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("different request")
        print(data.hex(), flush=True)
        if sys.stdin.readline() != "mined\n":
            raise ValueError("no confirmation")
        if n == end:
            return
    raise ValueError("missing prefix")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]))
