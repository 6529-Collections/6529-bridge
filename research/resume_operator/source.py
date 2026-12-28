"""Independent exports of one closed synthetic history."""

from time import perf_counter

from reader.codec import check
from research.long_link.archive import PINS, Archive, Sparse, pinned
from tools.r19.compact_cost import elapsed


class Packed(Archive):
    """Validate a second source with the same reader and length-framed digest."""

    def __init__(self, start, directory):
        n, digest, *_ = PINS["year"]
        path = directory / "blocks.bin"
        check(path.stat().st_size == 87_210_508, "packed history size")
        self.blocks = memoryview(pinned(path, digest))
        self.offsets = [0]
        for _ in range(n):
            begin = self.offsets[-1]
            length = int.from_bytes(self.blocks[begin : begin + 8], "big")
            end = begin + 8 + length
            check(422 <= length <= 65536 and end <= len(self.blocks), "block length")
            self.offsets.append(end)
        check(self.offsets[-1] == len(self.blocks), "trailing block")
        super().__init__(start, directory, "year")

    def signed(self, height):
        check(1 <= height < len(self.offsets), "packed height")
        return bytes(self.blocks[self.offsets[height - 1] + 8 : self.offsets[height]])


def choose(start, sources, attempts):
    """Try complete, independently pinned exports. Do not splice individual files."""
    for mode, directory in sources:
        begin = perf_counter()
        check(mode in ("split", "packed"), "unknown source")
        try:
            archive = (
                Archive(start, directory, "year")
                if mode == "split"
                else Packed(start, directory)
            )
            builder = Sparse(archive)
        except FileNotFoundError:
            result = "unavailable"
        except (ValueError, KeyError, TypeError, OSError, IndexError):
            result = "unusable"
        else:
            result = "ready"
        attempts.append({"source": mode, "status": result, "ms": elapsed(begin)})
        if result == "ready":
            return builder
    return None
