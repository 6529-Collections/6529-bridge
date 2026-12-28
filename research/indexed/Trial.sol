// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;
import {StateFields,StateV2} from "../../src/StateV2.sol";
import {StateProof} from "../../src/r19/StateProof.sol";
import {NativeFfg as Ffg} from "../../test/r19/native/NativeFfg.sol";
import {NativeHistory} from "../../test/r19/state/NativeHistory.sol";
import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";
import {TrialHistory} from "../../test/r19/shs/TrialHistory.sol";
import {Body} from "./Body.sol";

// The gate authenticates the roster inputs. A preview gives no authority.
contract Trial {
    error BadProof();
    error BadSequence();
    error BadFinality();
    error BadOpening();
    error BadSeat();
    error BadReveal();
    bytes32 constant network=0x3cb8c951f075c50f0255f3eeb3d802fb653291bc6cb77893ead8b11ec6bc6956;
    bytes32 constant config=0x3f16cd7c348358a6e0e2bcb2ae83497787d039a44334a1aa19ff0e12098ac36b;
    bytes32 constant schedule=0x516b69653c8e92b4b22bb072e6d74b7c8a1df914fc6c83f0547a9a5e4d8c8c00;
    bytes32 constant anchor=0xb6a8deac2bf365d224ead5bf2d9ff321409365808b855aa9b34ec9e059769769;
    bytes32 constant VOTE = keccak256("6529.AzDutyVotes.v1");
    bytes32 constant PROPOSER = keccak256("6529.AzDutyProposer.v1");
    bytes32 constant CHUNK = keccak256("6529.AzDutyIndexed.v1");
    bytes32 constant LEAF=keccak256("6529.AzDutyLeaf.v1");
    bytes32 constant NODE=keccak256("6529.AzDutyNode.v1");
    uint256 constant N=4096;

    bytes32 private constant IV=0x063a7a6d171bcbaef6cac2e9f5bbc2f5b04704e2db51089c3012973bbb0f989c;
    // Distinct deployment domain. The roster fix is the only external chain root.
    bytes32 public constant profile=0x361c0fc939554bb4de9b67932575eed0e8e1b52d55e5b331f8b5a6cd86e61a6d;

    // The preview has no authority of its own. Once always supplies the
    // effective roster, grant, manifest, seat root and prefix commitments.
    uint256 constant TAIL=32*8;
    // preview has already checked the canonical core and the entire trailer length.
    function _end() private pure returns(uint64 v) {
        assembly ("memory-safe") {v:=shr(224,calldataload(sub(calldatasize(),4)))}
    }
    function _top() private pure returns(bytes32 v) {
        assembly ("memory-safe") {v:=calldataload(sub(calldatasize(),128))}
    }
    function _binding() private pure returns(bytes32 v) {
        assembly ("memory-safe") {v:=calldataload(sub(calldatasize(),160))}
    }
    function _grant() private pure returns(bytes32 v) {
        assembly ("memory-safe") {v:=calldataload(sub(calldatasize(),192))}
    }
    function _roster() private pure returns(bytes32 v) {
        assembly ("memory-safe") {v:=calldataload(sub(calldatasize(),224))}
    }
    function _cumulative() private pure returns(bytes32 v) {
        assembly ("memory-safe") {v:=calldataload(sub(calldatasize(),96))}
    }
    function _pages() private pure returns(bytes32 v) {
        assembly ("memory-safe") {v:=calldataload(sub(calldatasize(),64))}
    }
    function _profile() private pure {
        if(_roster()==0 || _grant()==0 || _binding()==0 || _top()==0 || _end()==0 ||
           _cumulative()==0 || _pages()==0) revert BadSeat();
    }

    struct Seats {
        bytes32 mask;
        uint count;
        uint64 weight;
    }

    struct Acc {
        bytes32[9] batches;
        uint n;
        uint cursor;
        Seats first;
        uint64 firstSlot;
        uint64 omittedWeight;
        bytes absent;
        bytes[] packets;
        bytes active;
        bytes32 previous;
        bytes32 permutation;
        bytes32 interval;
        bytes32 omissionEpoch;
    }

    struct Track {
        bytes32[3] statements;
        bytes32[4] boundaries;
        uint64[4] early;
        uint64[4] late;
        FinalizedState[3] states;
        bytes32 manifest;
    }
    struct Meta {
        Wire.Prior selected;
        Wire.Prior parent;
        bytes32 middle;
        // A direct request proves both pins through 296. A continuation binds the previous publication.
        bytes[4] paths;
        bytes[] proofs;
        bytes32[] peaks;
    }

    struct Work {
        bytes32 resolved;
        FinalizedState selected;
        Ffg.State ffg;
        Ffg.Weights totals;
        TrialHistory.Frontier history;
        bytes32 head;
        bytes32 target;
        bytes32 mix;
        bytes32 seed;
        bytes32 nextSeed;
        bytes seen;
        uint64 support;
        uint64 endorsing;

    }

    function _record(StateFields memory f, bytes32 root) private pure returns (FinalizedState memory) {
        return FinalizedState(
            f.networkId,
            root,
            StateV2.hash(f),
            f.epoch,
            f.height,
            f.height,
            f.nativeTime,
            f.ruleVersion,
            f.ruleScheduleRoot,
            f.rosterRoot,
            f.txHistoryAcc,
            0
        );
    }

    function _fields(StateFields calldata f, uint64 slot) private view {
        if (
            f.height != slot || f.epoch != slot / 8 || f.networkId != network
                || f.nativeTime != 20746 * 86400000 + slot * 300000 || f.ruleVersion != 2
                || f.ruleScheduleRoot != schedule || f.rosterRoot != _roster() || f.nextRosterHeight != 0
                || f.nextRosterRoot != 0
        ) revert BadSequence();
    }

    function _point(Wire.Prior calldata row, uint64 slot) private view returns (FinalizedState memory) {
        _fields(row.state, slot);
        if (row.fieldsHash == 0) revert BadProof();
        return _record(row.state, Wire.blockRoot(row.state, row.fieldsHash));
    }

    function _ancestor(
        bytes32 root,
        uint64 height,
        FinalizedState memory end,
        StateFields calldata fields,
        bytes calldata path
    ) private view {
        FinalizedState memory ancestor;
        ancestor.network = network;
        ancestor.blockRoot = root;
        ancestor.height = height;
        if (root == 0 || !NativeHistory.verify(ancestor, end, fields, path)) revert BadProof();
    }

    // Native history v1. A record at height A+1 commits the root of A.
    // This synthetic profile uses occupied slots and no transactions at 265 or 288.
    function _pin(bytes calldata path,uint64 slot,uint8 siblings) private pure returns (bytes32 parent) {
        // Pack (slot, timeMs, epoch, day, rule) into one canonical context word.
        bytes32 want=slot==265?
            bytes32(0x0000000000000109000001a15b58aae000000000000000210000510a00000001):
            bytes32(0x0000000000000120000001a15bc1f40000000000000000240000510b00000002);
        if(path.length!=167+32*uint256(siblings) || bytes2(path[:2])!=0x0101 || bytes32(path[2:34])!=want ||
           bytes32(path[130:162])!=0xf9640d938c6d1e7bee9c37d2fb54d16c908d1831d606e12c18253d83726a257f ||
           uint40(bytes5(path[162:167]))!=siblings) revert BadOpening();
        parent=bytes32(path[34:66]);
        if(parent==0) revert BadOpening();
    }

    // Before the initial checkpoint the third context word is the opening head digest
    // from the old grant. Both paths must open under the very same initial checkpoint commitment.
    function _resolve(FinalizedState memory old,StateFields calldata fields,
                      bytes calldata fixPath,bytes calldata firstPath) private view returns(bytes32) {
        uint8 siblings=old.height==288?6:7;
        if(_pin(fixPath,265,siblings)!=anchor) revert BadOpening();
        bytes32 predecessor=_pin(firstPath,288,siblings);
        _ancestor(anchor,264,old,fields,fixPath);
        _ancestor(predecessor,287,old,fields,firstPath);
        return keccak256(abi.encode(keccak256("6529.TrialManifest.v1"),config,
                                    _grant(),_binding(),predecessor,uint16(1)));
    }

    function _open(Meta calldata link,Wire.Prior calldata second,Acc memory a) private view returns (Work memory w) {
        uint64 e=link.selected.state.height;
        if(e!=288 && e!=296 && e!=304) revert BadSequence();
        w.selected=_point(link.selected,e);
        FinalizedState memory p=_point(link.parent,e+15);
        bytes32 previous;
        if(e<304) {
            w.resolved=_resolve(w.selected,link.selected.state,link.paths[0],link.paths[1]);
        } else {
            // The two old records open under the same ancestor at 296.
            FinalizedState memory old=_point(second,296);
            previous=old.blockRoot;
            bytes calldata pins=link.paths[1];
            if(pins.length!=782 && pins.length!=1141) revert BadOpening();
            w.resolved=_resolve(old,second.state,pins[:391],pins[391:782]);
            _ancestor(previous,296,w.selected,link.selected.state,link.paths[0]);
        }
        if(w.resolved==0) revert BadOpening();
        _ancestor(w.selected.blockRoot,e,p,link.parent.state,link.paths[2]);
        _ancestor(link.middle,e+8,p,link.parent.state,link.paths[3]);
        uint count=w.selected.height==304?7:6;
        uint n=1;
        uint offset=count+2+(e==304?1:0);
        if(link.proofs.length!=offset+n) revert BadOpening();
        a.packets=new bytes[](n);
        for(uint i;i<n;++i) a.packets[i]=link.proofs[offset+i];
        _parent(w,link.parent.state.registrationRoot,link.proofs,a);
        w.totals=Ffg.Weights(_end(),_end(),0,true);
        Ffg.State memory s=w.ffg;
        uint64 epoch=e/8;
        if(s.current.epoch!=epoch || s.current.root!=w.selected.blockRoot ||
           s.finalized.epoch>=epoch || s.oldestEpoch!=epoch || (s.bits & 1)==0 ||
           !Ffg.justified(s.previousWeight,w.totals)) revert BadFinality();
        if(s.finalized.epoch+1!=epoch || s.finalized.root==0 || (e==304 && s.finalized.root!=previous)) revert BadFinality();
        w.history=TrialHistory.open(e+15,link.parent.state.txHistoryAcc,link.peaks);
        w.head=p.blockRoot;
        w.target=link.middle;
    }

    function _boundary(Work memory w, uint64 slot) private pure returns (uint64 weight) {
        uint64 epoch = slot / 8 - 1;
        bytes32 earlier = slot == w.selected.height+16 ? w.selected.blockRoot : w.ffg.current.root;
        weight = w.ffg.currentWeight;
        if (!Ffg.justified(weight, w.totals)) revert BadFinality();
        w.ffg = Ffg.step(w.ffg, epoch, earlier, w.target, w.totals, w.totals);
        Ffg.retain(w.ffg, Ffg.retentionFloor(epoch + 1, 2, 0));
        if (
            w.ffg.finalized.epoch != epoch - 1 || w.ffg.finalized.root != earlier || w.ffg.current.epoch != epoch
                || w.ffg.current.root != w.target
        ) revert BadFinality();
    }

    function _ffg(bytes32 root, bytes calldata proof) internal pure returns (Ffg.State memory s) {
        bytes calldata v = proof[:149];
        _proveFfg(root,keccak256(v),proof[149:]);
        if (v.length != 149 || bytes4(v[:4]) != 0x0c1a0001 || uint8(v[4]) >= 16) revert BadOpening();
        s.bits = uint8(v[4]);
        s.previous = Ffg.Point(uint64(bytes8(v[5:13])), bytes32(v[13:45]));
        s.current = Ffg.Point(uint64(bytes8(v[45:53])), bytes32(v[53:85]));
        s.finalized = Ffg.Point(uint64(bytes8(v[85:93])), bytes32(v[93:125]));
        s.previousWeight = uint64(bytes8(v[125:133]));
        s.currentWeight = uint64(bytes8(v[133:141]));
        s.oldestEpoch = uint64(bytes8(v[141:149]));
    }

    function _mix(bytes32 root, uint64 epoch, bytes calldata proof) internal pure returns (bytes32 result) {
        bytes calldata v = proof[:36];
        _proveEntry(root,keccak256(abi.encodePacked(REG_PATH,uint16(0x0c11),epoch)),keccak256(v),proof[36:]);
        if (v.length != 36 || bytes4(v[:4]) != 0x0c110001) revert BadOpening();
        result = bytes32(v[4:36]);
        if (result == 0) revert BadOpening();
    }

    function _mask(bytes32 root, uint64 epoch, bytes calldata proof) private pure returns (bytes memory) {
        bytes calldata v = proof[:520];
        _proveEntry(root,keccak256(abi.encodePacked(REG_PATH,uint16(0x0c19),epoch)),keccak256(v),proof[520:]);
        if (v.length != 520 || bytes8(v[:8]) != 0x0c19000100000200) revert BadOpening();
        return v[8:];
    }



    // This registration root is bound to the same native header as the other fields.
    // Only an exact present value can be represented. No proof of absence.
    // BE64 list length || BE16 depth || MSB-first bitmap over depth bits || siblings.
    function _proveEntry(bytes32 expected,bytes32 path,bytes32 digest,bytes calldata route) private pure {
        if(route.length<10 || expected==0) revert BadOpening();
        uint64 total=uint64(bytes8(route[:8]));
        uint depth=uint16(bytes2(route[8:10]));
        if(total==0 || depth>256) revert BadOpening();
        bytes32 value=keccak256(abi.encode(keccak256("6529.StateLeaf.v1"),path,digest));
        bytes32 nodeTag=keccak256("6529.StateNode.v1");
        assembly ("memory-safe") {
            let bytesUsed:=shr(3,add(depth,7))
            let pos:=add(route.offset,10)
            let end:=add(route.offset,route.length)
            let padding:=sub(256,shl(3,bytesUsed))
            let bitmap:=shl(padding,shr(padding,calldataload(pos)))
            pos:=add(pos,bytesUsed)
            if or(or(gt(pos,end),and(sub(end,pos),31)),shl(depth,bitmap)) {revert(0,0)}
            let s:=mload(0x40)
            mstore(s,nodeTag)
            for {let mask:=shl(sub(256,depth),1)} mask {} {
                let sibling:=0
                if and(bitmap,mask) {
                    if eq(pos,end) {revert(0,0)}
                    sibling:=calldataload(pos)
                    if iszero(sibling) {revert(0,0)}
                    pos:=add(pos,32)
                }
                let swap:=shl(5,iszero(and(path,mask)))
                mstore(sub(add(s,64),swap),value)
                mstore(add(add(s,32),swap),sibling)
                value:=keccak256(s,96)
                mask:=shl(1,mask)
            }
            if iszero(eq(pos,end)) {revert(0,0)}
        }
        if(keccak256(abi.encode(keccak256("6529.RegistrationRoot.v1"),total,value))!=expected) revert BadOpening();
    }
    bytes32 private constant REG_PATH=keccak256("6529.StatePath.v1");
    function _proveFfg(bytes32 root,bytes32 digest,bytes calldata proof) private pure {
        _proveEntry(root,keccak256(abi.encodePacked(REG_PATH,uint16(0x0c1a))),digest,proof);
    }

    // Each packet carries 352 bytes for the full native permutation, followed
    // by ten 80-bit intervals for the nine proposers and the omitted member.
    function _row(bytes memory sheet,uint256 i) private pure returns(uint80 v) {
        if(sheet.length!=452 || i>=10) revert BadSeat();
        assembly ("memory-safe") {v:=shr(176,mload(add(add(sheet,384),mul(i,10))))}
        if(v>>64>=N || uint32(v>>32)>=uint32(v) || uint32(v)>_end()) revert BadSeat();
    }

    function _primary(uint64 slot,bytes32 seed,uint32 pos,Acc memory a) private pure {
        if(pos>=N || seed==0) revert BadSeat();
        uint delta=slot-a.firstSlot;
        uint i=delta==0?0:(delta-1)/8;
        uint80 v=_row(a.packets[i],delta-i*8);
        if(v>>64!=pos) revert BadSeat();
        uint choice=uint(keccak256(abi.encode(keccak256("6529.ChainProposer.v1"),network,slot,seed)))%_end();
        if(choice<uint32(v>>32) || choice>=uint32(v)) revert BadSeat();
    }

    function _leaf(bytes32 v) private pure returns(bytes32) {return keccak256(abi.encode(LEAF,v));}

    function _range(bytes memory sheet) private pure returns(bytes32) {
        uint80[10] memory words;
        for(uint i;i<10;++i) words[i]=_row(sheet,i);
        return _leaf(keccak256(abi.encode(keccak256("6529.AzIntervals.v1"),
                        _cumulative(),_pages(),keccak256(abi.encode(words)))));
    }

    function _committee(bytes memory sheet,uint slot) private pure returns(Seats memory v){
        uint i=slot&7;
        bytes32 c;
        uint32 weight;
        assembly ("memory-safe"){
            c:=mload(add(add(sheet,96),shl(5,i)))
            weight:=and(shr(shl(5,sub(7,i)),mload(add(sheet,352))),0xffffffff)
        }
        if(c==0 || weight==0) revert BadSeat();
        return Seats(c,512,uint64(weight));
    }

    function _assignment(Acc memory a,uint64 slot,bytes32 seed,bytes memory sheet) private pure returns(bytes32 current){
        if((sheet.length!=352 && sheet.length!=452)||slot%8!=0||seed==0) revert BadOpening();
        bytes32 draws;
        bytes32 order;
        bytes32 masks;
        bytes32 totals;
        assembly ("memory-safe") {
            draws:=mload(add(sheet,32))
            order:=mload(add(sheet,64))
            masks:=keccak256(add(sheet,96),256)
            totals:=keccak256(add(sheet,352),32)
        }
        uint sum;
        for(uint i;i<8;++i) sum+=_committee(sheet,i).weight;
        if(sum!=_end()) revert BadSeat();
        if(slot==304 && _committee(sheet,7).mask!=keccak256(a.absent)) revert BadSeat();
        bytes32 command=keccak256(abi.encode(keccak256("6529.ChainCommittees.v1"), network, slot / 8, seed));
        bytes32 pi=keccak256(abi.encode(keccak256("6529.AzShufflePerm.v1"),command,draws,order));
        current=keccak256(abi.encode(draws,_leaf(pi)));
        pi=keccak256(abi.encode(keccak256("6529.AzMaskIndex.v1"),order,masks));
        current=keccak256(abi.encode(current,_leaf(pi)));
        pi=keccak256(abi.encode(keccak256("6529.AzShuffleWeights.v1"),order,_cumulative(),totals));
        current=keccak256(abi.encode(current,_leaf(pi)));
    }

    function _ordered(Acc memory a,uint64 slot,bytes32 seed,uint j) private pure {
        bytes memory sheet=a.packets[j];
        a.previous=a.permutation;
        a.permutation=_assignment(a,slot,seed,sheet);
        a.interval=_range(sheet);
        a.active=sheet;
        if(slot==304) a.omissionEpoch=a.permutation;
        if(slot==312) a.omissionEpoch=a.previous;
    }

    function _parent(Work memory w,bytes32 root,bytes[] calldata p,Acc memory a) private view {
        w.ffg=_ffg(root,p[0]);
        uint64 e=w.selected.epoch;
        bytes memory prior=_mask(root,e,p[1]);
        w.seen=_mask(root,e+1,p[2]);
        w.seed=_mix(root,e-1,p[3]);
        w.nextSeed=_mix(root,e,p[4]);
        w.mix=_mix(root,e+1,p[5]);
        uint count=e==38?7:6;
        a.firstSlot=w.selected.height+16;
        // All masks use the native byte order. Exactly one original duty is
        // absent on this profile, index 7, the first positive position at 311.
        a.absent=p[count];
        if(a.absent.length!=512 || a.absent[0]!=0x80) revert BadOpening();
        bytes memory prevSheet=p[count+1];
        if(prevSheet.length!=352) revert BadOpening();
        a.permutation=_assignment(a,a.firstSlot-8,w.seed,prevSheet);
        a.first=_committee(prevSheet,7);
        uint80 row=_row(a.packets[0],9);
        if(row>>64!=7) revert BadSeat();
        a.omittedWeight=uint32(row)-uint32(row>>32);
        for(uint j=1;j<a.packets.length;++j) {
            if(row!=_row(a.packets[j],9)||_row(a.packets[j-1],8)!=_row(a.packets[j],0)) revert BadSeat();
        }
        uint expected=_end();
        if(e==38) {
            if(p[count+2].length!=352) revert BadOpening();
            a.omissionEpoch=_assignment(a,304,_mix(root,36,p[6]),p[count+2]);
            expected-=a.omittedWeight;
            prior[0]^=0x80;
        }
        if(w.ffg.previousWeight!=expected || _end()-a.first.weight!=w.ffg.currentWeight) revert BadFinality();
        bytes memory seen=w.seen;
        assembly ("memory-safe") {
            for {let i:=32} lt(i,544) {i:=add(i,32)} {
                if not(mload(add(prior,i))) {revert(0,0)}
                mstore(add(seen,i),not(mload(add(seen,i))))
            }
        }
        if(keccak256(seen)!=a.first.mask) revert BadOpening();
    }

    function _withoutFirst(Seats memory s,Acc memory a) private pure {
        bytes memory bits=a.absent;
        if(s.mask!=keccak256(bits) || bits[0]!=0x80) revert BadSeat();
        bits[0]=0;
        s.mask=keccak256(bits);
        s.weight-=a.omittedWeight;
        --s.count;
        bits[0]=0x80;
    }

    function _duties(Acc memory a,Body.Frame calldata f,Wire.Context memory c,
                     bytes32 head,Seats memory selected,bytes32 openingHead)
        private view returns(uint64 weight)
    {
        uint64 slot=f.state.height;
        if (f.proposal==0) revert BadProof();
        bytes32 proposal=keccak256(abi.encode(keccak256("6529.ChainProposal.v1"),network,slot,head));
        bytes32 randao=keccak256(abi.encode(keccak256("6529.ChainRandao.v1"),network,slot/8));
        bytes32 p=keccak256(abi.encode(PROPOSER,_top(),config,_grant(),slot,uint32(slot-288),proposal,randao,
                                      f.proposer,c.proposerId,openingHead));
        uint64 duty=slot-1;
        bytes32 vote=keccak256(abi.encode(keccak256("6529.ChainVote.v1"),network,duty,c.parent,
                                         c.source.epoch,c.source.root,duty/8,c.target,_roster()));
        bytes32 v=keccak256(abi.encode(VOTE,_top(),config,_grant(),duty,uint32(duty-288),vote));
        if(f.nodes.length!=3 || f.nodes[0]==0 || f.nodes[1]==0 || f.nodes[2]==0 || a.cursor>=9) revert BadSequence();
        uint side=selected.count+1;
        if(side!=(slot==312?512:513)) revert BadSequence();
        // The new program simultaneously verifies the chunk statements and
        // a selector opening the same ordered group roots. It derives each
        // exact positive roster index from this mask and the native sidecar
        // hash from the same 32 or 33 signature subtree digests.
        bytes32 selector=keccak256(abi.encode(keccak256("6529.AzItem.v1"),
            v,p,f.proposal,f.proposer,selected.mask,f.nodes[0],uint32(side),f.nodes[1],Body.header(f,c,selected.count),f.nodes[2]));
        a.batches[a.cursor++]=keccak256(abi.encode(f.nodes[1],keccak256(abi.encode(LEAF,selector))));
        a.n+=side+1;
        return selected.weight;
    }

    function _fold(Acc memory a,uint64 end) private pure returns(bytes32) {
        bytes32 partialRoot=NODE;
        for(uint i;i<9;++i) partialRoot=keccak256(abi.encode(partialRoot,a.batches[i]));
        partialRoot=keccak256(abi.encode(NODE,partialRoot));
        partialRoot=keccak256(abi.encode(partialRoot,a.previous));
        partialRoot=keccak256(abi.encode(partialRoot,a.permutation));
        partialRoot=keccak256(abi.encode(partialRoot,a.interval));
        if(end==328) {
            if(a.omissionEpoch==0) revert BadSeat();
            partialRoot=keccak256(abi.encode(partialRoot,a.omissionEpoch));
        }
        return keccak256(abi.encode(NODE,partialRoot));
    }

    function _frame(Work memory w,Acc memory a,Body.Frame calldata f,Track memory track)
        private view
    {
        uint64 slot=w.history.height+1;
        _fields(f.state,slot);
        bool boundary=slot%8==0;
        bytes32 seed=boundary?w.nextSeed:w.seed;
        Wire.Context memory c;
        _primary(slot,seed,f.proposer,a);
        c.proposerId=f.proposerId;
        if(c.proposerId==0) revert BadSeat();
        bytes32 opened=f.opening;
        if(opened==0) revert BadReveal();
        assembly ("memory-safe") {
            let upper:=shr(3,and(slot,0xffffffffffffffff))
            for {let e:=36} iszero(gt(e,upper)) {e:=add(e,1)} {
                mstore(0,opened)
                opened:=keccak256(0,32)
            }
        }
        // The selector and indexed proofs bind this derived opening head and proposer ID to the seat under top.
        if(opened==0) revert BadReveal();
        c.parent=w.head;
        c.mix=keccak256(abi.encode(keccak256("6529.ChainRandaoMix.v1"),w.mix,keccak256(abi.encode(f.opening))));
        c.manifest=w.resolved;
        c.source=Ffg.copyPoint(w.ffg.current);
        c.target=w.target;
        uint64 early;
        if(boundary) early=_boundary(w,slot);
        Seats memory selected;
        if(slot==w.selected.height+16) selected=a.first;
        else selected=_committee(a.active,slot-1);
        if(slot==312) _withoutFirst(selected,a);
        bytes32 head=Body.root(f,c);
        if(head==0 || TrialHistory.append(w.history,w.head,Wire.context(f.state,c))!=f.state.txHistoryAcc) revert BadProof();
        // The old seen mask was authenticated in _parent. All later committees
        // are disjoint slices of one exact permutation, consumed in slot order.
        uint64 weight=_duties(a,f,c,head,selected,opened);
        if(!Ffg.count(w.ffg,slot/8,(slot-1)/8,c.source,weight)) revert BadFinality();
        if(w.ffg.bits>=16) revert BadOpening();
        _proveFfg(f.state.registrationRoot,keccak256(Ffg.encode(w.ffg)),f.finality);
        if(boundary) {
            uint j=(slot-w.selected.height-16)/8;
            track.boundaries[j]=head;
            track.early[j]=early;
            track.late[j]=weight;
            if(slot<=320 && track.states[j].blockRoot!=w.ffg.finalized.root) revert BadFinality();
            if(j!=0) {
                if(j!=1 || a.n!=(slot==328?4626:4625) || a.cursor!=9) revert BadSequence();
                track.statements[0]=_fold(a,slot);
            } else {
                w.seed=seed;
                w.nextSeed=w.mix;
                w.target=head;
                _ordered(a,slot,seed,j);
            }
        }
        w.head=head;
        w.mix=c.mix;
    }

    function preview(Meta calldata link,Wire.Prior calldata second,Body.Frame[] calldata frames)
        external view returns(Track memory track)
    {
        uint arena;
        assembly ("memory-safe") {arena:=mload(0x40)}
        if(block.chainid!=31337 || msg.data.length>125000 || msg.data.length<=TAIL+4) revert BadSequence();
        address helper;
        assembly ("memory-safe") {helper:=calldataload(sub(calldatasize(),256))}
        if(helper.codehash!=bytes32(0xee1a270829bc07caadf9b56559ece3023c41f61876efd0b4cd4e792a1b818ca7)) revert BadSequence();
        // Use a one-word digest and compare exactly the bytes observed at both ends.
        bytes memory copy=msg.data[:msg.data.length-TAIL];
        bytes32 digest;
        bool ok;
        assembly ("memory-safe") {
            let p:=add(copy,32)
            let size:=mload(copy)
            digest:=keccak256(add(p,4),sub(size,4))
            ok:=staticcall(gas(),helper,p,size,0,32)
            ok:=and(ok,and(eq(returndatasize(),32),eq(mload(0),digest)))
        }
        if(!ok) revert BadSequence();
        assembly ("memory-safe") {mstore(0x40,arena)}
        Acc memory a;
        _profile();
        Work memory w=_open(link,second,a);
        if(frames.length!=9) revert BadSequence();
        track.manifest=w.resolved;
        track.states[0]=w.selected;
        // For 288 or 296, the second state is its child checkpoint, committed
        // as the parent's intermediate checkpoint. For 304 it is the proven ancestor 296.
        track.states[1]=_point(second,w.selected.height==296?304:296);
        if(w.selected.height<304 && track.states[1].blockRoot!=link.middle) revert BadSequence();
        if(w.selected.height==304 && link.paths[1].length==1141) {
            // Extra history proof under finalized E304 for a stored, non-adjacent predecessor.
            bytes calldata extra=link.paths[1][782:];
            track.boundaries[2]=bytes32(extra[34:66]);
            _ancestor(track.boundaries[2],288,w.selected,link.selected.state,extra);
        }
        for(uint i;i<frames.length;++i) {
            uint scratch;
            assembly ("memory-safe") {scratch:=mload(0x40)}
            _frame(w,a,frames[i],track);
            if(i%8!=0) {
                assembly ("memory-safe") {mstore(0x40,scratch)}
            }
        }
        if(w.history.height!=w.selected.height+24 || w.head==0) revert BadSequence();
        track.states[0].verifierVersion=uint32(bytes4(keccak256("6529.Pilot.KeccakSparseGap.v1")));
    }
}
