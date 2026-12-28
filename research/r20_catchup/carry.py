"""Bind partial validation to the consensus frontier, independent of an app read."""

from research.long_link.build import replace


def stable(host):
    # publishFix changes only the application archive. It cannot change
    # accepted, authorization, support, rows or any part of the next link.
    # The publishing methods still enforce ancestry from the live app root.
    host = replace(host, "            31\n", "            32\n")
    host = replace(
        host,
        "uint32(31),accepted.blockRoot,published.blockRoot,",
        "uint32(32),accepted.blockRoot,",
    )
    host = replace(
        host,
        "mapping(bytes32=>bool) public prepared;",
        "mapping(bytes32=>mapping(uint8=>bytes32)) public progress;",
    )
    host = replace(
        host,
        "        } else if(!prepared[keccak256(abi.encode(scope,start,keccak256(memo)))]) revert BadSequence();",
        """        } else {
            bytes32 old = progress[scope][start];
            if(old==0 || old!=keccak256(abi.encode(scope,start,keccak256(memo)))) revert BadSequence();
        }
        if(stop<8 && progress[scope][stop]!=0) revert AlreadyInstalled();""",
    )
    return replace(
        host,
        "        if(prepared[tag]) revert AlreadyInstalled();\n        prepared[tag]=true;",
        "        if(tag==0) revert BadSequence();\n        progress[scope][stop]=tag;",
    )
