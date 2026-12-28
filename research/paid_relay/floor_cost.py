"""Attribute the calldata floor of the exact paid follow-up across its two transactions."""
import json

from eth_abi import decode

from research.indexed.compile_lab import HERE, check
from research.indexed.replay import selector
from .combined import floor
from .trial import ARGS, fixtures


def parts(payload, blobs):
    """Every remaining byte includes selectors, offsets, size words and padding."""
    costs = {k: floor(blob) - 21000 for k, blob in blobs.items()}
    cost = floor(payload)
    extra = cost - 21000 - sum(costs.values())
    check(extra >= 0, "overlapping charges")
    return dict(total=cost, fields=costs, overhead=extra, base=21000, size=len(payload))


def report(*, compact=False):
    spec = json.loads((HERE / "cached.json").read_bytes())
    first, last = fixtures(spec["tests"]["two"]["steps"][-1])
    if compact:
        from .wire19 import stage
        first = stage(first)
    last = selector("confirmPaid(bytes,bytes)") + last[4:]
    prior, context, prefix, packet, hint, frame, evidence = decode(ARGS, first[4:])
    report, proof = decode(["bytes", "bytes"], last[4:])
    n = 2 + 32 * int.from_bytes(evidence[:2], "big")
    check(n < len(evidence) and n + 2 + 32 * int.from_bytes(evidence[n:n+2], "big") == len(evidence),
          "opening lengths")
    a = parts(first, dict(prior=prior, context=b"".join(context), prefix=prefix, packet=packet, hint=hint,
                          frame=frame, fixed=evidence[2:n], dynamic=evidence[n+2:]))
    b = parts(last, dict(report=report, proof=proof))
    total = a["total"] + b["total"]
    check(total == (5_327_100 if compact else 5_360_140), "calldata drift")
    return dict(prepare=a, confirm=b, total=total, minimumNonzeroBytesToRemove=(total - 5_000_000)//40 + 1)


def compression():
    """Measure reversible byte encodings. A raw codec here has no on-chain decoder."""
    from zlib import compress, decompress
    spec = json.loads((HERE / "cached.json").read_bytes())
    first, last = fixtures(spec["tests"]["two"]["steps"][-1])
    _, _, _, _, _, _, evidence = decode(ARGS, first[4:])
    _, proof = decode(["bytes", "bytes"], last[4:])
    n = 2 + 32 * int.from_bytes(evidence[:2], "big")
    results = {}
    for kind, data in (("proof", proof), ("fixed", evidence[2:n]), ("dynamic", evidence[n+2:])):
        packed = compress(data, 9)
        check(decompress(packed) == data, "round trip")
        results[kind] = dict(original=len(data), zlib=len(packed),
                             gasBefore=floor(data)-21000, gasAfter=floor(packed)-21000)
    return results


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compact", action="store_true")
    parser.add_argument("--sizes", action="store_true")
    args = parser.parse_args()
    if args.sizes:
        print(json.dumps(compression(), indent=2))
    else:
        print(json.dumps(report(compact=args.compact), indent=2))
