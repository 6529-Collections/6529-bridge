"""Use a sealed stock source for every link. The relayer supplies no signatures."""

import json
from hashlib import sha256

from eth_abi import encode

from reader.codec import check
from research.stock_windows import plan, terminal
from research.stock_windows.select import DAY, FIRST
from tools.r19 import compact, delayed
from tools.r19 import native_relay as wire
from tools.r19.sepolia import raw

LINK = delayed.LINK[:-1] + ",bytes)"


def inventory(reader):
    """Recompute the native exporter order without listing later files."""
    index = reader.index
    names = {}
    digest = sha256()
    prev = 0
    for h in range(1, index.height + 1):
        slot = index.slot(h)
        epoch = slot // 8
        if (slot % DAY <= 72 or slot % DAY >= 2616) and epoch > prev and epoch >= 4:
            if slot % 8:
                files = [f"h{epoch}.json"]
            else:
                files = [f"{epoch}.json"]
                if epoch == prev + 1:
                    files.append(f"p{epoch}.json")
            for name in files:
                data = (reader.material / name).read_bytes()
                for item in (name.encode(), data):
                    digest.update(len(item).to_bytes(8, "big"))
                    digest.update(item)
                names[name] = sha256(data).digest()
        prev = epoch
    check(
        len(names) == index.tip["openingCount"]
        and digest.hexdigest() == index.tip["openingsSha256"],
        "different native openings",
    )
    return names


def encode_link(link):
    return encode([LINK], [link])


class Builder:
    def __init__(self, reader):
        self.source = reader
        self.names = inventory(reader)
        self.start = reader.start

    def opening(self, name, row):
        check(name in self.names, "unobserved native proof")
        data = (self.source.material / name).read_bytes()
        check(sha256(data).digest() == self.names[name], "different native proof")
        obj = json.loads(data)
        check(
            all(obj[k] == row[k] for k in ("height", "slot", "epoch", "root")),
            "unrelated native proof",
        )
        return obj["proofs"]

    def route(self, days, *, epoch=None):
        route = plan(self.source, days)
        check(route["stop"] is None, "missing connected handover")
        end = terminal(self.source, route, epoch=epoch)
        return route, end

    def link(self, selection, origin, accepted=0):
        """The prior publication and the roster's origin can be separate ancestors."""
        b = self.source
        e, t = selection["epoch"], selection["targetEpoch"]
        selected = b.row(selection["height"])
        parent = b.row(selection["parent"])
        check(
            selected["root"] == selection["root"]
            and parent["root"] == selection["parentRoot"]
            and selection["result"] == "eligible"
            and origin[1] < selected["height"],
            "wrong route",
        )
        if origin[1] == 0:
            check(
                origin == (self.start[2], 0, 0) and selection["day"] == FIRST,
                "wrong genesis authority",
            )
        else:
            r = b.row(origin[1])
            check(
                raw(r["root"]) == origin[0]
                and r["epoch"] == origin[2]
                and r["day"] + 1 == selection["day"]
                and wire.state(r["state"])[12] == raw(selection["roster"]),
                "unrelated roster origin",
            )

        def path(h, row):
            return b.index.history_for(h, row["height"], row["state"])

        ancestry = (path(accepted, selected), path(selected["height"], parent))
        prior = path(origin[1], selected) if origin[1] != accepted else b""
        values = self.opening(f"p{t}.json", parent)
        base = [raw(values[k]) for k in compact.proofkeys(t, slot_ms=b.slot_ms)]
        base[7:7] = [
            raw(values[delayed.key(0x0C19, t - 2)]),
            delayed.checkpoint_key(values, e, t),
        ]
        proofs = []
        for height in selection["boundaries"]:
            r = b.row(height)
            key = ("h" if r["slot"] % 8 else "") + str(r["epoch"]) + ".json"
            proofs.append(raw(self.opening(key, r)["0x0c1a"]))
        frames = [
            wire.frame(b.row(h))
            for h in range(selection["target"], selection["support"] + 1)
        ]
        check(
            2 <= len(proofs) <= 3 and len(frames) == selection["frames"], "wrong suffix"
        )
        return (
            compact.point(selected),
            compact.point(parent),
            ancestry,
            wire.entries(b.lists[selected["day"]]),
            base,
            proofs,
            frames,
            prior,
        )
