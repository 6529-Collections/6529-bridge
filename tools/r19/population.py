"""Open synthetic Validator daily lists in a fresh local Prague EVM.

The benchmark pins the synthetic daily roots in size order.
No RPC option, credentials, signed source history or live destination.
"""

import argparse
import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from finality.codec import h, hx, word
from reader.codec import blob, check, num, parse, u, uint

from .daily_cost import chain
from .sepolia import ROOT, calldata, raw
from .shs_cost import Lab

NAME = "Population"
ROW = 73
CHUNK = 1024
MAX_KEYS = 4096
DATA_LIMIT = 130_000
SIZES = (6, 7, 32, 128, 512, 1000, 1601, 2000, 4096)
ROOTS_SHA256 = "91a122773e570dd7d7b84dac3a4d2182f15edccaf249f6b40e94e3728529ad5d"


def entry(row):
    check(len(row) == ROW and row[72] <= 2, "wrong row or flags")
    return row[:32], row[32:64], num(row[64:72]), row[72]


def _pair(left, right):
    return h("MerkleSumNode.v1", *left, *right), uint(left[1] + right[1])


@dataclass(frozen=True)
class Roster:
    root: bytes
    header: tuple
    preimage: bytes
    packed: bytes
    prefix: list
    levels: list

    @property
    def size(self):
        return self.header[1]

    def row(self, index):
        check(uint(index, 32) < self.size, "wrong entry index")
        return self.packed[index * ROW : (index + 1) * ROW]

    def path(self, index, level=0):
        """Omit the sibling at every odd carry. Index is local to this level."""
        check(
            uint(level, 32) < len(self.levels) and uint(index, 32) < len(self.levels[level]), "wrong position"
        )
        proof = b""
        for nodes in self.levels[level:-1]:
            if (index ^ 1) < len(nodes):
                digest, weight = nodes[index ^ 1]
                proof += digest + u(weight)
            index //= 2
        return proof

    def segments(self):
        check(self.size > CHUNK, "single segment")
        for start in range(0, self.size, CHUNK):
            data = self.packed[ROW * start : ROW * (start + CHUNK)]
            path = self.path(start // CHUNK, CHUNK.bit_length() - 1)
            yield start, data, path


def roster(day, data):
    """Rebuild the exact native LT-sum tree from packed public metadata."""
    count, tail = divmod(len(data), ROW)
    check(0 < count <= MAX_KEYS and tail == 0, "wrong population length")
    prefix = [0]
    nodes = []
    previous = None
    active = first = 0
    for start in range(0, len(data), ROW):
        key, account, weight, flags = entry(data[start : start + ROW])
        check(previous is None or previous < key, "wrong key order")
        previous = key
        active += weight if flags == 2 else 0
        first += weight if flags == 1 else 0
        prefix.append(uint(prefix[-1] + weight))
        nodes.append((h("ChainRosterLeaf.v1", key, account, weight, flags & 1, flags >> 1), weight))
    levels = [nodes]
    while len(nodes) > 1:
        nodes = [
            _pair(nodes[i], nodes[i + 1]) if i + 1 < len(nodes) else nodes[i] for i in range(0, len(nodes), 2)
        ]
        levels.append(nodes)
    top, total = nodes[0]
    check(total > 0, "zero total")
    header = uint(day, 32), count, top, total, active, first
    preimage = (
        keccak(b"6529.ChainRosterRoot.v1")
        + word(day)
        + word(count)
        + top
        + word(total)
        + word(active)
        + word(first)
    )
    return Roster(keccak(preimage), header, preimage, data, prefix, levels)


def load(directory, count):
    """The JSON and binary come from the same synthetic Validator export."""
    doc = parse((directory / f"{count}.json").read_bytes())
    positions = parse((directory / "positions" / f"{count}.json").read_bytes())
    check(
        all(positions[k] == doc[k] for k in ("day", "keys", "root", "top", "w", "x", "f")),
        "different position header",
    )
    doc["positions"] = positions["positions"]
    check(
        (doc["day"], doc["epoch"], doc["firstSlot"], doc["slotMs"], doc["slotsPerEpoch"])
        == (20747, 401, 3208, 30_000, 8)
        and blob(doc["network"]) == keccak(b"6529.RosterCostTest.network")
        and blob(doc["mix"]) == bytes([0x29]) * 32,
        "different synthetic profile",
    )
    data = (directory / f"{count}.bin").read_bytes()
    check(
        data == blob(doc["packed"], count * ROW) and sha256(data).hexdigest() == doc["packedSha256"],
        "different packed list",
    )
    view = roster(doc["day"], data)
    check(
        view.header
        == (
            doc["day"],
            uint(doc["keys"], 32),
            blob(doc["top"]),
            uint(doc["w"]),
            uint(doc["x"]),
            uint(doc["f"]),
        ),
        "different native metadata",
    )
    check(
        view.root == blob(doc["root"]) and view.preimage == blob(doc["rootPreimage"], 224),
        "different native commitment",
    )
    accounts = {entry(view.row(i))[1] for i in range(count)}
    check(len(accounts) == uint(doc["accounts"], 32), "different offline account count")
    return view, doc


def _complete(lab, view):
    expected = view.root, view.header
    data = calldata(lab.artifacts[NAME], "verify", *expected, view.packed)
    bound = len(raw(data))
    bills = []
    if bound <= DATA_LIMIT:
        answer, _ = lab.push(NAME, "verify", *expected, view.packed, seat=1, preview=2)
        check(answer == view.header[2], "different full top")
        bills.append(lab.receipts[-1])
    else:
        # Dry-run the unsplit opening to compare results. Only the smaller
        # transactions below can enter this experiment's receipt totals.
        full = lab.rpc("eth_call", dict(to=lab.addresses[NAME], gas=hex(16_000_000), data=data), "latest")
        check(raw(full) == view.header[2], "different unsplit top")
        for offset, rows, branch in view.segments():
            seat = 1 + len(bills) % 2
            answer, _ = lab.push(NAME, "append", *expected, offset, rows, branch, seat=seat, preview=3 - seat)
            bills.append(lab.receipts[-1])
            progress = decode(
                ["bytes32", "uint32", "uint64", "uint64", "uint64", "bool"],
                lab.call(NAME, "progress", view.root),
            )
            end = offset + len(rows) // ROW
            done = end == view.size
            check(
                answer == word(int(done))
                and progress[0] == view.row(end - 1)[:32]
                and progress[1] == end
                and progress[2] == view.prefix[end]
                and progress[5] == done,
                "wrong segment result",
            )
        check(progress[2:5] == view.header[3:], "different final totals")
    return dict(
        singleBytes=bound,
        transactions=len(bills),
        totalBytes=sum(t["size"] for t in bills),
        totalGas=sum(t["gas"] for t in bills),
        maxGas=max(t["gas"] for t in bills),
    )


def _check_member(view, index, answer):
    observed, prior = decode(["(bytes32,bytes32,uint64,uint8)", "uint64"], answer)
    check(
        observed == entry(view.row(index)) and prior == view.prefix[index],
        "different entry or weight interval",
    )
    return observed, prior


def _native_positions(lab, view, native):
    """Compare selected native paths and all eight unfiltered proposer intervals."""
    positions = {}
    for node in native["positions"]:
        index = uint(node["index"], 32)
        check(index < view.size and blob(node["leaf"]) == view.levels[0][index][0], "different native leaf")
        steps = [
            (level, bool((index >> level) & 1))
            for level, nodes in enumerate(view.levels[:-1])
            if ((index >> level) ^ 1) < len(nodes)
        ]
        check(steps == [(s["level"], s["left"]) for s in node["siblings"]], "different native orientation")
        branch = b"".join(blob(s["hash"]) + u(s["sum"]) for s in node["siblings"])
        check(branch == view.path(index) and index not in positions, "different native path")
        answer = lab.call(NAME, "member", view.root, view.header, index, view.row(index), branch)
        observed, prior = _check_member(view, index, answer)
        key, account, weight, flags = observed
        check(
            (key, account, weight, flags == 1, flags == 2, prior, prior + weight)
            == (
                blob(node["keyId"]),
                blob(node["account"]),
                node["weight"],
                node["first"],
                node["active"],
                node["before"],
                node["endExclusive"],
            ),
            "different native entry",
        )
        positions[index] = prior, weight, key
    check(len(native["proposers"]) == 8, "wrong slot count")
    for j, choice in enumerate(native["proposers"]):
        slot = uint(native["firstSlot"]) + j
        digest = h("ChainProposer.v1", blob(native["network"]), slot, blob(native["mix"]))
        draw = num(digest) % view.header[3]
        start, weight, key = positions[choice["index"]]
        check(
            (slot, digest, draw, start, weight, key, draw - start)
            == (
                choice["slot"],
                blob(choice["hash"]),
                choice["draw"],
                choice["before"],
                choice["weight"],
                blob(choice["keyId"]),
                choice["offset"],
            )
            and start <= draw < start + weight,
            "wrong unfiltered draw",
        )
    return len(positions)


def _member(lab, view, index):
    row, proof = view.row(index), view.path(index)
    answer, _ = lab.push(NAME, "member", view.root, view.header, index, row, proof, seat=2, preview=1)
    observed, prior = _check_member(view, index, answer)
    return dict(
        index=index,
        before=prior,
        weight=observed[2],
        pathBytes=len(proof),
        txBytes=lab.receipts[-1]["size"],
        gas=lab.receipts[-1]["gas"],
    )


def _refusals(lab, view):
    """Dry runs against the seven-entry native export, outside gas totals."""
    rows = view.packed
    changed = bytes([1 if rows[72] == 2 else 2])
    controls = {
        "flag": rows[:72] + changed + rows[73:],
        "bothFlags": rows[:72] + b"\x03" + rows[73:],
        "weight": rows[:71] + bytes([rows[71] ^ 1]) + rows[72:],
        "order": view.row(1) + view.row(0) + rows[2 * ROW :],
        "incomplete": rows[:-ROW],
    }

    def reject(error, method, *args):
        data = calldata(lab.artifacts[NAME], method, *args)
        lab.rpc(
            "eth_call",
            dict(to=lab.addresses[NAME], data=data),
            "latest",
            expected_error=hx(keccak(error.encode())[:4]),
        )

    for data in controls.values():
        reject("WrongRows()", "verify", view.root, view.header, data)
    reject("WrongBranch()", "member", view.root, view.header, 1, view.row(0), view.path(0))
    reject("WrongRoot()", "preimage", bytes(32), view.header)
    return [*controls, "position", "unknownRoot"]


def measure(lab, view, native):
    """Collect real local receipts. Draw selection stays outside this verifier."""
    answer, _ = lab.push(NAME, "preimage", view.root, view.header, seat=1, preview=2)
    check(decode(["bytes"], answer)[0] == view.preimage, "different preimage bytes")
    result = dict(
        keys=view.size,
        root=hx(view.root),
        packedBytes=len(view.packed),
        preimageGas=lab.receipts[-1]["gas"],
        preimageBytes=lab.receipts[-1]["size"],
    )
    result.update(_complete(lab, view))
    result["nativePositions"] = _native_positions(lab, view, native)
    result["selected"] = _member(lab, view, native["proposers"][0]["index"])
    first_due = next(index for groups in native["committees"] for group in groups for index in group)
    result["committeeEntry"] = _member(lab, view, first_due)
    result["last"] = _member(lab, view, view.size - 1)
    return result


def benchmark(directory, artifacts):
    samples = [load(directory, size) for size in SIZES]
    roots = b"".join(view.root for view, _ in samples)
    check(sha256(roots).hexdigest() == ROOTS_SHA256, "different synthetic roots")
    with chain() as rpc:
        lab = Lab(rpc, artifacts)
        code, _ = lab.push(NAME, "constructor")
        check(
            decode(["uint32"], lab.call(NAME, "CHUNK")) == (CHUNK,)
            and decode(["uint32"], lab.call(NAME, "MAX_KEYS")) == (MAX_KEYS,),
            "different EVM limits",
        )
        cases = [measure(lab, view, native) for view, native in samples]
        refusals = _refusals(lab, next(view for view, _ in samples if view.size == 7))
        return dict(
            runtimeBytes=len(code),
            runtimeHash=hx(keccak(code)),
            cases=cases,
            refusals=refusals,
            receipts=lab.receipts,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="synthetic native JSON and binary exports")
    parser.add_argument("--artifacts", type=Path, default=ROOT / "work/population-out")
    parser.add_argument("--output", type=Path, help="optional new private receipt log")
    args = parser.parse_args()
    result = benchmark(args.directory, args.artifacts)
    if args.output:
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(result, output, indent=2)
            output.write("\n")
    print("keys packedBytes singleBytes transactions totalBytes totalGas maxGas selectedGas lastGas")
    for case in result["cases"]:
        print(
            *(
                case[k]
                for k in (
                    "keys",
                    "packedBytes",
                    "singleBytes",
                    "transactions",
                    "totalBytes",
                    "totalGas",
                    "maxGas",
                )
            ),
            case["selected"]["gas"],
            case["last"]["gas"],
        )


if __name__ == "__main__":
    main()
