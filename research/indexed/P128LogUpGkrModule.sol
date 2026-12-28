// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

/// Same ordered transcript as P128LogUpGkrModule for depth 23, expected sum zero.
/// Reuse the per-level buffer. Each prior coordinate is read before it is overwritten.
contract P128LogUpGkrModule {
    uint256 constant P = 0xfffffffffffffffffffffff700000001;
    uint256 constant M = 0xffffffffffffffffffffffffffffffff;
    uint256 constant HALF = 0x7ffffffffffffffffffffffb80000001;
    uint256 constant SIXTH = 0x2aaaaaaaaaaaaaaaaaaaaaa92aaaaaab;
    struct LogUpGkrOutput {uint256[] rPoint; uint256 numClaim; uint256 denClaim;}
    function verifyLogUpGkr(bytes32 state,uint256 expectedSum,uint256 depth,bytes calldata part)
        external pure returns (LogUpGkrOutput memory out, bytes32 next)
    {
        if(depth!=23 || expectedSum!=0 || part.length!=13648) revert();
        assembly ("memory-safe") {
            // Return heads at [0..6), in-place rPoint at [6..29).
            let result:=mload(0x40)
            let vector:=add(result,192)
            let buf:=add(result,928)
            let source:=part.offset
            let v:=0
            let d:=calldataload(source)
            if iszero(and(gt(d,0),lt(d,P))) { revert(0,0) }
            mstore(0,state)
            mstore(32,d)
            state:=keccak256(0,64)
            source:=add(source,32)
            for { let limit:=vector } lt(limit,buf) { limit:=add(limit,32) } {
                mstore(0,state)
                state:=keccak256(0,32)
                let alpha:=mod(state,P)
                let target:=addmod(v,mulmod(alpha,d,P),P)
                let weight:=1
                for { let pos:=vector } lt(pos,limit) {pos:=add(pos,32)} {
                    let r
                    let s0
                    let s2
                    let s3
                    {
                        let w0:=calldataload(source)
                        let w1:=calldataload(add(source,32))
                        source:=add(source,48)
                        s0:=shr(128,w0)
                        s2:=and(w0,M)
                        s3:=shr(128,w1)
                        if iszero(and(lt(s0,P),and(lt(s2,P),lt(s3,P)))) { revert(0,0) }
                        mstore(buf,state)
                        mstore(add(buf,32),w0)
                        mstore(add(buf,64),w1)
                        mstore(0,keccak256(buf,80))
                        state:=keccak256(0,32)
                        r:=mod(state,P)
                    }
                    {
                        let a:=mload(pos)
                        weight:=mulmod(weight,add(sub(add(1,P),a),mulmod(r,add(add(a,a),sub(P,1)),P)),P)
                        mstore(pos,r)
                    }
                    let s1:=sub(add(target,P),s0)
                    let c3:=mulmod(add(add(s3,mul(3,s1)),sub(shl(2,P),add(mul(3,s2),s0))),SIXTH,P)
                    let c2:=mulmod(add(add(s2,s0),sub(shl(2,P),shl(1,s1))),HALF,P)
                    let acc:=add(c2,mulmod(add(r,sub(P,2)),c3,P))
                    acc:=add(add(s1,sub(P,s0)),mulmod(add(r,sub(P,1)),acc,P))
                    target:=addmod(s0,mulmod(r,acc,P),P)
                }
                let v0
                let v1
                let d0
                let d1
                {
                    let w0:=calldataload(source)
                    let w1:=calldataload(add(source,32))
                    source:=add(source,64)
                    v0:=shr(128,w0)
                    v1:=and(w0,M)
                    d0:=shr(128,w1)
                    d1:=and(w1,M)
                    if iszero(and(and(lt(v0,P),lt(v1,P)),and(lt(d0,P),lt(d1,P)))) { revert(0,0) }
                    mstore(buf,state)
                    mstore(add(buf,32),w0)
                    mstore(add(buf,64),w1)
                    mstore(0,keccak256(buf,96))
                    state:=keccak256(0,32)
                }
                let gate:=add(add(mulmod(v0,d1,P),mulmod(v1,d0,P)),mulmod(alpha,mulmod(d0,d1,P),P))
                if iszero(eq(mulmod(weight,gate,P),target)) {revert(0,0)}
                let r:=mod(state,P)
                mstore(limit,r)
                v:=addmod(v0,mulmod(r,add(v1,sub(P,v0)),P),P)
                d:=addmod(d0,mulmod(r,add(d1,sub(P,d0)),P),P)
            }
            if iszero(eq(source,add(part.offset,13648))) { revert(0,0) }
            mstore(result,64)
            mstore(add(result,32),state)
            mstore(add(result,64),96)
            mstore(add(result,96),v)
            mstore(add(result,128),d)
            mstore(add(result,160),23)
            return(result,928)
        }
    }
}
