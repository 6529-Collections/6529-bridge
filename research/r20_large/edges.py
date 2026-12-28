"""Test exact shuffle and mask widths without a bridge or signature."""

import argparse
import subprocess
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check

from .build import fresh, reserve, source, verify, wide

TEST = """// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;
import {R20Roster} from "./r19/native/R20Roster.sol";
contract ShuffleCheck {
    using R20Roster for R20Roster.Day;
    R20Roster.Day private day;

    function check(uint16 n,uint64 epoch,bytes32 digest) private {
        day.count=n;
        bytes memory cached;
        uint256[4] memory seen;
        uint256 count;
        for(uint64 i;i<8;i++) {
            uint64 slot=epoch*8+i;
            (uint32[] memory indices,bytes memory order)=day.committee(bytes32(uint256(1)),slot,bytes32(uint256(2)),cached);
            require(indices.length==n/8 && keccak256(order)==digest);
            for (uint256 j;j<indices.length;j++) {
                uint256 p=indices[j];
                require(p<n && !R20Roster.has(seen,p));
                require(p==((uint16(uint8(order[2*count]))<<8)|uint8(order[count*2+1])));
                seen[p>>8]|=uint256(1)<<(p&255);
                count++;
            }
            if(i==3) cached=new bytes(0);
            else cached=order;
        }
        require(count==n && R20Roster.has(seen,n-1));
        for(uint256 j;j<4;j++) require(seen[j]==(j<n/256?type(uint256).max:0));
    }
"""


def exercise(build, work):
    verify(build, 1024)
    fresh(work, [build])
    pins = {
        "foundry.toml": "e1d04366f729619f2617a0a503f8cac707f96a6843238e7fb749efae9b970161",
        "test/r19/CheckpointBls.sol": "91c86f574d16e8a95a7cd340658b902357c00a31ca47a3135ec615325911dc0a",
        "test/r19/native/R20Roster.sol": "1402f689b5771abd7802277a09571e4432346b228451120a56c67da1f1ab8011",
    }
    for name, pin in pins.items():
        s = (build / "lab" / name).read_bytes()
        check(sha256(s).hexdigest() == pin, "generated dependency")
        wide.v25.put(work, name, s.decode())
    tests = TEST
    for n in (256, 1024):
        for epoch in (35, 719, 724, 760):
            groups = source.committee(
                (1).to_bytes(32, "big"), epoch, (2).to_bytes(32, "big"), n
            )
            digest = keccak(
                b"".join(k.to_bytes(2, "big") for group in groups for k in group)
            )
            tests += f"    function testShuffle{n}e{epoch}() external {{check({n},{epoch},0x{digest.hex()});}}\n"
    wide.v25.put(work, "test/ShuffleCheck.t.sol", tests + "}\n")
    subprocess.run(
        [
            "forge",
            "test",
            "--root",
            str(work),
            "--match-contract",
            "ShuffleCheck",
            "--offline",
            "-j",
            "1",
        ],
        cwd=work,
        stdin=subprocess.DEVNULL,
        check=True,
    )
    reserve(work)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("build", type=Path)
    cli.add_argument("work", type=Path)
    args = cli.parse_args()
    exercise(args.build.resolve(), args.work.resolve())
