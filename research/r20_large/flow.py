"""Split one canonical signed update into independently resumable local calls."""

from research.long_link.build import replace
from research.r20_fast64.build import portion
from research.r20_small64.build import part

RESUME = """
contract Resume is Format {
    using R20Roster for R20Roster.Day;
    constructor() {}

    function frames(Link calldata link,bytes calldata state,uint8 start,uint8 stop)
        external onLink returns (bytes memory)
    {
        Work memory w = abi.decode(state,(Work));
        uint32 day=_day(w.slot);
        if (start==0 || start>stop || stop>8 || w.slot!=w.epoch*8+start-1) revert BadSequence();
        for(uint256 i=start;i<stop;i++) w=_signed(w,link.suffix[i],w.slot+1,day);
        if(stop<8) return abi.encode(w);

        FinalizedState memory e=_point(link.selected);
        if (w.slot!=e.slot+23 || w.epoch!=e.epoch+2 || w.height!=e.height+23) revert BadSequence();
        R20Roster.Day storage d=rosters[day];
        if (d.root==0 || d.root!=authorized[day] || d.root!=e.rosterRoot) revert BadRoster();
        uint64 weight=w.base.ffg.currentWeight;
        if (!Ffg.justified(weight,Ffg.Weights(d.w,d.x,d.f,true))) revert BadLink();
        openings.realized(w.tip,link.proofs[8],w.base.ffg);

        if (_version(w.epoch*8)>=3 && w.epoch>=7 && w.epoch-7>=w.floorAtStart) {
            for(uint256 i;i<4;i++) {
                uint64 at=w.epoch-7+uint64(i);
                bytes32 tag=keccak256(abi.encode(w.base.size[i],w.base.prior[i]));
                if(observed[at]!=0 && observed[at]!=tag) revert BadRoster();
                observed[at]=tag;
            }
        }
        emit Realized(e.epoch,e.blockRoot,w.parent,w.target);
        emit Supported(w.epoch,w.target,w.tip,w.slot,weight,d.w,d.x,d.f);
        supportedSlot=w.slot;
        e.continuation=w.target;
        return abi.encode(e,link.selected.state.nextRosterRoot);
    }

"""

ROUTE = """
contract Route is Format {
    using R20Roster for R20Roster.Day;
    constructor() {}

    function process(Link[] calldata links,bytes calldata rows,bytes calldata memo,uint8 start,uint8 stop)
        external onLink returns (bytes memory)
    {
        if(block.chainid!=_destination() || links.length!=1 || start>=stop || stop>8) revert BadSequence();
        Link calldata link=links[0];
        uint32 day=_day(link.selected.state.epoch*8);
        R20Roster.Day storage d=rosters[day];
        if(d.root==0 || d.root!=authorized[day] || d.root!=link.selected.state.rosterRoot) revert BadRoster();
        if(link.selected.state.epoch<=accepted.epoch) revert BadSequence();
        bytes32 scope=keccak256(abi.encode(address(this),bootstrap,uint32(29),accepted.blockRoot,
            supportedSlot,day,authorized[day],d.rowsHash,keccak256(abi.encode(links))));
        if(start==0){
            if(memo.length!=0) revert BadSequence();
        } else if(!prepared[keccak256(abi.encode(scope,start,keccak256(memo)))]) revert BadSequence();
        d.prepare(rows);

        bytes memory state;
        if(start==0) {
            (bool ok,bytes memory output) = CHECKS.delegatecall(abi.encodeCall(Checks.begin,(link)));
            state=_result(ok,output);
            start=1;
        } else state=memo;
        if(start<stop) {
            (bool ok,bytes memory output) = RESUME.delegatecall(abi.encodeCall(Resume.frames,(link,state,start,stop)));
            state=abi.decode(_result(ok,output),(bytes));
        }
        if(stop==8) return state;

        bytes32 tag=keccak256(abi.encode(scope,stop,keccak256(state)));
        if(prepared[tag]) revert AlreadyInstalled();
        prepared[tag]=true;
        emit Prepared(scope,stop,tag,state);
        return bytes("");
    }
}
"""

HOST = """
    function prepare(bytes calldata evidence) external {
        if(this.verify(evidence).length!=0) revert BadSequence();
    }
    function advance(bytes calldata evidence) public virtual returns(FinalizedState memory e) {
        bytes memory result=this.verify(evidence);
        if(result.length==0) revert BadSequence();
        bytes32 next;
        (e,next)=abi.decode(result,(FinalizedState,bytes32));
        _remember(Observation(e,e.slot+16,supportedSlot,e.rosterRoot));
        _authorize(e,next);
        accepted=e;
        emit Advanced(e.blockRoot,e.height,e.stateRoot,e.nativeTimeMs);
    }

    function verify(bytes calldata evidence) external onLink returns (bytes memory) {
        (bool ok,bytes memory out)=ROUTE.delegatecall(bytes.concat(Route.process.selector,evidence));
        return abi.decode(_result(ok,out),(bytes));
    }

"""


def kernel(s, addresses):
    s = replace(
        s,
        "        uint64 height;\n        uint64 slot;",
        "        bytes32 parent;\n        uint64 floorAtStart;\n        uint64 height;\n        uint64 slot;",
    )
    s = replace(
        s,
        "    uint64 public supportedSlot;",
        """    uint64 public supportedSlot;
    mapping(bytes32=>bool) public prepared;
    event Prepared(bytes32 indexed scope,uint8 indexed stop,bytes32 indexed tag,bytes state);""",
    )
    signed = part(s, "    function _signed(", "    function _start(")
    s = replace(
        s,
        "    function _link(FinalizedState memory old, Link calldata link) internal returns (FinalizedState memory e) {\n        e = _point(link.selected);",
        """    function begin(Link calldata link) external onLink returns (Work memory w) {
        FinalizedState memory old=accepted;
        FinalizedState memory e = _point(link.selected);""",
    )
    s = replace(s, "Work memory w = _parent(", "w = _parent(")
    s = replace(
        s, "link.suffix.length < 2 || link.suffix.length > 8", "link.suffix.length != 8"
    )
    s = replace(
        s,
        "        w = _start(w,day,e);",
        "        w.floorAtStart=w.base.ffg.oldestEpoch;\n        w = _start(w,day,e);",
    )
    s = replace(s, "bytes32 parent = w.tip;", "w.parent = w.tip;")
    s = replace(s, "        emit Realized(e.epoch, e.blockRoot, parent, w.tip);", "")
    route = ROUTE.replace(
        "CHECKS.delegatecall", addresses["Checks"] + ".delegatecall"
    ).replace("RESUME.delegatecall", addresses["Resume"] + ".delegatecall")
    s = portion(
        s,
        "        for (uint256 i = 1; i < link.suffix.length;",
        "contract R20Medium is Format",
        "    }\n}\n" + RESUME + signed + "}\n" + route,
    )
    return portion(
        s,
        "    function advance(bytes calldata evidence)",
        "    function install(uint32 day, bytes32 pairs, bytes calldata rows) external {",
        HOST.replace("ROUTE.delegatecall", addresses["Route"] + ".delegatecall"),
    )
