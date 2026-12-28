"""Build a fresh local verifier from the pinned compact replay and optional pair opening."""

import json
import shutil
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import replace
from research.r20_compact.build import DIR, compact, original, proofs
from research.r20_native.build import NATIVE, external_body, forge, generate, put

HERE = Path(__file__).resolve().parent
HELPER = Path("research/r20_reuse/PairPermit.sol")


def roster(code):
    code = replace(
        code,
        "        uint256 accountOrder;",
        """        uint256 accountOrder;
        bytes32 pairs;
        uint32 borrowedDay;""",
    )
    code = replace(
        code,
        "        bytes32[] memory hashes",
        """        bytes memory order = new bytes(0);
        bytes32[] memory hashes""",
    )
    code = replace(
        code,
        "            sums[i] = e.weight;",
        """            order = bytes.concat(order,e.pubkey,e.account);
            sums[i] = e.weight;""",
    )
    code = replace(
        code,
        "        d.accountOrder = byAccount(entries);",
        """        d.accountOrder = byAccount(entries);
        d.pairs = keccak256(order);""",
    )

    # Read immutable identities from the original installation. Use daily
    # weights and flags for every draw and participation sum.
    start = code.index("    function committee(")
    header, helpers = code[:start], code[start:]
    helpers = helpers.replace("d.ids.length", "d.weights.length")
    helpers = replace(
        helpers,
        "function window(Day storage d,",
        "function window(Day storage d, Day storage identities,",
    )
    helpers = replace(
        helpers,
        "        Day storage d,\n        bytes32 network,",
        "        Day storage d,\n        Day storage identities,\n        bytes32 network,",
    )
    helpers = replace(
        helpers, "window(d, epoch, seen)", "window(d, identities, epoch, seen)"
    )
    helpers = helpers.replace("d.ids[", "identities.ids[").replace(
        "d.accounts[", "identities.accounts["
    )
    check(
        helpers.count("identities.ids[") == 3
        and helpers.count("identities.accounts[") == 2,
        "unrecognized account logic",
    )
    return header + helpers


def pair(code, permit_pin):
    code = code.replace("R20Compact", "R20Pair")
    code = replace(code, "            21\n", "            24\n")
    code = replace(
        code,
        "import {FinalizedArchive,",
        'import {PairPermit} from "../../../research/r20_reuse/PairPermit.sol";\nimport {FinalizedArchive,',
    )
    code = replace(
        code,
        "R20Proofs helper) {",
        f"""R20Proofs helper, PairPermit binding) {{
        if (address(binding).codehash != 0x{permit_pin.hex()}) revert BadBootstrap();
        permit = binding;""",
    )
    code = replace(
        code,
        "    function latest()",
        (HERE / "reuse.sol.inc").read_text() + "\n    function latest()",
    )
    code = replace(
        code, "d.keys[d.ids[indices[j]]]", "_source(d).keys[_source(d).ids[indices[j]]]"
    )
    code = replace(code, "actors.keys[id]", "_source(actors).keys[id]")
    code = replace(code, "seen[e][d.ids[j]]", "seen[e][_source(d).ids[j]]")
    code = replace(
        code, "actors.proposer(\n", "actors.proposer(\n            _source(actors),\n"
    )
    code = code.replace("d.ids.length", "d.weights.length")
    check(
        code.count(".keys[") == 2 and code.count(".ids[") == 2 and "d.ids" not in code,
        "unbound key access",
    )
    return code


def artifact(out, name):
    return json.loads((out / f"{name}.sol/{name}.json").read_bytes())


def codehash(out, name):
    return keccak(bytes.fromhex(artifact(out, name)["deployedBytecode"]["object"][2:]))


def permit_for(clock):
    """Keep the original short experiment and the Rule 20 pilot distinct."""
    check(clock.slot_ms == 300000 and clock.first_day == 20746, "calendar")
    permit = (HERE / HELPER.name).read_text()
    if clock.days <= 19:
        check(clock.changes[-1][0] <= 18, "legacy permit cannot enable Rule 20")
        return permit
    # The pilot releases one new rule each UTC day. Only a day fixed
    # under Rule 20 may use the new plan. All older days take full lists.
    check(
        clock.changes == tuple((i + 1, i * 288) for i in range(20))
        and 21 <= clock.days <= 365,
        "expected twenty daily releases followed by a successor day",
    )
    permit = replace(
        permit,
        "day <= 20746 || day > 20764",
        f"day < 20766 || day > {clock.first_day + clock.days - 1}",
    )
    return replace(permit, "rule != e.rule", "rule != 20 || rule != e.rule")


def build(dest, clock, pin):
    dest = Path(dest).resolve()
    check(shutil.disk_usage(dest.parent).free > 19 * 2**30, "disk reserve")
    helper = permit_for(clock)
    work = generate(dest, clock)
    for name in (Path("src/Outbox.sol"), Path("test/r19/state/NativeHistory.sol")):
        put(work, name, original(name))
    put(work, DIR / "R20Proofs.sol", proofs(clock))
    put(work, HELPER, helper)
    path = NATIVE / "R20Roster.sol"
    put(work, path, roster((work / path).read_text()))
    external_body(work, pin)
    forge(work, "build", (DIR / "R20Proofs.sol").as_posix(), HELPER.as_posix())
    out = work / "work/foundry-out"
    native = (work / NATIVE / "R20Relay.sol").read_text()
    code = compact(clock, pin, codehash(out, "R20Proofs"), native)
    put(work, DIR / "R20Pair.sol", pair(code, codehash(out, "PairPermit")))
    forge(work, "build", (DIR / "R20Pair.sol").as_posix())
    for name in ("R20Body", "R20Evidence", "R20Proofs", "PairPermit", "R20Pair"):
        item = artifact(out, name)
        sizes = [
            (len(item[k]["object"]) - 2) // 2 for k in ("bytecode", "deployedBytecode")
        ]
        print(name, *sizes, flush=True)
        check(sizes[0] < 46000 and sizes[1] <= 24576, "size bound exceeded")
    return out
