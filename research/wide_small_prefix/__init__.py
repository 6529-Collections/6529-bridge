"""Synthetic 2k and 4k setup only."""


def install(lab, archive, companion, seats):
    from .replay import install as replay
    return replay(lab, archive, companion, seats)
