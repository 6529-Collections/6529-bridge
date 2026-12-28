"""Post-run differential check against independent sealed source reports."""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_abi import decode

from reader.codec import check, num, parse
from research.stock_index.ce import block_root
from research.stock_recovery.builder import LINK, encode_link
from research.stock_refresh.producer import EXPECTED, ROUTE, START, sealed
from tools.r19.compact import hx

REF = (
    "a2900868a766452b0735203e158e44fa081fa46fcfa070adc9415e944e57afa8",
    "efeac244123ed14aa93a91977c16477f88a09ece81b16a6142021cb9550518a3",
    "5920b343da9dae40a5eb38dbffe7af0f828853edd5cbaa4253af6977edefddc4",
    "182bf0af1993cb620c110e45eb8e9793e8c22d7b5e60a41914b10954b1746258",
)


def compare(output, references):
    entries = {}
    for i, pin in enumerate(REF):
        slot = START + 24 * i
        refbytes = (references / f"{slot}.json").read_bytes()
        check(sha256(refbytes).hexdigest() == pin, "wrong independent report")
        ref = parse(refbytes)
        folder = output / str(slot)
        report = parse((folder / "offer.json").read_bytes())
        origin, last = report["origin"], ref["last"]
        check(
            report["pin"] == ref["tipSha256"] == sealed(slot).tip_sha256
            and report["tip"] == ref["slot"] == slot
            and report["route"] == ref["routeSha256"] == ROUTE
            and report["finalized"] == ref["finalizedEpoch"]
            and report["checked"]["history"] == ref["historySha256"].removeprefix("0x")
            and origin
            == {
                "root": last["root"],
                "epoch": last["epoch"],
                "height": last["height"],
                "day": last["day"] + 1,
                "authorized": last["next"],
                "accepted": ref["genesis"],
            },
            "different route, cut or origin",
        )
        path = folder / "advance.bin"
        offer = report["proposal"]
        if i == 0:
            check(
                offer is None and not path.exists() and not ref["links"],
                "early publication",
            )
            continue
        encoded = path.read_bytes()
        (link,) = decode([LINK], encoded)
        e = (slot - 24) // 8
        selection = offer["selection"]
        check(
            sha256(encoded).hexdigest() == offer["sha256"] == EXPECTED[e]
            and encode_link(link) == encoded
            and len(encoded) == offer["length"]
            and sha256(link[2][0]).hexdigest() == offer["acceptedPath"]
            and sha256(link[-1]).hexdigest() == offer["rosterPath"],
            "different ABI",
        )
        parent = selection["parentRoot"]
        check(len(link[6]) == selection["frames"] == 9, "wrong frame count")
        for height, frame in enumerate(link[6], selection["target"]):
            block = frame[0]
            check(
                num(block[52:60]) == height <= slot and hx(block[60:92]) == parent,
                "different frame",
            )
            parent = hx(block_root(block))
        check(parent == selection["supportRoot"], "wrong terminal header")
        entries[str(e)] = offer
        check(entries.keys() == ref["links"].keys(), "different published choices")
        for epoch, item in entries.items():
            baseline = ref["links"][epoch]
            check(
                item["selection"] == baseline["selection"]
                and item["length"] == baseline["abiBytes"]
                and item["sha256"] == baseline["abiSha256"]
                and item["acceptedPath"] == baseline["acceptedPath"]
                and item["rosterPath"] == baseline["rosterPath"],
                "different prior or current choice",
            )
        print(
            slot,
            e,
            "matched",
            len(entries),
            "eligible retained targets",
            offer["sha256"],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("references", type=Path)
    args = parser.parse_args()
    compare(args.output, args.references)
