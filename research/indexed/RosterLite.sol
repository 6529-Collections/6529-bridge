// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;
import {StateProof} from "../../src/r19/StateProof.sol";

/// Sealed synthetic 07 only. Native finality of h264 and the native role
/// enrollment rules remain external assumptions. The gate derives the predecessor.
/// A preview is a prospective statement only. No seats are usable until
/// the independently pinned R8 predicate validates that exact statement.
import {Trial} from "./Trial.sol";
import {Body} from "./Body.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";
contract RosterLite {
    function preview(Trial.Meta calldata link, Wire.Prior calldata second, Body.Frame[] calldata frames)
        external pure returns(bytes32)
    {
        bytes32 v=keccak256(msg.data[4:]);
        if(v!=keccak256(abi.encode(link,second,frames))) revert WrongAssignment();
        return v;
    }

    error WrongFix();
    error WrongRoster();
    error WrongAssignment();
    error WrongWeights();

    uint32 public constant count = 4096;
    uint32 private constant DAY = 20747;
    uint64 private constant FIRST = 288;
    uint64 private constant SPAN = 64;
    bytes32 public constant authority = 0xb6a8deac2bf365d224ead5bf2d9ff321409365808b855aa9b34ec9e059769769;
    bytes32 public constant network = 0x3cb8c951f075c50f0255f3eeb3d802fb653291bc6cb77893ead8b11ec6bc6956;
    bytes32 public constant previousRoster = 0x7c29a058809408dae08379da385bdb8a3a3181f39b3a145cd6ce30ab4fcf8a7b;
    bytes32 private constant ACTIVATION = 0x10fa5936756db18d5640add00092c247395431ade5615716314b0451f740c6b6;
    bytes32 private constant FULL_SCHEDULE = 0xbb620603f88caf9e45fb3d0d6afc3659e130555ee83be9db3a2052f1d1d39a30;
    bytes32 private constant FIX_SCHEDULE = 0x41e6bc46e722ffad25af19556a35515193db1d56a68b7797d64c98edb313d5a0;
    bytes32 public constant activationSchedule = 0x516b69653c8e92b4b22bb072e6d74b7c8a1df914fc6c83f0547a9a5e4d8c8c00;
    bytes32 private constant LEAF = keccak256("6529.AzDutyLeaf.v1");
    bytes32 private constant NODE = keccak256("6529.AzDutyNode.v1");
    bytes32 private constant SEATS = keccak256("6529.AzSeatPage.v1");
    bytes32 private constant VECTOR = keccak256("6529.AzRegVector.v1");

    struct Group {
        bytes32 stakeRoot;
        bytes32 seatRoot;
        bytes32 grantListHash;
        bytes32 headListHash;
    }
    struct Input {
        bytes rosterProof;
        bytes grantProof;
        bytes prefix;
        Group[32] groups;
    }
    struct Preview {
        bytes32 nodeRoot;
        bytes32 top;
        bytes32 table;
        bytes32 roster;
        bytes32 grant;
        bytes32 opening;
        uint64 total;
        bytes32[34] pis;
    }
    struct Work {
        // Internal group weights are checked in the guest.
        bytes32[32] stakes;
        uint64[32] sums;
        bytes32[32] seats;
        bytes32[32] grants;
        bytes32[32] heads;
    }

    function configPin() public pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.NativeShsConfig.v1"),network,ACTIVATION,FULL_SCHEDULE,
            FIRST,uint16(1),uint16(1)));
    }

    function _fix(bytes calldata proof) private pure returns (bytes32 incoming) {
        bytes calldata f = proof[38:458];
        incoming = bytes32(f[284:316]);
        if (bytes32(f[:32])!=network || uint32(bytes4(f[32:36]))!=1
            || uint64(bytes8(f[36:44]))!=264 || uint64(bytes8(f[44:52]))!=20746*86400000+264*300000
            || uint64(bytes8(f[52:60]))!=33 || bytes32(f[252:284])!=previousRoster || incoming==0
            || uint64(bytes8(f[316:324]))!=FIRST || bytes32(f[388:420])!=FIX_SCHEDULE) revert WrongFix();
    }

    function _anchors(Input calldata a, Preview memory out) private pure returns (bytes32 nativeTop) {
        bytes calldata record=StateProof.verify(authority,abi.encodePacked(uint16(0x0c17),DAY),a.rosterProof);
        bytes32 incoming=_fix(a.rosterProof);
        if (record.length!=101) revert WrongRoster();
        nativeTop=bytes32(record[36:68]);
        uint64 w=uint64(bytes8(record[76:84]));
        if (w==0 || w>type(uint32).max || keccak256(record)!=keccak256(abi.encodePacked(
            hex"0c170001",incoming,nativeTop,count,count,w,w,uint64(0),uint8(0)))
            || incoming!=keccak256(abi.encode(keccak256("6529.ChainRosterRoot.v1"),DAY,count,
                                             nativeTop,w,w,uint64(0)))) revert WrongRoster();
        bytes calldata grants=StateProof.verify(authority,abi.encodePacked(uint16(0x0c28),DAY),a.grantProof);
        if (_fix(a.grantProof)!=incoming || grants.length!=152) revert WrongAssignment();
        bytes32 grant=bytes32(grants[68:100]);
        bytes32 heads=bytes32(grants[100:132]);
        if (grant==0 || heads==0 || keccak256(grants)!=keccak256(abi.encodePacked(
            hex"0c280001",configPin(),incoming,grant,heads,count,FIRST,FIRST+SPAN))) revert WrongAssignment();
        out.total=w;
        out.roster=incoming;
        out.grant=grant;
        out.opening=heads;
    }

    // C || 32 page digests || 32 cumulative group ends.
    // A sealed group receipt binds every ordered positive weight, both
    // native tree commitments, all internal sums and both page endpoints.
    function _groups(Input calldata a, Work memory w, Preview memory out) private pure {
        if (a.prefix.length!=1184 || bytes32(a.prefix[:32])==0) revert WrongWeights();
        // Universal range g hashes ABI words uint256(128*g)..uint256(128*g+127).
        // These digests do not depend on a particular enrollment or its weights.
        bytes memory indices =
            hex"988a3f23b8ab277e428873640a580a5494510b2e540fe4fae89de9f57a660818"
            hex"a9199460adffa199c66ecb03151725740a6a82a825e51302e7e9e23a920ae302"
            hex"b4d504ce0f94b1423b4467892594f9f3d1608dd895ff02d7ef993b6b6123fcac"
            hex"2ea95b538bdc4b7e62a9e9a9653d69729158c953df0049f82351be8b59f4e4a4"
            hex"88b8b7a2dbaf81d33333e1795d036fb4b985d2c3ce519ddf436161fafdcb6a73"
            hex"32b451415539b397670fc32b8b38ae4ec181f385df93328675948e03cc6eb5e1"
            hex"2730d3befd415152481d7c1ed64236188c58d248df1ff2d6614c3187eea9fb1f"
            hex"4a56ec723b8feacaa36da9313fac61c237e0e193fc815d89fdf74d0dcc68c284"
            hex"ea89fe5724573df1f2f88209d41aecf511906092f54946f9a95477d2e5cf2e2c"
            hex"902ca1a33d473d5d852cf585d9cf6594a79a2e100ba3de401e34c7d60c273f87"
            hex"5accac9281faf7b71b78398eb3187a82bdfbceed2046f63d18a895a86782b017"
            hex"0500d19cde90815e6c746c1585b423305e9406093c517f599198220eb0ac3de0"
            hex"027e621fd8081fb1f9f68540ab8660ebec9387f687aab2dc0781b16f47861692"
            hex"dd46cf2df97ad600d160bb43b3fc16e9906ad30488b2979780e395b844a13bc2"
            hex"bef68bee3ae6bdc65afd363ff0e6d639a615343fe4658b938a81a41272909cc5"
            hex"78d1376bf51a350d5e501ff1dbd37b4a50f8a407db972c99f2845d16d9369e8b"
            hex"549a3e1b8e4941df4f0069d5d67f107a0d3c3a304816967e4436d45034d02183"
            hex"7aa4afad5ef05ba64699bcc113545528ede9fd2e2eb930fcb53c57502468f81f"
            hex"4c92e078cc98fbec1d7286eb82f25bb17367b9ed5e86f1245d236b4b499ffa32"
            hex"67fcf1db8b857ebe177dd99a599f7be34462fcc3aa32ff0af448c581cf223f29"
            hex"a08e34c686ba8a9b6e4aa96ece481aa549e0150c00779482494e111f2fc18dfe"
            hex"a90b8fa4b4e084b5c422f9dd8476e9c6bfb6bb2c9291ff295db2b025fabde117"
            hex"69cc56b88f1f79486fc7e781cb66168cbc3f442028eb8cb296b1b05bf38af7c3"
            hex"1a7d800d2220d10f3bc024945729ecce61d12146d93f0ddfc166a304fb895ab1"
            hex"7bd1465c8d3333d2eb756418fbcd6f822f44470ba6d43065f925ec10bd15dd63"
            hex"ede47939e85d310d73fdd8339d6ec87b31f735a1a897accc58719fa3736c36e5"
            hex"a86c93946e0298cc74e53c756563f9e889a0cdc62c74afb465a42d96dffad03d"
            hex"0bc49cbb74da29de0cb9a3ac66c961fae93c1d76e39e50ae5a105dd3db81786b"
            hex"3b2926d4459c8cd3cc8ba41eab1d86ed255c89bdb5071e2333fd771ea378079b"
            hex"dfacaaef1f81b85ecd9e9bb43a3afb808b5bf8b65557c4a570d8429f68419f15"
            hex"9750f1a0c2e141e2854bef507f55ba51ad2e354e3f21332044fa52208625da51"
            hex"feb69148b951f907b7fb7d71e0e980c67a9b38d0e2ea3ac09bf9145df2fd1748";
        uint256 previous;
        for (uint256 g;g<32;++g) {
            bytes32 ii;
            assembly ("memory-safe") { ii := mload(add(add(indices,32),shl(5,g))) }
            uint start=32+32*g;
            bytes32 ww=bytes32(a.prefix[start:start+32]);
            start=1056+4*g;
            uint end=uint32(bytes4(a.prefix[start:start+4]));
            if(ww==0 || end<=previous || end>out.total) revert WrongWeights();
            Group calldata row=a.groups[g];
            w.sums[g]=uint64(end-previous);
            w.stakes[g]=row.stakeRoot;
            w.seats[g]=row.seatRoot;
            w.grants[g]=row.grantListHash;
            w.heads[g]=row.headListHash;
            out.pis[g]=keccak256(abi.encode(SEATS,row.stakeRoot,row.seatRoot,ii,ww,
                                           row.grantListHash,row.headListHash,previous,end));
            previous=end;
        }
        if (previous!=out.total) revert WrongWeights();
        out.pis[32]=keccak256(abi.encode(VECTOR,out.grant,keccak256(abi.encode(w.grants))));
        out.pis[33]=keccak256(abi.encode(VECTOR,out.opening,keccak256(abi.encode(w.heads))));
    }

    function _fold(bytes32[34] memory pis) private pure returns (bytes32 root) {
        // Fixed-length pairs use the two Solidity scratch words.
        bytes32 node=NODE;
        bytes32 leaf=LEAF;
        assembly ("memory-safe") {
            root := node
            let limit := add(pis,1088)
            for { let p := pis } lt(p,limit) { } {
                let child := node
                let stopAt := add(p,256)
                if gt(stopAt,limit) { stopAt := limit }
                for { } lt(p,stopAt) { p := add(p,32) } {
                    mstore(0,leaf)
                    mstore(32,mload(p))
                    mstore(32,keccak256(0,64))
                    mstore(0,child)
                    child := keccak256(0,64)
                }
                mstore(0,root)
                mstore(32,child)
                root := keccak256(0,64)
            }
            mstore(0,node)
            mstore(32,root)
            mstore(32,keccak256(0,64))
            root := keccak256(0,64)
        }
    }

    function _prospect(Input calldata a) private pure returns (Preview memory out) {
        bytes32 nativeTop=_anchors(a,out);
        Work memory w;
        _groups(a,w,out);
        bytes32[32] memory stakes=w.stakes;
        uint64[32] memory sums=w.sums;
        bytes32[32] memory seats=w.seats;
        bytes32 sumTag=keccak256("6529.MerkleSumNode.v1");
        bytes32 nodeTag=keccak256("6529.NativeShsSeatNode.v1");
        // All subtotals are positive parts of the checked uint32 total.
        // Each pair therefore fits in uint64 without any narrowing.
        assembly ("memory-safe") {
            let buf := mload(0x40)
            for { let width := 1024 } gt(width,32) { width := shr(1,width) } {
                for { let i := 0 } lt(i,width) { i := add(i,64) } {
                    let j := shr(1,i)
                    let s := add(stakes,i)
                    let leftWeight := mload(add(sums,i))
                    let b := mload(add(add(sums,i),32))
                    mstore(buf,sumTag)
                    mstore(add(buf,32),mload(s))
                    mstore(add(buf,64),leftWeight)
                    mstore(add(buf,96),mload(add(s,32)))
                    mstore(add(buf,128),b)
                    mstore(add(stakes,j),keccak256(buf,160))
                    mstore(add(sums,j),add(leftWeight,b))
                    mstore(buf,nodeTag)
                    mstore(add(buf,32),mload(add(seats,i)))
                    mstore(add(buf,64),mload(add(add(seats,i),32)))
                    mstore(add(seats,j),keccak256(buf,96))
                }
            }
        }
        if (w.stakes[0]!=nativeTop || w.sums[0]!=out.total) revert WrongRoster();
        out.top=w.seats[0];
        bytes32 ranges=keccak256(abi.encode(keccak256("6529.NativeShsRanges.v1"),
            FIRST,SPAN,FIRST,SPAN,FIRST,SPAN));
        out.table=keccak256(abi.encode(keccak256("6529.NativeShsSeatTable.v1"),uint16(1),
            network,configPin(),activationSchedule,uint16(1),DAY,previousRoster,out.roster,out.grant,
            out.opening,count,out.total,out.total,uint64(0),uint8(0),ranges,out.top));
        out.nodeRoot=_fold(out.pis);
        if (out.nodeRoot==0 || out.top==0 || out.table==0) revert WrongAssignment();
    }

    function preview(Input calldata a) external pure returns (Preview memory) {
        return _prospect(a);
    }
}
