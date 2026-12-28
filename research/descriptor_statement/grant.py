"""Compare two independent program layouts for exactly the same nine blocks."""

import json
from hashlib import sha256

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.sepolia import raw
from tools.r19.shs_cost import tagged

from .expected import ROW

GRANTS = {
    1000: "5f8ae859f2c612df6d2abc5fdb7ab2fdd374b6d4c08ad157d2807f3411fff8af",
    2000: "8cbceaf9fb3198d1524be094ac1b4710991a1f7a071d3cfdb76ddbce63157e41",
    4096: "25b866d4647a4518b734eaec59c784a0766dfb328a8df3add5052db3214ccb12",
}


def group(proposer, voters, proposal, randao, vote):
    return tagged(
        "6529.Pilot.DutyGroup.v1",
        ["uint32"] + ["bytes32"] * 4,
        [proposer, proposal, randao, vote, keccak(encode(["uint32[]"], [voters]))],
    )


def grant_profile(file, size, data, reference):
    buf = file.read_bytes()
    check(sha256(buf).hexdigest() == GRANTS[size], "different grant inputs")
    expected = json.loads(buf)
    rows = []
    roots = data["roots"]
    for slot, (old, f, ref) in enumerate(
        zip(data["frames"], expected["frames"], reference, strict=True), 312
    ):
        state, proposer, _, _, _, voters, _, _ = old
        network = state[0]
        duty = slot - 1
        source_epoch = 37 if slot == 312 else 38
        target_epoch = duty // 8
        proposal = tagged(
            "6529.ChainProposal.v1",
            ["bytes32", "uint64", "bytes32"],
            [network, slot, roots[slot]],
        )
        randao = tagged(
            "6529.ChainRandao.v1", ["bytes32", "uint64"], [network, slot // 8]
        )
        vote = tagged(
            "6529.ChainVote.v1",
            [
                "bytes32",
                "uint64",
                "bytes32",
                "uint64",
                "bytes32",
                "uint64",
                "bytes32",
                "bytes32",
            ],
            [
                network,
                duty,
                roots[duty],
                source_epoch,
                roots[8 * source_epoch],
                target_epoch,
                roots[8 * target_epoch],
                state[11],
            ],
        )
        duty_frame = group(proposer, voters, proposal, randao, vote)
        row = (*ref[:5], duty_frame)
        check(
            expected["count"] == size
            and expected["roster"] == "0x" + state[11].hex()
            and slot == f["slot"]
            and proposer == f["proposerIndex"]
            and list(voters) == f["voters"]
            and [proposal, randao, vote, duty_frame]
            == [
                raw(f[key])
                for key in ("proposalDigest", "randaoDigest", "voteDigest", "dutyFrame")
            ]
            and encode([ROW], [row]) == raw(f["frameBytes"]),
            "different duty inputs",
        )
        rows.append(row)
    all_bytes = encode(
        ["bytes32", "uint32", "bytes32", "bytes32", "bytes32", "uint256", ROW + "[9]"],
        [
            keccak(b"6529.Pilot.GrantFrames.v1"),
            size,
            raw(expected["config"]),
            raw(expected["grant"]),
            raw(expected["roster"]),
            9,
            rows,
        ],
    )
    check(
        all_bytes == raw(expected["publicPreimage"])
        and keccak(all_bytes) == raw(expected["public32"]),
        "wrong grant ABI",
    )
    return expected, tuple(rows)
