"""In-memory checks on each sealed fixture, using no second genesis import."""

from dataclasses import replace

from reader.codec import check, u

from .report import original
from .source import PREVIOUS, SLOTS, _replay, shorten


def _prefix(link, offset):
    return (*link[:5], [*link[5][:8], None, *link[5][9:]], link[-1][: offset + 1])


def _through(loaded, slot):
    return replace(
        loaded,
        frames=loaded.frames[:slot],
        paths={k: v for k, v in loaded.paths.items() if k <= slot},
        final={k: v for k, v in loaded.final.items() if v[0] <= slot},
    )


def _wrong_opening(loaded, slot, key, proof):
    paths = {**loaded.paths, slot: {**loaded.paths[slot], key: proof}}
    return replace(loaded, paths=paths)


def _refuse(link, loaded, reason):
    try:
        shorten(link, loaded)
    except ValueError as exc:
        check(reason in str(exc), "unexpected refusal: " + str(exc))
    else:
        raise ValueError("expected refusal: " + reason)


def controls(a):
    for slot in SLOTS:
        full = original(a, slot, PREVIOUS[slot])
        short, offset, credit = shorten(full, a)
        end = slot + 16 + offset
        clipped = _through(a, end)
        check(
            shorten(_prefix(full, offset), clipped) == (short, offset, credit),
            "read a later frame or opening",
        )
        _refuse(_prefix(full, offset - 1), clipped, "insufficient same-day support")

    # E6064. The archive has plenty of subsequent openings. None may rescue a
    # missing or mismatched opening at the first candidate that cleared quorum.
    key = "0x0c1a"
    mask_key = "0x0c19" + u(slot // 8 + 2).hex()
    p = _prefix(full, offset)
    for k in (key, mask_key):
        _refuse(p, _wrong_opening(a, end, k, None), "missing native opening")
        for src in (end - 1, end + 1):
            _refuse(p, _wrong_opening(a, end, k, a.paths[src][k]), "proof header")
    _refuse(p, _wrong_opening(a, slot + 16, mask_key, None), "missing native opening")
    _refuse(
        (*p[:2], p[2][:-1], *p[3:]),
        clipped,
        "wrong predecessor",
    )
    _refuse(
        (*p[:5], [p[5][1], *p[5][1:]], p[-1]),
        clipped,
        "wrong parent",
    )
    _refuse(
        (*p[:6], [*p[-1][:-1], full[-1][-1]]),
        clipped,
        "different signed frame",
    )
    _refuse(
        (*p[:6], [*p[-1][:-1], p[-1][-2]]),
        clipped,
        "different signed frame",
    )

    # Secondary route probe only. E5776 is not in the 22-link catch-up report.
    extra = original(a, 5776, 5736)
    _refuse(extra, a, "outside catch-up route")
    early, steps = _replay(extra, a, 5776, 5736)
    vote, proposer = {256: (28_926_736, 234), 1024: (401_102_944, 836)}[
        len(next(iter(a.rows.values())))
    ]
    check(
        steps[-1]["slot"] == 5798
        and steps[-1]["weight"] == vote
        and steps[1]["primary"] == proposer
        and early[5][8] == a.paths[5798][key],
        "independent extra route",
    )
    return {
        "clipped": len(SLOTS),
        "insufficient": len(SLOTS),
        "extra": [5776, steps[-1]["slot"], steps[-1]["weight"]],
    }
