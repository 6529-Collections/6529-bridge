"""Synthetic 1k setup only."""


def install(lab, archive, companion, seats=1000):
    from .replay import install as replay
    return replay(lab, archive, companion, seats)
