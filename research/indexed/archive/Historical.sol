// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";
import {StateV2,StateFields} from "../../src/StateV2.sol";
import {StateProof} from "../../src/r19/StateProof.sol";
import {NativeHistory} from "../../test/r19/state/NativeHistory.sol";
import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";

library Historical {
    error WrongHistoricalState();
    error WrongFinality();
    error WrongFormat();
    error Expired();

    function fresh(FinalizedState memory state,uint64 maxAgeMs) internal view {
        uint nowMs=block.timestamp*1000;
        if(nowMs<state.nativeTimeMs || nowMs-state.nativeTimeMs>=maxAgeMs) revert Expired();
    }
    function nic(FinalizedState memory state,bytes32 principal,bytes calldata proof)
        internal pure returns(bool present,int128 score,uint64 raters)
    {
        if(state.rule!=2) revert WrongFormat();
        bytes calldata value=StateProof.verify(state.blockRoot,
            abi.encodePacked(hex"070401",principal,uint8(2),bytes32(0)),proof);
        if(value.length==0) return (false,0,0);
        if(value.length!=28 || bytes4(value)!=hex"07040001") revert WrongFormat();
        uint row=uint(bytes32(value));
        return (true,int128(uint128(row>>96)),uint64(row>>32));
    }
    function _record(Wire.Prior calldata row) private pure returns(FinalizedState memory) {
        StateFields calldata f=row.state;
        if(row.fieldsHash==0 || f.height!=8*f.epoch || f.ruleVersion!=2 ||
           f.nativeTime!=20746*86400000+f.height*300000 ||
           f.nextRosterHeight!=0 || f.nextRosterRoot!=0) revert WrongHistoricalState();
        return FinalizedState(f.networkId,Wire.blockRoot(f,row.fieldsHash),StateV2.hash(f),f.epoch,f.height,
            f.height,f.nativeTime,f.ruleVersion,f.ruleScheduleRoot,f.rosterRoot,f.txHistoryAcc,
            uint32(bytes4(keccak256("6529.Pilot.AzLinked.Direct.R5.v1"))));
    }

    // Caller binds end to an accepted 304, prior to authenticated P319.F37.
    // Opening ancestry alone never assigns finality to a historical state.
    function resolve(FinalizedState memory end,bytes32 prior,bytes calldata encoded)
        internal pure returns(FinalizedState memory earlier)
    {
        if(end.height!=304 || end.epoch!=38 || end.blockRoot==0 || prior==0) revert WrongHistoricalState();
        if(encoded.length==0) return end;
        if(encoded.length<1280 || uint(bytes32(encoded[1152:1184]))!=1216) revert WrongFormat();
        Wire.Prior calldata anchor;
        Wire.Prior calldata row;
        assembly ("memory-safe") {
            anchor:=encoded.offset
            row:=add(encoded.offset,576)
        }
        uint length=uint(bytes32(encoded[1216:1248]));
        uint off=1248+((length+31)/32)*32;
        if(uint(bytes32(encoded[1184:1216]))!=off) revert WrongFormat();
        bytes calldata path=encoded[1248:1248+length];
        uint n=uint(bytes32(encoded[off:off+32]));
        bytes calldata record=encoded[off+32:off+32+n];
        if(keccak256(encoded)!=keccak256(abi.encode(anchor,row,path,record))) revert WrongFormat();
        if(keccak256(abi.encode(end))!=keccak256(abi.encode(_record(anchor)))) revert WrongHistoricalState();
        earlier=_record(row);
        if(earlier.network!=end.network || earlier.rosterRoot!=end.rosterRoot ||
           earlier.scheduleRoot!=end.scheduleRoot ||
           !NativeHistory.verify(earlier,end,anchor.state,path)) revert WrongHistoricalState();
        if(earlier.height==296) {
            if(earlier.blockRoot!=prior || record.length!=0) revert WrongFinality();
        } else if(earlier.height==288) {
            bytes calldata f=StateProof.verify(end.blockRoot,hex"0c1a",record);
            if(f.length!=149 || bytes4(f)!=hex"0c1a0001" || uint8(f[4])>=16 ||
               uint64(bytes8(f[85:93]))!=36 || bytes32(f[93:125])!=earlier.blockRoot) revert WrongFinality();
        } else revert WrongHistoricalState();
    }
}

/// Stateless local diagnostics only. No record storage or acceptance.
contract HistoricalSamples {
    function inspect(FinalizedState calldata end,bytes32 prior,bytes calldata query,
                     bytes32 principal,bytes calldata proof)
        external pure returns(FinalizedState memory state,bool present,int128 score,uint64 raters)
    {
        state=Historical.resolve(end,prior,query);
        (present,score,raters)=Historical.nic(state,principal,proof);
    }
}
