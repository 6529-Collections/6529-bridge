"""Equivalence and refusal checks on the exact sealed frames. No alternate block construction."""

from hashlib import sha256

from reader.codec import check
from research.r20_compact.source import history
from research.r20_native.replay import describe

from .index import WIDTH, HistoryIndex

BAD = bytes(32)


def endpoints(source, old, end):
    return {
        "old_root": source.initial[2]
        if old == 0
        else describe(source.frames[old - 1])[1],
        "end_root": describe(source.frames[end - 1])[1],
        "accumulator": source.frames[end - 1][1][15],
    }


def flip(data, i=0):
    return data[:i] + bytes([data[i] ^ 1]) + data[i + 1 :]


def tests(source, index, work):
    frames = source.frames
    args = (source.clock, source.initial, source.pin)
    failures = []

    def reject(label, fn):
        try:
            fn()
        except ValueError:
            failures.append(label)
        else:
            raise ValueError("failed to reject " + label)

    # Earlier E and an odd tail remain usable after further appends.
    digest = sha256()
    cases = {(a, e) for e in range(1, 19) for a in range(e)}
    for power in (5, 6, 7, 8, 9, 10, 11, 12):
        for delta in (-1, 0, 1):
            end = (1 << power) + delta
            cases.add((end // 2, end))
    for end in (len(frames) - 1, len(frames)):
        cases.add((end - 1, end))
    occupied = [i for i, f in enumerate(frames) if f[-1]]
    cases.update((i, 5776) for i in occupied)
    for old, end in sorted(cases):
        actual = index.history(old, end, **endpoints(source, old, end))
        check(actual == history(frames, old, end), "noncanonical history bytes")
        digest.update(actual)

    exact = endpoints(source, 3, 17)
    for key, value in exact.items():
        reject(
            "wrong " + key,
            lambda k=key, v=value: index.history(3, 17, **{**exact, k: flip(v)}),
        )
    for a, e in ((0, 0), (-1, 1), (4, 3), (3, 3), (3, len(frames) + 1), (True, 17)):
        reject(f"range {a}/{e}", lambda old=a, end=e: index.history(old, end, **exact))

    reject(
        "anchor pin",
        lambda: HistoryIndex(source.clock, source.initial, flip(source.pin)),
    )
    x = HistoryIndex(*args)
    reject("gap at start", lambda: x.append(frames[1]))
    x.extend(iter(frames[:4]))
    reject("gap", lambda: x.append(frames[5]))
    reject("duplicate", lambda: x.append(frames[3]))
    frame = frames[4]
    body = 422 + 25 * int.from_bytes(frame[0][322:326], "big")
    for name, pos in (
        ("parent", 60),
        ("height", 52),
        ("time", body + 26),
        ("context", body + 145),
        ("section count", body + 13),
    ):
        reject(name, lambda offset=pos: x.append((flip(frame[0], offset), *frame[1:])))
    check(x.count == 4, "failed frame changed count")
    x.append(frame)
    check(
        x.history(4, 5, **endpoints(source, 4, 5)) == history(frames, 4, 5),
        "append after refusal",
    )

    # Restart at a non-power-of-two prefix, then consume only its unindexed suffix.
    stop = occupied[0] if occupied else len(frames) - 37
    restart = HistoryIndex(*args)
    restart.extend(frames[:stop])
    saved = work / "checkpoint.bin"
    restart.save(saved)
    commit = endpoints(source, 0, stop)
    del commit["old_root"]
    options = {"count": stop, **commit}
    data = saved.read_bytes()
    check(len(data) < 2**21, "oversize checkpoint")
    reject(
        "wrong saved count",
        lambda: HistoryIndex.load(saved, *args, **{**options, "count": stop + 1}),
    )
    for field in commit:
        reject(
            "wrong restart " + field,
            lambda k=field: HistoryIndex.load(
                saved, *args, **{**options, k: flip(commit[k])}
            ),
        )
    bad = work / "changed.bin"
    for name, changed in (
        ("magic", flip(data)),
        ("trailing", data + b"0"),
        ("truncated", data[:-1]),
        ("branch", flip(data, len(data) - WIDTH + 32)),
        ("leaf", flip(data, len(data) - WIDTH + 99)),
        ("wrong transaction root", flip(data, len(data) - WIDTH + 145)),
        ("transaction count", flip(data, len(data) - 1)),
    ):
        bad.write_bytes(changed)
        reject(name, lambda: HistoryIndex.load(bad, *args, **options))
    restored = HistoryIndex.load(saved, *args, **options)
    if occupied:
        check(occupied == [5767, 5768, 5769, 5770], "different transaction heights")
        fr = frames[stop]
        txid, sig = fr[-1][0]
        for label, txs in (
            ("omitted", ()),
            ("wrong id", ((flip(txid), sig),)),
            ("wrong signatures", ((txid, flip(sig)),)),
            ("extra", fr[-1] * 2),
        ):
            reject(label, lambda items=txs: restored.append((*fr[:-1], items)))
        check(restored.count == stop, "transaction refusal changed prefix")
    restored.extend(frames[stop:])
    final = endpoints(source, stop, len(frames))
    check(
        restored.count == len(frames)
        and restored.history(stop, len(frames), **final)
        == index.history(stop, len(frames), **final)
        == history(frames, stop, len(frames)),
        "restored proof",
    )
    return {
        "rejected": failures,
        "matchingCases": len(cases),
        "sha256": digest.hexdigest(),
        "transactionHeights": [i + 1 for i in occupied],
        "resumeAt": stop,
    }
