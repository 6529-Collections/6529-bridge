"""Regression of the generated logic on existing signed 18-rule histories."""

import shutil
import sys
from pathlib import Path

from .build import NATIVE, ROOT, Clock, forge, generate, original, put, rename, replace


def regression(dest):
    clock = Clock(20746, 300000, tuple((i + 1, 288 * i) for i in range(18)), 18)
    work = generate(dest, clock, tx=False)
    for name in (
        "src/Outbox.sol",
        "src/r19/WalletTdhReader.sol",
        "src/r19/ICheckpoints.sol",
        "src/r19/IdentityReader.sol",
        "src/SLH.sol",
    ):
        put(work, name, original(name))
    name = NATIVE / "NativeStanding.sol"
    put(work, name, (ROOT / name).read_text())
    for name in (
        "fixtures/r19/native-votes.abi",
        "fixtures/r19/native/turn-refusal.abi",
        "fixtures/r19/native/shift/boundary.abi",
    ):
        (work / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, work / name)
    source = (ROOT / NATIVE / "NativeRelay.t.sol").read_text()
    source = replace(
        source,
        "require(source.authorized(20747) == next);",
        """require(source.authorized(20747) == next);
        {
            (bytes32 cp, uint64 epoch,,,,) = source.latest();
            (bytes32 checkpoint, bytes32 recorded, uint64 s, uint64 h) = source.authorization(20747);
            require(epoch == 33 && cp == checkpoint && recorded == source.head() && s == 280 && h == 279);
            require(source.observation(cp) != 0 && source.finalityDigest(cp) != 0);
            require(source.stateAt(epoch) == keccak256(abi.encode(keccak256("6529.State.v2"), frames[262].state)));
        }""",
    )
    put(work, NATIVE / "R20Relay.t.sol", rename(source))
    turn = (ROOT / NATIVE / "TurnRefusal.t.sol").read_text()
    put(work, NATIVE / "TurnRefusal.t.sol", rename(turn))
    # The prior fixture has no earlier StateV2 preimages. Use its pinned
    # last old state only as a negative control. It cannot publish any root.
    source = (ROOT / NATIVE / "ShiftBoundary.t.sol").read_text()
    source = (
        source[: source.index("    constructor(Start")]
        + """
    constructor(Start memory start, Prior memory p, Ffg.State memory f, bytes32 lastHead, bytes32 lastMix, bytes32 next)
        NativeRelay(0xe84c9c0c736c12120486e3f3c2ad3a150d0c8d2604d0c18dfe605420d794d8fc, start)
    {
        slot = 863;
        height = 851;
        head = lastHead;
        mix = lastMix;
        state = f;
        authorized[20748] = announced[20748] = p.roster;
        announced[20749] = next;
    }
}

"""
        + source[source.index("contract ShiftBoundaryTest") :]
    )
    source = replace(
        source,
        "abi.encode(start, prior)",
        "abi.encode(start, prior, batches[3].finality, batches[3].head, batches[3].mix, NEXT)",
    )
    source = (
        source[: source.index("        require(source.slot() == 832")]
        + """
        source.openRoster(20748, old);
    }

    function testNoFirstAuthorizationAtActivation() public {
        (NativeRoster.Entry[] memory incoming, Batch[] memory batches) = load();
        source.openRoster(20749, incoming);
        require(source.slot() == 863 && source.height() == 851 && source.authorized(20749) == 0);
        Ffg.State memory prior = source.finality();
        require(prior.finalized.epoch == 104 && prior.current.epoch == 106 && prior.current.root == E106);
        require(prior.previousWeight == 101931 && prior.currentWeight == 84592);
        Ffg.Weights memory old = Ffg.Weights(118013, 118013, 0, true);
        require(Ffg.step(prior, 107, E106, E107, old, old).finalized.root == E106);
        VM.expectRevert(NativeRelay.UnknownRoster.selector);
        source.relay(batches[4].frames);
        require(source.slot() == 863 && source.head() == batches[3].head);
        require(source.authorized(20749) == 0 && source.observation(E106) == 0);
    }
}
"""
    )
    put(work, NATIVE / "ShiftBoundary.t.sol", rename(source))
    forge(work, "test", "-vv")


if __name__ == "__main__":
    regression(Path(sys.argv[1]))
