"""Build or verify supplemental signature proofs on local Validator fixtures.

Use a separate environment with the same leanVM wheel as run_lean_reference.
The expected keys and all 40-byte messages must come from the pinned source.
This does not prove chain execution, consensus, a score or Ethereum finality.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter, process_time

from eth_abi import decode

from reader.codec import check
from tools.r19 import block_readings, native_daily, validator_window
from tools.r19.proof_size import sizes
from tools.r19.sepolia import raw
from tools.r19.sync_signer import LeanReference, NATIVE_VERSION


def group(keys, message, shares):
    check(len(keys) == len(set(keys)) == 6 and len(shares) == 2264 * 6, "incomplete source")
    return tuple((key, message, shares[i * 2264:(i + 1) * 2264]) for i, key in enumerate(keys))


def source(metric, expected):
    if metric == "daily":
        data = native_daily.FIXTURE.read_bytes()
        start, steps = decode(native_daily.TYPES, data)
        check(native_daily.pin(start) == expected, "different daily enrollment")
        previous = start[1]
        for i, (day, header, vote, _, _) in enumerate(steps):
            check(day[0] == native_daily.FIRST + i and header[0] == start[2], "wrong daily source")
            message = native_daily.message(start, previous, day)
            yield group(start[-1], message, vote[4])
            previous = day[1]
    else:
        start, rows = block_readings.inputs(metric, expected)
        previous = start[1]
        for i, (block, frame, _, _) in enumerate(rows):
            _, message = validator_window.duty(start, previous, i, frame[0])
            yield group(start[-1], message, frame[-1])
            previous = block.root


def checked_proof(binding, proof, claims):
    check(len(set(claims)) == len(claims), "duplicate claims")
    result = binding.Aggregate.from_bytes(proof, xmss_claims=claims)
    check(sorted(result.xmss_claims) == sorted(claims) and not result.sphincs_claims, "different statement")
    return result


def run(metric, expected, directory, *, build):
    started = perf_counter()
    slots = tuple(source(metric, expected))
    check(len(slots) == 8, "incomplete history")
    all_votes = sum(slots, ())
    native = LeanReference()
    binding = native.binding
    if build:
        directory.mkdir(parents=True, exist_ok=False)
    load_ms = round((perf_counter() - started) * 1000, 3)
    clock = perf_counter()
    binding.setup(2)
    binding.set_low_memory(True)
    setup_ms = round((perf_counter() - clock) * 1000, 3)
    rows = []

    def job(name, votes, children=None):
        claims = [(key, message) for key, message, _ in votes]
        path = directory / (name + ".proof")
        row = dict(job=name, count=len(votes))
        if build:
            clock, cpu = perf_counter(), process_time()
            result = (binding.aggregate(children=children) if children else binding.aggregate(xmss=votes))
            payload = result.to_bytes()
            row.update(prove_ms=round((perf_counter() - clock) * 1000, 3),
                       cpu_ms=round((process_time() - cpu) * 1000, 3))
        else:
            payload = path.read_bytes()
        clock = perf_counter()
        accepted = checked_proof(binding, payload, claims)
        row["verify_ms"] = round((perf_counter() - clock) * 1000, 3)
        if build:
            with path.open("xb") as output:
                output.write(payload)
        row.update(sizes(votes, payload))
        row["sha256"] = sha256(payload).hexdigest()
        rows.append(row)
        return accepted

    children = [job(f"sample-{i + 1}", votes) for i, votes in enumerate(slots)]
    job("direct", all_votes)
    job("recursive", all_votes, children)
    return dict(version=NATIVE_VERSION, history=metric, anchor=expected.hex(), load_ms=load_ms,
                setup_ms=setup_ms, total_ms=round((perf_counter() - started) * 1000, 3), results=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("build", "check"))
    parser.add_argument("metric", choices=(*block_readings.TYPES, "daily"))
    parser.add_argument("anchor", type=raw)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.metric, args.anchor, args.directory, build=args.mode == "build"), indent=2))
