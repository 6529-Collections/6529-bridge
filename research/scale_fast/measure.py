"""The PageVote wire format, routed to a separately registered FastVote."""

from research.scale_points import measure as pages

NAME = "FastVote"


class _Calls:
    """Preserve the exact checked PageVote client and the actual target's receipt labels."""

    def __init__(self, lab):
        self.lab = lab
        self.receipts = lab.receipts
        self.addresses = {**lab.addresses, pages.NAME: lab.addresses[NAME]}

    def call(self, name, *args):
        return self.lab.call(NAME if name == pages.NAME else name, *args)

    def push(self, name, *args, **kwargs):
        return self.lab.push(NAME if name == pages.NAME else name, *args, **kwargs)


def bind(lab, profile):
    return pages.bind(_Calls(lab), profile)


def deploy(lab, profile):
    lab.push(NAME, "constructor", lab.addresses["UnitRoster"])
    return bind(lab, profile)


def submit(lab, profile, row, seed_mix):
    return pages.submit(_Calls(lab), profile, row, seed_mix)


def verify(lab, profile, rows):
    return pages.verify(_Calls(lab), profile, rows)
