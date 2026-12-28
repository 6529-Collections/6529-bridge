"""Explicitly select one of the precommitted synthetic experiments."""

from dataclasses import dataclass

from reader.codec import check

VERSIONS = {1000: 8, 2000: 10, 4096: 11}
# 39 signatures fit a bare 4,096-seat vote page. The application
# envelope around a full page crosses the transport limit by 92 bytes.
SIZES = {1000: (32, 42, 48), 2000: (32, 42, 46), 4096: (32, 38)}


def receipt_count(votes, size, next_size, replaced):
    """Each frame starts a new page. Takeover occurs within frame five."""
    check(len(votes) == 9 and 0 < size < votes[4] and next_size > 0, "page counts")

    def pages(n, width):
        return (n + width - 1) // width

    if not replaced:
        return 10 + sum(pages(n, size) for n in votes)
    return (
        10
        + sum(pages(n, size) for n in votes[:4])
        + 1
        # The replacement imports the unverified tail of the overlapping
        # page and preserves its own remaining page boundaries.
        + pages(votes[4], next_size) - size // next_size
        + sum(pages(n, next_size) for n in votes[5:])
    )


@dataclass(frozen=True)
class Trial:
    seats: int
    sliced: bool = False

    def __post_init__(self):
        check(self.seats in VERSIONS, "unknown trial")

    @property
    def version(self):
        if self.sliced:
            return {1000: 12, 2000: 13, 4096: 14}[self.seats]
        return VERSIONS[self.seats]

    @property
    def bridge(self):
        if self.sliced:
            return "SliceLink"
        return "ThousandLink" if self.seats == 1000 else "ManyLink"

    @property
    def wire(self):
        if self.sliced:
            from research.slice_link import wire
        else:
            from research.thousand_input import wire
        return wire

    def expand(self, args, frame):
        return self.wire.expand(args, frame) if self.sliced else args

    @property
    def duties(self):
        return "ThousandDuties" if self.seats == 1000 else "ManyDuties"

    def package(self, archive):
        if self.seats == 1000:
            from research.thousand_input import package

            return package(archive)
        from research.many_input import package

        return package(archive, self.seats)

    def prefix(self, lab, archive, companion=None):
        if companion is not None:
            from research.short_prefix import install

            return install(lab, archive, companion, seats=self.seats)
        if self.seats == 1000:
            from research.thousand_prefix import install

            return install(lab, archive)
        from research.many_prefix import install

        return install(lab, archive, self.seats)

    def roles(self, lab, archive):
        if self.seats == 1000:
            from research.thousand_roles.install import install

            return install(lab, archive)
        from research.many_roles.install import install

        return install(lab, archive, self.seats)

    def calls(self, data, size):
        if self.sliced:
            check(size == 32, "fixed-width compact page")
            return self.wire.payloads(data)
        check(size in SIZES[self.seats], "unsupported page size")
        return self.wire.payloads(data, size, seats=self.seats)
