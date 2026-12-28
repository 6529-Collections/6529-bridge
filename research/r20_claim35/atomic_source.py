"""Build the latest daily table from either independently sealed synthetic source."""

import json

from eth_abi import encode

from reader.codec import check, node, num, tagged
from tools.r19.daily_wallet import wallet_root
from tools.r19.shs_cost import hx, raw
from tools.r19.state_fixture import cycle_root

from .host import STANDING
from .native import CLOSED, Export, pinned, selected

SEALS = {
    256: (
        "972dda90aeb5bd6395eb5cc48e41e802d4b9f455d9f947a37f9e91a17d303654",
        "bd23868c0796583f1497974826fda5fb33648fd603aed904dba4779cd01de75b",
    ),
    1024: (CLOSED, "36db7d23819b6028425191978b298c46399bb86ae1177d09e7c2132db060b6f4"),
}


def reference(source, seats):
    seal, blocks = SEALS[seats]
    manifest = json.loads(pinned(source / "CLOSED.json", seal))
    files = manifest["sha256"]
    check(
        manifest["lastSlot"] == 6096
        and len(files) == 7225
        and files["history/blocks.bin"] == blocks,
        "closed source",
    )
    retained = {
        "profile.json",
        "history/states.json",
        "history/finalizations.json",
        "history/block-6000.ce",
    }
    inputs = {}
    for name, digest in files.items():
        data = pinned(source / name, digest)
        if name in retained:
            inputs[name] = json.loads(data) if name.endswith(".json") else data
    profile, states = inputs["profile.json"], inputs["history/states.json"]
    s, root, _ = selected(states, 6064)
    check(
        profile["fixture"]
        and not profile["actionIssued"]
        and len(states) == 6097
        and not any(t["hasUserTransactions"] for t in states[1:])
        and hx(s[0]) == profile["network"]
        and hx(s[16]) == profile["scheduleRoot"]
        and {"at": 6080, "epoch": 758, "root": hx(root)}
        in inputs["history/finalizations.json"],
        "source selection",
    )
    (day,) = (d for d in profile["syntheticDays"] if d["slot"] == 6000)
    item = raw(day["systemItem"])
    cycle = day["day"]
    check(
        cycle == 20766
        and item[:6] == bytes.fromhex("00010000511e")
        and inputs["history/block-6000.ce"].count(item) == 1
        and cycle_root(cycle, item[6:]) == selected(states, 6000)[0][8] == s[8],
        "daily commitment",
    )
    header = (
        cycle,
        item[14:46],
        num(item[46:54]),
        item[54:86],
        num(item[86:94]),
        num(item[126:130]),
        num(item[130:134]),
        num(item[134:142]),
        item[142:174],
        num(item[174:178]),
    )
    wallets = tuple(raw(w["wallet"]) for w in day["wallets"])
    standings = tuple((raw(w["cid"]), w["tdh"], w["tdh"], 1) for w in day["wallets"])
    check(
        sorted(set(wallets)) == list(wallets)
        and len(wallets) == header[5] == header[6] == seats
        and len({r[0] for r in standings}) == seats
        and sum(r[2] for r in standings) == header[7],
        "daily singleton profile",
    )
    level = tuple(
        tagged("6529.TdhWalletLeaf.v1", encode(["address", STANDING], [w, r]))
        for w, r in zip(wallets, standings, strict=True)
    )
    layers = []
    while len(level) > 1:
        layers.append(level)
        level = tuple(node(a, b) for a, b in zip(level[::2], level[1::2], strict=True))
    table = Export(header, wallets, standings, tuple(layers), item[94:126], s[8])
    check(
        all(
            wallet_root(w, table.opening(i), seats) == table.wallet_root
            for i, w in enumerate(wallets)
        ),
        "wallet paths",
    )
    details = {
        "closed": seal,
        "blocks": blocks,
        "root": hx(root),
        "nativeMs": s[3],
        "boundarySeconds": cycle * 86400,
        "cycle": cycle,
        "ruleId": hx(header[1]),
        "walletRoot": hx(table.wallet_root),
    }
    return states, {6064: table}, details
