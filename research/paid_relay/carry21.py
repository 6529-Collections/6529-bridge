"""Continue a verified 296 window from its executed final frame, height 320."""
from eth_hash.auto import keccak

from research.indexed.compile_lab import check, compile_units
from .combined import gate_sources
from .module_build import optimize

BURST = "research/indexed/Burst.sol"
NATIVE = "research/indexed/Trial.sol"
GATE = "research/paid_relay/NativeGate.sol"

CARRY = """
    struct Carry {
        Ffg.State finality;
        bytes32 peak6;
        bytes32 peak8;
        bytes32 mix;
        bytes32 seed;
        bytes32 nextSeed;
        bytes32 lastBatch;
        bytes32 permutation;
        bytes32 omission;
        uint80 interval;
        uint80 absent;
        StateFields base;
    }
"""


def splice(src, start, stop, text):
    left = src.index(start)
    right = src.index(stop, left)
    return src[:left] + text + src[right:]


def first_reader(src):
    src = src.replace("contract Trial {", "contract Trial {" + CARRY)
    src = src.replace("external view returns(Track memory track)", "external view returns(Track memory track, Carry memory c)")
    src = src.replace("if(e!=288 && e!=296 && e!=304)", "if(e!=296)")
    src = splice(src, "        if(e<304) {", "        if(w.resolved==0)", """
        w.resolved=_resolve(w.selected,link.selected.state,link.paths[0],link.paths[1]);
""")
    src = splice(src, "        if(w.selected.height==304 && link.paths", "        for(uint i;i<frames.length;", "")
    src = src.replace("            _frame(w,a,frames[i],track);", """
            if(i==8) c.nextSeed=w.mix;
            _frame(w,a,frames[i],track);""")
    src = src.replace("        track.states[0].verifierVersion=", """
        if(w.ffg.finalized.epoch!=38 || w.ffg.finalized.root!=track.states[1].blockRoot) revert BadFinality();
        c.finality=w.ffg;
        c.peak6=w.history.peaks[6];
        c.peak8=w.history.peaks[8];
        c.mix=w.mix;
        c.seed=w.nextSeed;
        c.lastBatch=a.batches[8];
        c.permutation=a.permutation;
        c.omission=a.omissionEpoch;
        c.interval=_row(a.active,8);
        c.absent=_row(a.active,9);
        c.base=frames[8].state;
        track.states[0].verifierVersion=""")
    return src


def next_reader(src):
    # The history accumulator is a deterministic function of the authenticated
    # frontier and this frame's context. Compute it before hashing the header.
    src = splice(src, "        bytes32 head=Body.root(f,c);", "        // The old seen", """
        bytes32 history=TrialHistory.append(w.history,w.head,Wire.context(f.state,c));
        bytes32 head=Body.fromHistory(f,c,history);
        if(head==0) revert BadProof();
""")
    return src[:src.index("    function preview(")].replace("contract Trial {", "contract Resume {" + CARRY) + """
    // Only the pinned gate supplies this call. No standalone return grants authority.
    function resume(Body.Frame[] calldata frames) external view returns(Track memory t) {
        if(frames.length!=8 || msg.data.length!=12424) revert BadSequence();
        _profile();
        uint p=msg.data.length-3200;
        (Track memory old,Carry memory c)=abi.decode(msg.data[p+128:p+2976],(Track,Carry));
        Work memory w;
        w.resolved=t.manifest=old.manifest;
        w.selected=t.states[0]=old.states[1];
        t.states[0].verifierVersion=uint32(bytes4(keccak256("6529.Pilot.KeccakSparseGap.v1")));
        t.states[1]=old.states[0];
        t.states[1].verifierVersion=0;
        w.head=w.target=t.boundaries[0]=old.boundaries[1];
        t.early[0]=old.early[1];
        t.late[0]=old.late[1];
        w.ffg=c.finality;
        w.totals=Ffg.Weights(_end(),_end(),0,true);
        w.history.height=320;
        w.history.peaks[6]=c.peak6;
        w.history.peaks[8]=c.peak8;
        w.mix=c.mix;
        w.seed=c.seed;
        w.nextSeed=c.nextSeed;
        Acc memory a;
        a.n=514;
        a.cursor=1;
        a.batches[0]=c.lastBatch;
        a.permutation=c.permutation;
        a.omissionEpoch=c.omission;
        a.firstSlot=320;
        a.packets=new bytes[](1);
        a.packets[0]=msg.data[p-452:p];
        if(_row(a.packets[0],0)!=c.interval || _row(a.packets[0],9)!=c.absent) revert BadSeat();
        _ordered(a,320,c.seed,0);
        for(uint i;i<8;++i) {
            uint scratch;
            assembly ("memory-safe") {scratch:=mload(0x40)}
            _frame(w,a,frames[i],t);
            if(i!=7) {
                assembly ("memory-safe") {mstore(0x40,scratch)}
            }
        }
        if(w.history.height!=328 || w.head==0 || t.statements[0]==0) revert BadSequence();
    }
}
"""

NEXT = """
    mapping(bytes32 => address) private saved;
    function _save(bytes32 id,bytes memory page) private {
        if(page.length!=3200) revert Mismatch();
        address store;
        assembly ("memory-safe") {
            // Copy a STOP byte followed by exactly 3,200 bytes to deployed code.
            let p:=add(page,21)
            mstore(page,0x610c8180600a5f395ff300)
            store:=create(0,p,3211)
            mstore(page,3200)
        }
        if(store.code.length!=3201) revert Mismatch();
        saved[id]=store;
    }

    function _resume(bytes calldata wire) internal view returns(Claim memory x) {
        address page=saved[accepted];
        if(depth!=1 || atSlot!=296 || page.code.length!=3201 || wire.length!=3316) revert Mismatch();
        // Eight canonical Frame objects, one assignment sheet and the saved trailer.
        address reader=resumeReader;
        uint sig=uint32(Resume.resume.selector);
        bytes memory result=new bytes(1664);
        bytes memory old=new bytes(1792);
        assembly ("memory-safe") {
            let q:=mload(0x40)
            calldatacopy(q,calldatasize(),12448)
            mstore(q,shl(224,sig))
            mstore(add(q,4),32)
            mstore(add(q,36),8)
            let ext:=add(q,9224)
            extcodecopy(page,ext,1,3200)
            mcopy(add(old,32),ext,1792)
            calldatacopy(add(q,8772),wire.offset,452)
            let a:=add(wire.offset,484)
            let t:=add(q,324)
            for {let i:=0} lt(i,8) {i:=add(i,1)} {
                let slot:=add(321,i)
                mstore(add(add(q,68),shl(5,i)),add(256,mul(i,1056)))
                mcopy(t,add(ext,2432),544)
                mstore(add(t,64),slot)
                mstore(add(t,96),add(1792454400000,mul(slot,300000)))
                mstore(add(t,128),shr(3,slot))
                calldatacopy(add(t,160),a,64)
                mstore(add(t,480),0)
                calldatacopy(add(t,574),add(a,64),98)
                mstore(add(t,672),736)
                mstore(add(t,704),864)
                mstore(add(t,736),3)
                calldatacopy(add(t,768),add(a,162),96)
                mstore(add(t,864),139)
                mstore(add(t,896),shl(168,0x0e0006e4))
                calldatacopy(add(t,907),add(a,258),32)
                mstore(add(t,939),calldataload(add(wire.offset,452)))
                calldatacopy(add(t,971),add(a,290),64)
                t:=add(t,1056)
                a:=add(a,354)
            }
            if iszero(staticcall(gas(),reader,q,12424,add(result,32),1664)) {revert(0,0)}
            if iszero(eq(returndatasize(),1664)) {revert(0,0)}
        }
        if(keccak256(abi.encodePacked(domain,bytes32(0),old))!=accepted) revert Mismatch();
        x=abi.decode(old,(Claim));
        x.track=abi.decode(result,(Trial.Track));
        if(x.track.states[0].height!=304 || x.track.states[1].blockRoot!=current.blockRoot ||
            x.track.boundaries[1]==0 || x.track.early[1]==0) revert Mismatch();
        x.joint=_unary(_unary(x.track.statements[0]));
    }
"""

PAID = """
    fallback(bytes calldata data) external fresh returns(bytes memory) {
        if(msg.sig!=0x52940521 || data.length<=3320) revert Mismatch();
        Claim memory x=_resume(data[4:3320]);
        bytes32 id=keccak256(abi.encode(domain,accepted,x));
        _finish(x,id,data[3320:]);
        if (id==0 || delivered[id]!=0) revert Mismatch();
        bytes32 output=keccak256(data);
        uint64 stamp=uint64(block.timestamp);
        delivered[id]=keccak256(abi.encode(output,msg.sender,stamp));
        emit Delivered(id,output,msg.sender,stamp);
        return "";
    }
}
"""


def adapt(sources, code):
    src = sources[BURST].decode()
    programs = {k:v for k,v in sources.items() if k not in (BURST,GATE) and "/P128" not in k}
    original = programs[NATIVE].decode()
    for name, body, before in (
        ("Trial", first_reader(original), "56c4004da8caa01e3e207ea379f8586ab7a7895bd60ba1d41cd8e09da9449d16"),
        ("Resume", next_reader(original), "RESUME_CODE_PIN"),
    ):
        meta = {}
        path = "research/indexed/" + name + ".sol"
        programs[path] = body.encode()
        if name == "Resume":
            key = "research/indexed/Body.sol"
            body_src = programs[key].decode().replace("        bytes32 bodyRoot = body(f, c);", """
        return fromHistory(f,c,f.state.txHistoryAcc);
    }

    function fromHistory(Frame calldata f,Wire.Context memory c,bytes32 acc) internal pure returns(bytes32) {
        bytes32 bodyRoot = body(f, c);""")
            programs[key] = body_src.replace("return Wire.blockRoot(f.state, fields);", """
        StateFields memory calculated=f.state;
        calculated.txHistoryAcc=acc;
        return Wire.blockRoot(calculated,fields);""").encode()
            src = """import {Resume} from "./Resume.sol";\n""" + src
            src = src.replace("constructor(RosterLite s,Trial n,IPaths p) {", """
    address private immutable resumeReader;
    bytes32 private constant RESUME_CODE=0xRESUME_CODE_PIN;
    constructor(RosterLite s,Trial n,IPaths p,address r) {
        if(r.codehash!=RESUME_CODE) revert InvalidBinding();
        resumeReader=r;""")
            src = src.replace("if(block.chainid!=31337", "if(resumeReader.codehash!=RESUME_CODE || block.chainid!=31337")
            src = src.replace("address(this),s,n,p,", "address(this),s,n,p,r,RESUME_CODE,")
        code.update(compile_units("0.8.37", programs, {name:path}, metadata=meta))
        obj=meta[name][0]
        runtime=bytes.fromhex(obj["object"])
        check(not obj["immutableReferences"] and 0<len(runtime)<=24576,(name,len(runtime)))
        check(src.count(before)==1,"pin")
        src=src.replace(before,keccak(runtime).hex())
    src = splice(src,"    function follow(","    function _prepare(",NEXT)
    src = splice(src,"    function advanceOnce(","    function confirm(","")
    src = src.replace("msg.sig==this.advanceOnce.selector ?", "msg.sig==0x52940521 ?")
    src = src.replace("function _finish(Claim memory x,bytes32 id,bytes calldata proof) private",
                      "function _finish(Claim memory x,bytes32 id,bytes calldata proof) internal")
    src = src.replace("returns(Trial.Track memory out)", "returns(Trial.Track memory out,Trial.Carry memory carry)")
    src = src.replace("new bytes(1664);\n        address reader=address(nativeReader)", "new bytes(2848);\n        address reader=address(nativeReader)")
    src = src.replace("add(result,32),1664)\n            ok", "add(result,32),2848)\n            ok")
    src = src.replace("ok:=and(ok,eq(returndatasize(),1664))", "ok:=and(ok,eq(returndatasize(),2848))")
    src = src.replace("return abi.decode(result,(Trial.Track));", "return abi.decode(result,(Trial.Track,Trial.Carry));")
    src = src.replace("public view returns(Claim memory x)", "private view returns(Claim memory x,bytes memory page)")
    src = src.replace("x.track=_window(packets[0],ctx,pages);", """
        Trial.Carry memory c;
        (x.track,c)=_window(packets[0],ctx,pages);""")
    src = src.replace("x.track.statements[0])));", """x.track.statements[0])));
        page=bytes.concat(abi.encode(x,c,ctx),pages);""")
    src = src.replace("_prepare(inspect(input,packets,hints),frame,evidence);", """
        (Claim memory x,bytes memory page)=inspect(input,packets,hints);
        _prepare(x,frame,evidence);
        _save(keccak256(abi.encode(domain,accepted,x)),page);""")
    return {**sources,**programs,BURST:src.encode(),GATE:sources[GATE].split(b"    function confirmPaid(")[0].replace(b"IPaths p) Burst(s, n, p)",b"IPaths p, address r) Burst(s, n, p, r)")+PAID.encode()}
