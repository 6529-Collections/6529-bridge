// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;
import {Historical} from "./Historical.sol";
import {RosterLite} from "./RosterLite.sol";
import {Trial} from "./Trial.sol";
import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {StateProof} from "../../src/r19/StateProof.sol";
import {P128Field} from "./P128Field.sol";
import {P128KeccakGkrModule} from "./P128KeccakGkrModule.sol";
import {P128LogUpGkrModule} from "./P128LogUpGkrModule.sol";
import {P128Stage3AirModule} from "./P128Stage3AirModule.sol";
import {P128WhirModule} from "./P128WhirModule.sol";

interface IPaths {
    function record(bytes calldata,bytes calldata) external returns (bytes32);
}
/// Native registration and exactly one checkpoint per proof. Start from the fixed anchor or the prior publication.
contract Burst {
    error InvalidPins();
    error RejectedBatch();

    bytes32 public constant PROGRAM_BUNDLE=0xcc235c37734069fd490c0e1ff96ea80844a8d0c3e286228337393219e6753f6d;
    bytes32 private constant s3=0xea8072329512103d61fbe8ddf477c682a36c2bae75c91747bcb151aaa2f6200f;
    bytes32 private constant s2=0x2a0ed15ecffe67b185bcad5f81a56a6d61074cdd4fe253822167719c82ae3f8c;
    bytes32 private constant openRoot=0x5febc29705915886c2410529d9c5c5ef0a83c77517f2e47d066e4d9bf21a18b4;

    address constant FIRST = address(uint160(0x008464135c8f25da09e49bc8782676a84730c318bc));
    bytes32 constant FIRST_HASH = 0x5eea3a89994856ea15af697caf3efa364d6155bcf346c69c1156d14c5184242a;
    bytes32 constant FIRST_ROOT = 0x5e8e3dc104e061c9945918ef7a0edebed7519d96cebf292aa2bc2004a217f9f6;
    bytes32 constant FIRST_DOMAIN = keccak256("6529-keccak-s3-t256-v1");
    function _modulePins() private view {
        if (FIRST.codehash != FIRST_HASH || block.chainid != 31337 || address(uint160(0x005fbdb2315678afecb367f032d93f642f64180aa3)).codehash!=0x76b7e1cd8bb84405c949ad7d02be3e81629a640da3845c8e40ff049802c1580e ||
           address(uint160(0x00e7f1725e7734ce288f8367e1bb143e90bb3f0512)).codehash!=0x2b383e1af8c50f7094af46d5aab6c7f56428aea44fd23a5818457e8a84fbce33 ||
           address(uint160(0x009fe46736679d2d9a65f0992f2272de9f3c7fa6e0)).codehash!=0xba239c498d6c20e45fb315aa3088746ba2ed651197e4121d9a70757cbd108acf ||
           address(uint160(0x00cf7ed3acca5a467e9e704c703e8d87f634fb0fc9)).codehash!=0x7abb46c11c16574e0163e6c943216ebcbe287ecce7f33edfc5b7d746d532d285) revert InvalidPins();
    }

    // Off-chain opening extraction using eth_call. The function has no
    // publication authority and never writes state. It checks the same roots.
    function verifyStage3(bytes32 r3,bytes32 r2,bytes32 r1,uint256 p0,uint256 p1,bytes calldata data)
        external view returns (bool)
    {
        _modulePins();
        if((r3!=FIRST_ROOT && r3!=s3) || r2!=s2 || r1!=openRoot) revert InvalidPins();
        return _verifyStage3(r3,r2,r1,p0,p1,data);
    }

    // The public input consists of two 16 byte little-endian values.
    function _half(bytes32 digest, uint256 offset) private pure returns (uint256 result) {
        assembly ("memory-safe") {
            let x := and(shr(mul(8, sub(16, offset)), digest), 0xffffffffffffffffffffffffffffffff)
            let m := 0x00ff00ff00ff00ff00ff00ff00ff00ff
            x := or(shl(8, and(x, m)), and(shr(8, x), m))
            m := 0x0000ffff0000ffff0000ffff0000ffff
            x := or(shl(16, and(x, m)), and(shr(16, x), m))
            m := 0x00000000ffffffff00000000ffffffff
            x := or(shl(32, and(x, m)), and(shr(32, x), m))
            result := or(shl(64, and(x, 0xffffffffffffffff)), shr(64, x))
        }
    }

    /// The two reserved fields must be empty. The fused program checks the
    /// evaluation claim internally and binds the fixed program commitment.
    function _verifyBatch(uint64 height,bytes32 nodeRoot, bytes32 H, bytes calldata appProof, bytes memory openProof)
        private
        view
        returns (bool)
    {
        _modulePins();
        if (H != 0 || openProof.length != 0 || appProof.length == 0) revert RejectedBatch();
        bytes32 digest = keccak256(abi.encodePacked(IV, nodeRoot));
        if (!_verifyStage3(height==304 ? s3 : FIRST_ROOT, s2, openRoot, _half(digest, 0), _half(digest, 16), appProof)) {
            revert RejectedBatch();
        }
        return true;
    }
    bytes32 private constant DOMAIN_SEP = keccak256("6529-keccak-s3-width35-v1");

    uint256 internal constant MAIN_VARS = 23;
    uint256 internal constant LOGUP_DEPTH = 23;
    uint256 internal constant LOGUP_GRIND_BITS = 18;

    uint256 internal constant OFF_ROOT_MAIN = 0;
    uint256 internal constant OFF_KECCAK_GKR = 32;
    uint256 internal constant OFF_LOGUP_NONCE = 32 + 14016; // 14,048
    uint256 internal constant OFF_ROOT_AUX = 14048 + 8; // 14,056
    uint256 internal constant OFF_LOGUP_GKR = 14056 + 32; // 14,088
    uint256 internal constant OFF_AIR = 14088 + 13648; // 27,736
    uint256 internal constant OFF_WHIR = 27736 + 2272; // 30,008

    function _verifyStage3(
        bytes32 expectedS3RootFixed,
        bytes32 expectedS2RootFixed,
        bytes32 expectedS1VkDigest,
        uint256 pubIn0,
        uint256 pubIn1,
        bytes calldata proof
    ) private view returns (bool) {
        if (((pubIn0 | pubIn1) >> 192) != 0) revert P128Field.InvalidFieldElement();
        if (proof.length <= OFF_WHIR) revert P128Field.InvalidProof();

        bytes32 rootMain;
        bytes32 rootAux;
        assembly ("memory-safe") {
            rootMain := calldataload(add(proof.offset, OFF_ROOT_MAIN))
            rootAux := calldataload(add(proof.offset, OFF_ROOT_AUX))
        }

        bytes32 state = expectedS3RootFixed==FIRST_ROOT ? FIRST_DOMAIN : DOMAIN_SEP;
        state = P128Field.absorbBytes32(state, expectedS3RootFixed);
        state = P128Field.absorbBytes32(state, expectedS2RootFixed);
        state = P128Field.absorbBytes32(state, expectedS1VkDigest);
        state = P128Field.absorbBytes32(state, bytes32(pubIn0));
        state = P128Field.absorbBytes32(state, bytes32(pubIn1));
        state = P128Field.absorbBytes32(state, rootMain);

        uint256[89] memory inp;
        state = _gkrInto(inp, state, proof[OFF_KECCAK_GKR:OFF_LOGUP_NONCE]);

        (state,) = P128Field.verifyPow(state, proof, OFF_LOGUP_NONCE, LOGUP_GRIND_BITS);

        uint256 gamma;
        uint256 beta;
        (gamma, state) = P128Field.squeezeScalar(state);
        (beta, state) = P128Field.squeezeScalar(state);

        state = P128Field.absorbBytes32(state, rootAux);
        uint256 alphaKec;
        (alphaKec, state) = P128Field.squeezeScalar(state);

        state = _logInto(inp, state, proof[OFF_LOGUP_GKR:OFF_AIR]);
        inp[0] = uint256(state);
        inp[1] = uint256(expectedS2RootFixed);
        inp[2] = uint256(expectedS1VkDigest);
        inp[3] = pubIn0;
        inp[4] = pubIn1;
        inp[5] = gamma;
        inp[6] = beta;
        inp[7] = alphaKec;

        bytes memory result = _airResult(inp, proof[OFF_AIR:OFF_WHIR]);
        _whirLast(result, expectedS3RootFixed, rootMain, rootAux, proof[OFF_WHIR:]);
        return true;
    }

    // Canonical ABI for the two module runtimes checked by _modulePins.
    function _fixedReply(address target, bytes memory request, uint256 size)
        private view returns (bytes memory raw)
    {
        bool ok;
        (ok, raw) = target.staticcall(request);
        if (!ok) {
            assembly ("memory-safe") { revert(add(raw, 32), mload(raw)) }
        }
        if (raw.length != size) revert P128Field.InvalidProof();
    }

    function _airResult(uint256[89] memory inp, bytes calldata part)
        private view returns (bytes memory)
    {
        bytes memory request=new bytes(4+91*32+part.length);
        uint256 selector=uint32(P128Stage3AirModule.verifyAir.selector);
        assembly ("memory-safe") {
            mstore(add(request,32),shl(224,selector))
            let p:=add(request,36)
            mcopy(p,inp,2848)
            mstore(add(p,2848),2880)
            mstore(add(p,2880),part.length)
            calldatacopy(add(p,2912),part.offset,part.length)
        }
        return _fixedReply(address(uint160(0x009fe46736679d2d9a65f0992f2272de9f3c7fa6e0)),request,27*32);
    }

    function _whirLast(bytes memory air,bytes32 fixedRoot,bytes32 main,bytes32 aux,bytes calldata part)
        private view
    {
        // 9 header words, 24 words for rEval, dynamic part length and bytes.
        // Solidity has already zeroed the allocated ABI padding.
        bytes memory request=new bytes(4+34*32+((part.length+31)&~uint256(31)));
        // Initial has only the recorded-opening entry point, including at 288 -> 296.
        uint256 selector=uint32(fixedRoot!=FIRST_ROOT && msg.sig==this.advanceOnce.selector ?
            P128WhirModule.verifyUnstaged.selector : P128WhirModule.verifyWhir3Stage3.selector);
        assembly ("memory-safe") {
            mstore(add(request,32),shl(224,selector))
            let p:=add(request,36)
            mstore(p,mload(add(air,32)))
            mstore(add(p,32),fixedRoot)
            mstore(add(p,64),main)
            mstore(add(p,96),aux)
            mstore(add(p,128),288)
            mcopy(add(p,160),add(air,800),96)
            mstore(add(p,256),1056)
            mstore(add(p,288),23)
            mcopy(add(p,320),add(air,64),736)
            mstore(add(p,1056),part.length)
            calldatacopy(add(p,1088),part.offset,part.length)
        }
        bytes memory result=_fixedReply(fixedRoot==FIRST_ROOT ? FIRST : address(paths),request,32);
        if(abi.decode(result,(uint256))!=part.length) revert P128Field.InvalidProof();
    }

    function _gkrInto(uint256[89] memory inp, bytes32 initial, bytes calldata part)
        private view returns (bytes32 next)
    {
        // Static return tuple: 56 words in the exact AIR order, then the state.
        bytes memory raw = _fixedReply(address(uint160(0x005fbdb2315678afecb367f032d93f642f64180aa3)),
            abi.encodeCall(P128KeccakGkrModule.verifyGkr, (initial, part)), 57*32);
        assembly ("memory-safe") {
            let data := add(raw, 32)
            mcopy(add(inp, 256), data, 1792)
            next := mload(add(data, 1792))
        }
    }

    function _logInto(uint256[89] memory inp, bytes32 initial, bytes calldata part)
        private view returns (bytes32 next)
    {
        // ((uint256[] rPoint, uint256 num, uint256 den), bytes32 next)
        bytes memory raw = _fixedReply(address(uint160(0x00e7f1725e7734ce288f8367e1bb143e90bb3f0512)),
            abi.encodeCall(P128LogUpGkrModule.verifyLogUpGkr, (initial, 0, LOGUP_DEPTH, part)), 29*32);
        uint256 tupleOffset;
        uint256 arrayOffset;
        uint256 n;
        assembly ("memory-safe") {
            let data := add(raw, 32)
            tupleOffset := mload(data)
            next := mload(add(data, 32))
            arrayOffset := mload(add(data, 64))
            n := mload(add(data, 160))
        }
        if (tupleOffset != 64 || arrayOffset != 96 || n != LOGUP_DEPTH)
            revert P128Field.InvalidProof();
        assembly ("memory-safe") {
            let data := add(raw, 32)
            mcopy(add(inp, 2048), add(data, 192), 736)
            mcopy(add(inp, 2784), add(data, 96), 64)
        }
    }

    error InvalidBinding();
    error Mismatch();
    error InvalidProof();
    error Early();
    error Duplicate();
    event Prepared(bytes32 indexed id,bytes32 indexed tree,address indexed sender);
    event Finalized(bytes32 indexed id,bytes32 indexed blockRoot,bytes32 indexed stateRoot,
        uint64 height,bytes32 seatTable,bytes32 cumulative,address sender);
    bytes32 public constant IV=0x063a7a6d171bcbaef6cac2e9f5bbc2f5b04704e2db51089c3012973bbb0f989c;
    bytes32 private constant NODE=keccak256("6529.AzDutyNode.v1");
    bytes32 private constant ROSTER_CODE=0xee1a270829bc07caadf9b56559ece3023c41f61876efd0b4cd4e792a1b818ca7;
    bytes32 private constant NATIVE_CODE=0x56c4004da8caa01e3e207ea379f8586ab7a7895bd60ba1d41cd8e09da9449d16;
    bytes32 private constant PATHS_CODE=0x7abb46c11c16574e0163e6c943216ebcbe287ecce7f33edfc5b7d746d532d285;
    RosterLite public immutable source;
    Trial public immutable nativeReader;
    IPaths public immutable paths;
    bytes32 public immutable domain;
    mapping(bytes32=>bool) public pending;
    bytes32 public accepted;
    bytes32 public table;
    bytes32 public weightHash;
    struct Head {
        bytes32 blockRoot;
        bytes32 stateRoot;
        bytes32 rosterRoot;
        bytes32 continuation;
    }
    Head private current;
    bytes32 private constant NETWORK=0x3cb8c951f075c50f0255f3eeb3d802fb653291bc6cb77893ead8b11ec6bc6956;
    bytes32 private constant SCHEDULE=0x516b69653c8e92b4b22bb072e6d74b7c8a1df914fc6c83f0547a9a5e4d8c8c00;
    // The small fields share the storage word with depth.
    mapping(bytes32=>uint64) public published;
    uint8 public depth;
    uint64 private atSlot;
    uint64 private atTime;
    uint32 private atRule;
    uint32 private atVersion;
    uint32 private constant VERSION=uint32(bytes4(keccak256("6529.Pilot.KeccakSparseGap.v1")));
    struct Context {
        bytes32 roster;
        bytes32 grant;
        bytes32 manifest;
        bytes32 top;
    }
    struct Claim {
        bytes32 joint;
        bytes32 seatTable;
        bytes32 weightCommitment;
        bytes32 contextHash;
        Trial.Track track;
    }

    constructor(RosterLite s,Trial n,IPaths p) {
        _modulePins();
        if(address(p)!=address(uint160(0x00cf7ed3acca5a467e9e704c703e8d87f634fb0fc9))) revert InvalidPins();
        source=s;
        nativeReader=n;
        paths=p;
        _check();
        if(keccak256(abi.encode(keccak256("6529.Pilot.ShsHistoryAnchor.v1"),s.network(),s.authority(),s.configPin(),
            s.activationSchedule(),uint256(s.count()),IV))!=n.profile()) revert InvalidBinding();
        domain=keccak256(abi.encode(keccak256("6529.Pilot.KeccakStream.v2"),block.chainid,
            address(this),s,n,p,ROSTER_CODE,NATIVE_CODE,PATHS_CODE,PROGRAM_BUNDLE,IV,FIRST,FIRST_HASH,FIRST_ROOT,FIRST_DOMAIN));
    }
    function _check() private view {
        if(block.chainid!=31337 || address(source).codehash!=ROSTER_CODE ||
            address(nativeReader).codehash!=NATIVE_CODE || FIRST.codehash!=FIRST_HASH || address(paths).codehash!=PATHS_CODE) revert InvalidBinding();
    }
    modifier fresh() {
        _check();
        if(depth>2 || atSlot==304) revert Duplicate();
        if(msg.data.length>125000) revert Mismatch();
        _;
    }
    // Indexed native reader, v1. Wire integers are big endian, measured in bytes.
    // "52 94 05 00" || u24 expanded size || sequence of
    // u16 literal length || u16 match length || u24 source || literal bytes.
    // Each match must refer to bytes already written, with no overlap.
    function _unpack(bytes calldata wire,Context memory ctx,bytes memory prefix) private view returns(bytes memory out) {
        address helper=address(source);
        if(prefix.length!=96 || wire.length<14 || bytes4(wire[:4])!=0x52940500) revert Mismatch();
        uint256 size=uint24(bytes3(wire[4:7]));
        if(size>108000 || size%32!=4 || size<=wire.length) revert Mismatch();
        assembly ("memory-safe") {
            out:=mload(0x40)
            mstore(out,add(size,256))
            let dst:=add(out,32)
            let dstEnd:=add(dst,size)
            let finalEnd:=add(dstEnd,256)
            mstore(0x40,and(add(finalEnd,31),not(31)))
            // The ABI request length is 4 modulo 32. Clear its last padded word.
            mstore(sub(finalEnd,4),0)
            let cursor:=dst
            let end:=add(wire.offset,wire.length)
            for {let p:=add(wire.offset,7)} lt(p,end) {} {
                let header:=calldataload(p)
                let lit:=shr(240,header)
                let copy:=and(shr(224,header),65535)
                let src:=and(shr(200,header),16777215)
                p:=add(p,7)
                let afterLit:=add(cursor,lit)
                let afterCopy:=add(afterLit,copy)
                if or(gt(add(p,lit),end),gt(afterCopy,dstEnd)) {revert(0,0)}
                if gt(add(add(dst,src),copy),afterLit) {revert(0,0)}
                if iszero(copy) {
                    if or(or(src,iszero(lit)),iszero(eq(add(p,lit),end))) {revert(0,0)}
                }
                calldatacopy(cursor,p,lit)
                mcopy(afterLit,add(dst,src),copy)
                cursor:=afterCopy
                p:=add(p,lit)
            }
            if iszero(eq(cursor,dstEnd)) {revert(0,0)}
            mstore(dstEnd,helper)
            dstEnd:=add(dstEnd,32)
            mcopy(dstEnd,ctx,128)
            mcopy(add(dstEnd,128),add(prefix,32),96)
        }
    }

    function _window(bytes calldata wire,Context memory ctx,bytes memory prefix)
        private view returns(Trial.Track memory out)
    {
        bytes memory data=_unpack(wire,ctx,prefix);
        if(bytes4(data)!=Trial.preview.selector) revert Mismatch();
        bytes memory result=new bytes(1664);
        address reader=address(nativeReader);
        bool ok;
        assembly ("memory-safe") {
            ok:=staticcall(gas(),reader,add(data,32),mload(data),add(result,32),1664)
            ok:=and(ok,eq(returndatasize(),1664))
        }
        if(!ok) revert Mismatch();
        return abi.decode(result,(Trial.Track));
    }
    function _unary(bytes32 v) private pure returns(bytes32) {
        if(v==0) revert Mismatch();
        return keccak256(abi.encode(NODE,v));
    }

    function _consistent(Trial.Track memory t,bytes32 roster,bytes32 hint) private pure {
        FinalizedState memory s=t.states[0];
        if(t.manifest==0 || (s.height!=288 && s.height!=296 && s.height!=304) || s.slot!=s.height || 8*s.epoch!=s.slot ||
           s.network!=NETWORK || s.scheduleRoot!=SCHEDULE || s.rosterRoot!=roster ||
           s.verifierVersion!=VERSION || s.blockRoot==0 || s.stateRoot==0 ||
           t.statements[0]!=_unary(hint) || t.boundaries[0]==0 || t.early[0]==0 ||
           t.boundaries[1]==0 || t.early[1]==0) revert Mismatch();
    }
    function inspect(RosterLite.Input calldata input,bytes[] calldata packets,bytes32[] calldata hints)
        public view returns(Claim memory x)
    {
        _check();
        if(depth!=0 || packets.length!=1 || hints.length!=2) revert Mismatch();
        RosterLite.Preview memory r=source.preview(input);
        if(r.table==0 || r.total==0 || r.top==0 || r.nodeRoot!=_unary(hints[0])) revert Mismatch();
        x.seatTable=r.table;
        if(input.prefix.length!=1184) revert Mismatch();
        x.weightCommitment=bytes32(input.prefix[:32]);
        bytes memory pages=abi.encode(x.weightCommitment,keccak256(input.prefix[32:1056]),uint256(r.total));
        Context memory ctx=Context(r.roster,r.grant,r.opening,r.top);
        x.contextHash=keccak256(abi.encode(ctx,keccak256(pages)));
        x.track=_window(packets[0],ctx,pages);
        _consistent(x.track,r.roster,hints[1]);
        // The 304 proof covers a continuation. It cannot enroll the roster.
        if(x.track.states[0].height==304 || x.track.boundaries[2]!=0) revert Mismatch();
        x.joint=_unary(keccak256(abi.encode(_unary(r.nodeRoot),x.track.statements[0])));
    }

    // Reconstitute, in order, original words 0..4,7..9,20..21,28..29,32..33,
    // 41,55, 8 uint64s (early, late, height and time), then 2 uint32 rules.
    // Slot equals height only in this gapless profile. All other bytes, including
    // the second state's verifier version, remain the original canonical zeros.
    function _expand(bytes calldata wire) private pure returns(bytes memory plain) {
        if(wire.length!=584) revert Mismatch();
        plain=new bytes(56*32);
        uint256 ver=VERSION;
        assembly ("memory-safe") {
            let p:=add(plain,32)
            let w:=wire.offset
            calldatacopy(p,w,160)
            calldatacopy(add(p,224),add(w,160),96)
            calldatacopy(add(p,640),add(w,256),64)
            calldatacopy(add(p,896),add(w,320),64)
            calldatacopy(add(p,1024),add(w,384),64)
            calldatacopy(add(p,1312),add(w,448),32)
            calldatacopy(add(p,1760),add(w,480),32)
            // The early and late totals are native big-endian u64 values.
            mstore(add(p,352),shr(192,calldataload(add(w,512))))
            mstore(add(p,384),shr(192,calldataload(add(w,520))))
            mstore(add(p,480),shr(192,calldataload(add(w,528))))
            mstore(add(p,512),shr(192,calldataload(add(w,536))))
            mstore(add(p,960),ver)
            mstore(add(p,1280),mload(add(p,896)))
            for {let k:=0} lt(k,2) {k:=add(k,1)} {
                let t:=add(add(p,608),mul(k,384))
                let off:=add(add(w,544),mul(k,16))
                let height:=shr(192,calldataload(off))
                mstore(t,NETWORK)
                mstore(add(t,96),shr(3,height))
                mstore(add(t,128),height)
                mstore(add(t,160),height)
                mstore(add(t,192),shr(192,calldataload(add(off,8))))
                mstore(add(t,224),shr(224,calldataload(add(add(w,576),mul(k,4)))))
                mstore(add(t,256),SCHEDULE)
            }
        }
    }
    function follow(bytes calldata prior,Context calldata ctx,bytes calldata prefix,bytes calldata packet,bytes32 hint)
        public view returns(Claim memory x)
    {
        _check();
        // A final word, if present, is either the enrollment child (288->296)
        // or the preceding accepted ID (296->304 after 288). No authority lives in this word.
        if((depth!=1 && depth!=2) || (atSlot!=296 && atSlot!=288) ||
           (prior.length!=584 && prior.length!=616) || prefix.length!=96 ||
           bytes32(prefix[:32])!=weightHash || ctx.roster!=current.rosterRoot) revert Mismatch();
        bytes32 previous;
        if(depth==2) {
            if(atSlot!=296 || prior.length!=616) revert Mismatch();
            previous=bytes32(prior[584:]);
            if(previous==0) revert Mismatch();
        }
        bytes memory former=_expand(prior[:584]);
        if(keccak256(abi.encodePacked(domain,previous,former))!=accepted) revert Mismatch();
        Claim memory old=abi.decode(former,(Claim));
        if(keccak256(abi.encode(ctx,keccak256(prefix)))!=old.contextHash || old.seatTable!=table ||
           old.weightCommitment!=weightHash || old.track.states[0].blockRoot!=current.blockRoot) revert Mismatch();
        x.seatTable=table;
        x.weightCommitment=weightHash;
        x.contextHash=old.contextHash;
        x.track=_window(packet,ctx,prefix);
        _consistent(x.track,ctx.roster,hint);
        if(old.track.states[0].height!=atSlot || x.track.manifest!=old.track.manifest) revert Mismatch();
        if(x.track.states[0].height==296) {
            if(depth!=1 || atSlot!=288 || prior.length!=616 ||
               x.track.boundaries[2]!=0 ||
               x.track.states[0].blockRoot!=old.track.states[1].blockRoot ||
               x.track.states[1].blockRoot!=old.track.boundaries[0] ||
               x.track.boundaries[0]!=old.track.boundaries[1] ||
               x.track.early[0]!=old.track.early[1] || x.track.late[0]!=old.track.late[1]) revert Mismatch();
            bytes32 registration=_unary(_unary(bytes32(prior[584:])));
            if(old.joint!=_unary(keccak256(abi.encode(registration,old.track.statements[0])))) revert Mismatch();
            x.joint=_unary(keccak256(abi.encode(registration,x.track.statements[0])));
            return x;
        }
        if(x.track.states[0].height!=304 || (depth==1 && prior.length!=584)) revert Mismatch();
        if(atSlot==288) {
            // E304 and the independently accepted E288 share an authenticated branch.
            // Recheck the stored target at 304. Its finality is established only now.
            if(x.track.boundaries[2]!=current.blockRoot ||
               x.track.states[0].blockRoot!=old.track.boundaries[0] ||
               x.track.states[1].blockRoot!=old.track.states[1].blockRoot) revert Mismatch();
        } else {
            if(x.track.boundaries[2]!=0 ||
               x.track.states[0].blockRoot!=old.track.states[1].blockRoot ||
               x.track.states[1].blockRoot!=current.blockRoot ||
               x.track.boundaries[0]!=old.track.boundaries[1] || x.track.early[0]!=old.track.early[1] ||
               x.track.late[0]!=old.track.late[1]) revert Mismatch();
        }
        x.joint=_unary(_unary(x.track.statements[0]));
    }
    function advance(bytes calldata prior,Context calldata ctx,bytes calldata prefix,bytes calldata packet,bytes32 hint,
                     bytes calldata frame,bytes calldata evidence) external fresh {
        _prepare(follow(prior,ctx,prefix,packet,hint),frame,evidence);
    }
    function _prepare(Claim memory x,bytes calldata frame,bytes calldata evidence) private {
        bytes32 id=keccak256(abi.encode(domain,accepted,x));
        if(pending[id]) revert Duplicate();
        if(frame.length!=0) {
            if((x.track.states[0].height==304 ? paths : IPaths(FIRST)).record(frame,evidence)!=keccak256(frame)) revert InvalidProof();
        } else if(evidence.length!=0) revert Mismatch();
        pending[id]=true;
        emit Prepared(id,x.joint,msg.sender);
    }
    function prepare(RosterLite.Input calldata input,bytes[] calldata packets,bytes32[] calldata hints,
                     bytes calldata frame,bytes calldata evidence) external fresh {
        _prepare(inspect(input,packets,hints),frame,evidence);
    }
    function _publish(bytes32 id,FinalizedState memory s) private {
        if(s.nativeTimeMs==0 || published[s.blockRoot]!=0) revert Mismatch();
        published[s.blockRoot]=s.nativeTimeMs;
        emit Finalized(id,s.blockRoot,s.stateRoot,s.height,table,weightHash,msg.sender);
    }

    /// Confirm one fresh state entirely from this transaction.
    function advanceOnce(bytes calldata prior,Context calldata ctx,bytes calldata prefix,bytes calldata packet,
                         bytes32 hint,bytes calldata proof) external fresh {
        Claim memory x=follow(prior,ctx,prefix,packet,hint);
        bytes32 id=keccak256(abi.encode(domain,accepted,x));
        _finish(x,id,proof);
    }
    function confirm(bytes calldata report,bytes calldata proof) public fresh {
        if(proof.length==0) revert Mismatch();
        bytes memory opened=_expand(report);
        bytes32 id=keccak256(abi.encodePacked(domain,accepted,opened));
        if(!pending[id]) revert Mismatch();
        Claim memory x=abi.decode(opened,(Claim));
        _finish(x,id,proof);
    }
    function _finish(Claim memory x,bytes32 id,bytes calldata proof) private {
        FinalizedState memory s=x.track.states[0];
        if(depth!=0 && s.height!=304 && !(depth==1 && atSlot==288 && s.height==296)) revert Mismatch();
        if(block.timestamp*1000<s.nativeTimeMs+24*300000) revert Early();
        if(!_verifyBatch(uint64(s.height),x.joint,bytes32(0),proof,"")) revert InvalidProof();
        delete pending[id];
        table=x.seatTable;
        weightHash=x.weightCommitment;
        _publish(id,s);
        accepted=id;
        current=Head(s.blockRoot,s.stateRoot,s.rosterRoot,s.continuation);
        atSlot=s.slot;
        atTime=s.nativeTimeMs;
        atRule=s.rule;
        atVersion=s.verifierVersion;
        ++depth;
    }
    function confirmAndOpen(bytes calldata report,bytes calldata proof,bytes32 root,
            bytes calldata key,bytes calldata statePath,uint64 oldest)
        external returns(bytes memory)
    {
        confirm(report,proof);
        if(current.blockRoot!=root || atTime<oldest) revert InvalidProof();
        return StateProof.verify(root,key,statePath);
    }
    function latest() public view returns(FinalizedState memory) {
        _check();
        if(accepted==0) revert InvalidProof();
        return FinalizedState(NETWORK,current.blockRoot,current.stateRoot,
            atSlot/8,atSlot,atSlot,atTime,atRule,SCHEDULE,current.rosterRoot,
            current.continuation,atVersion);
    }
    function weightAt(bytes calldata prefix,uint32 i) external view returns(uint32) {
        _check();
        if(accepted==0 || i>=4096 || prefix.length!=16384 || keccak256(prefix)!=weightHash) revert Mismatch();
        uint256 off=4*uint256(i);
        uint32 prev=off==0 ? 0 : uint32(bytes4(prefix[off-4:off]));
        return uint32(bytes4(prefix[off:off+4]))-prev;
    }
    function open(bytes32 root,bytes calldata key,bytes calldata proof,uint64 oldest,bool requireLatest)
        external view returns(bytes memory)
    {
        _check();
        if(published[root]==0 || (requireLatest && root!=current.blockRoot)) revert InvalidProof();
        if(published[root]<oldest) revert Early();
        return StateProof.verify(root,key,proof);
    }
}
