"""Run pure storage/committee tests on the generated roster in a fresh scratch root."""

import argparse
import os
from pathlib import Path

from reader.codec import check

from .build import ROOT, pages, reserve, v25, verify

TEST = """// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;
import {R20Roster} from "./r19/native/R20Roster.sol";

// Storage primitives only. No controller, authority or finalization is present.
contract WideEdges {
    using R20Roster for R20Roster.Day;
    R20Roster.Day private day;

    function testWeightRows() external {
        bytes memory data=abi.encodePacked(
            uint64(0), uint8(2), uint64(123), uint8(1), uint64(42), uint8(0)
        );
        data=bytes.concat(data,new bytes(252*9),abi.encodePacked(type(uint64).max,uint8(2)));
        day.store(data);
        bytes memory rows=day.loadRows();
        require(day.count==256 && keccak256(rows)==keccak256(data));
        require(R20Roster.rowAt(rows,0)==2 && R20Roster.activeAt(rows,0)==0);
        require(R20Roster.weightAt(rows,1)==123 && R20Roster.activeAt(rows,1)==0);
        require(R20Roster.weightAt(rows,2)==42 && R20Roster.activeAt(rows,2)==0);
        require(R20Roster.activeAt(rows,255)==type(uint64).max);
        require(day.pick(uint256(1)<<255,type(uint64).max-1,false)==255);
    }

    function testShuffleAllIndices() external {
        day.store(new bytes(9*256));
        bytes memory perm;
        uint256 seen;
        for(uint64 i=8; i<16; i++) {
            uint32[] memory indices;
            (indices,perm)=day.committee(bytes32(uint256(1)),i,0,perm);
            (uint32[] memory fresh,)=day.committee(bytes32(uint256(1)),i,0,new bytes(0));
            require(indices.length==32 && keccak256(abi.encode(indices))==keccak256(abi.encode(fresh)));
            for(uint256 j;j<indices.length;j++) seen|=uint256(1)<<indices[j];
        }
        require(seen==type(uint256).max);
    }

    function write(bytes calldata rows) external { day.store(rows); }

    function testWidthAndReuse() external {
        for (uint256 n;n<3;n++) {
            bytes memory invalid=new bytes(n==0?0:n==1?8:9*257);
            try this.write(invalid) { revert(); } catch(bytes memory e) {
                require(bytes4(e)==R20Roster.WrongRoster.selector);
            }
        }
        day.store(new bytes(9));
        try this.write(new bytes(9)) { revert(); } catch(bytes memory e) {
            require(bytes4(e)==R20Roster.WrongRoster.selector);
        }
    }
}
"""


def test(build, work):
    check(
        verify(build, 256).get("packed")
        and not work.is_relative_to(ROOT)
        and not work.is_relative_to(build),
        "separate scratch only",
    )
    work.mkdir()
    reserve(work)
    tmp = work / "temp"
    tmp.mkdir()
    os.environ.update(TMP=str(tmp), TEMP=str(tmp))
    files = {
        "foundry.toml": "e1d04366f729619f2617a0a503f8cac707f96a6843238e7fb749efae9b970161",
        "test/r19/CheckpointBls.sol": "91c86f574d16e8a95a7cd340658b902357c00a31ca47a3135ec615325911dc0a",
        "test/r19/native/R20Roster.sol": "59f627f254c11cddcb218afd0f6678915ac2ff2dc2c1dfe882d9d06640f2c6f8",
    }
    for path, pin in files.items():
        v25.put(work, path, pages.load(build / "lab" / path, pin).decode())
    v25.put(work, "test/WideEdges.t.sol", TEST)
    v25.forge(work, "test", "--match-contract", "WideEdges")
    reserve(work)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("build", type=Path)
    cli.add_argument("work", type=Path)
    args = cli.parse_args()
    test(args.build.resolve(), args.work.resolve())
