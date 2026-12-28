"""V38 first-inclusion tally and optional checked row transport."""

from pathlib import Path

from reader.codec import check
from research.long_link.build import replace
from research.r20_fast64.build import portion

HERE = Path(__file__).resolve().parent

LOAD = """    // Each module receives the same bytes from Route. Authenticate them
    // under the actual roster at each read, including resumed calls.
    function loadRows(Day storage d,bytes calldata supplied) internal view returns(bytes memory rows) {
        uint256 size=uint256(d.count)*9;
        if (size==0 || size!=supplied.length) revert WrongRoster();
        rows=new bytes(size+32);
        assembly ("memory-safe") {
            calldatacopy(add(rows,32),supplied.offset,size)
            mstore(add(add(rows,32),size),0)
            mstore(rows,size)
        }
        if (keccak256(rows)!=d.rowsHash) revert WrongRoster();
    }

"""


def roster(text, *, rows=True):
    marker = "    function rowAt("
    text = replace(
        text,
        marker,
        (HERE / "Tally.sol.inc").read_text(encoding="utf-8") + "\n" + marker,
    )
    if not rows:
        return text
    text = portion(
        text,
        "    /// All uses recheck the authenticated digest.",
        "    /// Full native LT-sum opening",
        LOAD,
    )
    text = replace(
        text,
        "function pick(Day storage d, uint256[4] memory mask,",
        "function pick(Day storage d, bytes memory rows, uint256[4] memory mask,",
    )
    text = replace(
        text,
        "        bytes memory rows=loadRows(d);\n        uint256 n=d.count;",
        "        uint256 n=d.count;",
    )
    text = replace(
        text,
        "        uint64 oldestEpoch\n    ) internal view returns (uint256) {",
        "        uint64 oldestEpoch, bytes calldata supplied\n    ) internal view returns (uint256) {\n        bytes memory rows=loadRows(d,supplied);",
    )
    text = replace(
        text,
        "        bytes memory rows=loadRows(d);\n        bytes32 account",
        "        bytes32 account",
    )
    check(text.count("pick(d, ") == 4, "unexpected draw count")
    return text.replace("pick(d, ", "pick(d, rows, ")


def host(text, *, rows=True):
    text = portion(
        text,
        "        uint64 active;\n        bytes memory rows=d.loadRows();",
        "        if (previous) w.base.seen = included;",
        """        uint64 active=R20Roster.tally(indices,vote.participants,d.loadRows(),included);
""",
    )
    if not rows:
        return text
    changes = (
        ("d.prepare(rows);", "d.loadRows(rows);"),
        ("Checks.begin,(link)", "Checks.begin,(link,rows)"),
        (
            "Resume.frames,(link,state,start,stop)",
            "Resume.frames,(link,state,start,stop,rows)",
        ),
        (
            "function begin(Link calldata link)",
            "function begin(Link calldata link,bytes calldata supplied)",
        ),
        ("_start(w,day,e);", "_start(w,day,e,supplied);"),
        (
            "_start(Work memory w,uint32 day,FinalizedState memory e)",
            "_start(Work memory w,uint32 day,FinalizedState memory e,bytes calldata supplied)",
        ),
        (
            "Window.start,(w,day,e.epoch,e.blockRoot)",
            "Window.start,(w,day,e.epoch,e.blockRoot,supplied)",
        ),
        (
            "function start(Work memory w,uint32 day,uint64 epoch, bytes32 root)",
            "function start(Work memory w,uint32 day,uint64 epoch, bytes32 root,bytes calldata supplied)",
        ),
        ("bytes memory rows=d.loadRows();", "bytes memory rows=d.loadRows(supplied);"),
        (
            "_signed(w, link.suffix[0], w.endorsedEpoch * 8, day);",
            "_signed(w, link.suffix[0], w.endorsedEpoch * 8, day,supplied);",
        ),
        (
            "function frames(Link calldata link,bytes calldata state,uint8 start,uint8 stop)",
            "function frames(Link calldata link,bytes calldata state,uint8 start,uint8 stop,bytes memory supplied)",
        ),
        (
            "uint32 day=_day(w.slot);",
            "uint32 day=_day(w.slot);\n        if(day!=_day(link.selected.state.epoch*8)) revert BadRoster();",
        ),
        (
            "        if(stop<base+link.suffix.length) return abi.encode(w);",
            """        if(stop<base+link.suffix.length) return abi.encode(w);
        return _complete(link,w,day,base,stop);
    }

    function _complete(Link calldata link,Work memory w,uint32 day,uint8 base,uint8 stop)
        private returns(bytes memory)
    {""",
        ),
        (
            "_signed(w,link.suffix[i-base],w.slot+1,day);",
            "_signed(w,link.suffix[i-base],w.slot+1,day,supplied);",
        ),
        (
            "frame, uint64 next, uint32 day)",
            "frame, uint64 next, uint32 day,bytes calldata supplied)",
        ),
        (
            "R20Roster.Day storage voters = rosters[day];",
            "if(day!=_day(next)) revert BadRoster();\n        R20Roster.Day storage voters = rosters[day];",
        ),
        (
            "s.ruleVersion,w.base.ffg.oldestEpoch)));",
            "s.ruleVersion,w.base.ffg.oldestEpoch,supplied)));",
        ),
        (
            "uint32 ruleVersion,uint64 oldestEpoch) external view onLink",
            "uint32 ruleVersion,uint64 oldestEpoch,bytes calldata supplied) external view onLink",
        ),
        (
            "            oldestEpoch\n        );",
            "            oldestEpoch,supplied\n        );",
        ),
        ("items[i], frame.votePoints[i]);", "items[i], frame.votePoints[i],supplied);"),
        (
            "d, bytes memory data, bytes calldata point)",
            "d, bytes memory data, bytes calldata point,bytes calldata supplied)",
        ),
        ("d.loadRows(),included", "d.loadRows(supplied),included"),
    )
    for old, new in changes:
        text = replace(text, old, new)
    for old, new in (
        (
            "_signed(Work memory w,R20Evidence.Frame calldata frame,uint64 next,uint32 day)",
            "_signed(Work memory w,R20Evidence.Frame calldata frame,uint64 next,uint32 day,bytes memory supplied)",
        ),
        (
            "Sign.frameStep,(w,frame,next,day)",
            "Sign.frameStep,(w,frame,next,day,supplied)",
        ),
    ):
        check(text.count(old) == 2, "expected two signed-frame paths")
        text = text.replace(old, new)
    return text
