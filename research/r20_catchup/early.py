"""V33 supports a shorter same-day endorsement after reaching native weight."""

from research.long_link.build import replace


def flexible(host):
    # The selected state, the executed target, its prior epoch and the actual
    # support window still have to pass all native checks. T is the epoch
    # start. Its first potential vote cannot appear until the next slot.
    for before, after in (
        ("            32\n", "            33\n"),
        ("uint32(32),accepted.blockRoot", "uint32(33),accepted.blockRoot"),
        ("supportedSlot != e.slot + 23", "!_supported(e.slot)"),
        ("e.slot + 23 != supportedSlot", "!_supported(e.slot)"),
        ("supportedSlot != s.slot + 23", "!_supported(s.slot)"),
        ("link.suffix.length != 8", "link.suffix.length < 2 || link.suffix.length > 8"),
        ("start>stop || stop>8", "start>stop || stop>link.suffix.length"),
        (
            "if(stop<8) return abi.encode(w);",
            "if(stop<link.suffix.length) return abi.encode(w);",
        ),
        (
            "w.slot!=e.slot+23 || w.epoch!=e.epoch+2 || w.height!=e.height+23",
            "w.slot!=e.slot+15+stop || w.epoch!=e.epoch+2 || w.height!=e.height+15+stop",
        ),
        (
            "links.length!=1 || start>=stop || stop>8",
            "links.length!=1 || start>=stop || stop>8 || stop>links[0].suffix.length",
        ),
        ("if(stop<8 && progress", "if(stop<link.suffix.length && progress"),
        ("if(stop==8) return state;", "if(stop==link.suffix.length) return state;"),
        (
            "    uint64 public supportedSlot;",
            """    uint64 public supportedSlot;

    // A shorter proof changes when support was measured. It cannot change
    // the selected checkpoint, FFG threshold or effective roster day.
    function _supported(uint64 slot) internal view returns (bool) {
        return supportedSlot >= slot + 17 && supportedSlot <= slot + 23;
    }""",
        ),
    ):
        host = replace(host, before, after)
    return host


def permit(text):
    text = replace(
        text,
        "interface IBoundArchive {",
        """interface IBoundArchive {
    function supportedSlot() external view returns (uint64);""",
    )
    text = replace(
        text,
        "// seven subsequent supporting frames before midnight is the fix.",
        "// subsequent supporting votes before midnight is the fix.\n        uint64 through = book.supportedSlot();",
    )
    text = replace(
        text,
        "e.slot + 24 != slot || book.authorized",
        "e.slot + 24 != slot || through < e.slot + 17 || through >= slot || book.authorized",
    )
    return replace(
        text,
        "e.slot + 16, e.slot + 23, e.rosterRoot",
        "e.slot + 16, through, e.rosterRoot",
    )
