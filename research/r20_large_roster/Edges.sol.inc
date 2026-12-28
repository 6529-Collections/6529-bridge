// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {R20Roster} from "./r19/native/R20Roster.sol";
import {CheckpointBls} from "./r19/CheckpointBls.sol";

interface Fixture {
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function expectRevert(bytes4 why) external;
}

/// Standalone library checks. This harness has no checkpoint operations.
contract RosterEdges {
    using R20Roster for R20Roster.Day;
    using R20Roster for R20Roster.Book;

    Fixture private constant vm = Fixture(address(uint160(uint256(keccak256("hevm cheat code")))));
    R20Roster.Book private book;
    R20Roster.Day private day;
    R20Roster.Day private other;

    uint256 private constant N = N_SEATS;
    bytes32 private constant ROOT = N_ROOT;
    bytes32 private constant PAIRS = N_PAIRS;

    function stage(bytes calldata data) external returns (address) {
        return book.stage(data);
    }

    function register(bytes calldata data, bytes calldata order) external returns (address) {
        return book.register(data,order);
    }

    function install(bytes calldata data) external {
        day.install(20746,ROOT,PAIRS,data,book);
    }

    function checkRows(bytes calldata rows) external {
        day.prepare(rows);
        require(keccak256(day.loadRows()) == keccak256(rows));
    }

    function checkEmpty() external view {
        day.loadRows();
    }

    function _fixture(string memory key) private view returns(bytes memory) {
        return vm.readFileBinary(string.concat("fixtures/",key));
    }

    function stageAll(bytes calldata payload,bytes calldata data) external {
        for(uint256 i; i<N; i+=32){
            address page=this.stage{gas:16_000_000}(payload[176*i:176*(i+32)]);
            require(page.codehash==keccak256(bytes.concat(hex"00",data[160*i:160*(i+32)])));
        }
    }

    function _register() private {
        this.stageAll(_fixture("stages"),_fixture("expected"));
        this.register{gas:16_000_000}(_fixture("pairs"),_fixture("order"));
    }

    function _checkBytes(bytes calldata data,bytes calldata order,bytes calldata weights) private view {
        bytes memory rows=day.loadRows();
        for (uint256 i;i<N;++i) {
            uint256 offset=160*i;
            require(day.idAt(i)==bytes32(data[offset:]));
            require(day.accountAt(i)==bytes32(data[offset+32:]));
            require(day.orderAt(i)==uint16(bytes2(order[i*2:])));
            require(keccak256(day.keyAt(i))==keccak256(bytes.concat(bytes16(0),
                data[offset+64:offset+112],bytes16(0),data[offset+112:offset+160])));
            require(R20Roster.activeAt(rows,i)==uint64(bytes8(weights[9*i:])));
        }
    }

    function checkAll(bytes calldata data,bytes calldata order,bytes calldata weights) external view {
        _checkBytes(data,order,weights);
    }

    function testExactGenesis() external {
        _register();
        bytes memory rows=_fixture("weights");
        this.install{gas:16_000_000}(rows);
        require(day.w==N_SUM && day.x==day.w && day.f==0 && day.count==N);
        require(day.root==ROOT && day.pairs==PAIRS && day.rowsHash==keccak256(rows));
        vm.expectRevert(R20Roster.WrongRoster.selector);
        this.checkEmpty();
        this.checkRows(rows);
        this.checkAll(_fixture("expected"),_fixture("order"),rows);
        vm.expectRevert(R20Roster.WrongRoster.selector);
        this.install(rows);
        rows[7]^=0x01;
        vm.expectRevert(R20Roster.WrongRoster.selector);
        this.checkRows(rows);
        require(keccak256(day.loadRows())==day.rowsHash);
    }

    function testAtomicInstall() external {
        bytes memory rows=_fixture("weights");
        vm.expectRevert(R20Roster.MissingPage.selector);
        this.install(rows);
        _register();
        rows[8]=0x03;
        vm.expectRevert(R20Roster.WrongRoster.selector);
        this.install(rows);
        rows[8]=0x02;
        rows[7]^=0x01;
        vm.expectRevert(R20Roster.WrongRoster.selector);
        this.install(rows);
        require(day.root==0 && day.count==0 && day.rowsHash==0 && day.directory==address(0));
    }

    function testDirectory() external {
        bytes memory pairs=_fixture("pairs");
        bytes memory order=_fixture("order");
        vm.expectRevert(R20Roster.MissingPage.selector);
        this.register(pairs,order);
        this.stageAll(_fixture("stages"),_fixture("expected"));
        order[0]=order[2];
        order[1]=order[3];
        vm.expectRevert(R20Roster.WrongRoster.selector);
        this.register(pairs,order);
        order[0]=0xff;
        vm.expectRevert(R20Roster.WrongRoster.selector);
        this.register(pairs,order);
        order=_fixture("order");
        pairs[79]^=0x01;
        vm.expectRevert(R20Roster.MissingPage.selector);
        this.register(pairs,order);
        pairs[79]^=0x01;
        this.register(pairs,order);
        vm.expectRevert(R20Roster.AlreadyInstalled.selector);
        this.register(pairs,order);
    }

    function testBoundaries() external {
        this.boundaries(_fixture("stages"),_fixture("pairs"),_fixture("order"));
    }

    function boundaries(bytes calldata p,bytes calldata pairs,bytes calldata order) external {
        this.stage(p[:5632]);
        vm.expectRevert(R20Roster.AlreadyInstalled.selector);
        this.stage(p[:5632]);
        vm.expectRevert(R20Roster.WrongRoster.selector);
        this.stage(p[:5633]);
        vm.expectRevert(R20Roster.WrongRoster.selector);
        this.stage(bytes.concat(p[176:352],p[:176]));
        vm.expectRevert(R20Roster.WrongRoster.selector);
        this.register(bytes.concat(pairs[:2560],pairs[:2560]),order[:128]);
    }

    function testTiedAccountsAndEncoding() external {
        this.tied(_fixture("stages"));
    }

    function tied(bytes calldata payload) external {
        // Two existing keys under one test account, only in the inert cache.
        bytes memory data=bytes.concat(payload[:224],payload[48:80],payload[256:352]);
        bytes memory pairs=bytes.concat(payload[:80],payload[176:224],payload[48:80]);
        data[1]^=0x01;
        vm.expectRevert(CheckpointBls.InvalidPoint.selector);
        this.stage(data);
        data[1]^=0x01;
        this.stage(data);
        vm.expectRevert(R20Roster.WrongRoster.selector);
        this.register(pairs,hex"00010000");
        this.register(pairs,hex"00000001");
        require(day.root==0 && day.count==0);
    }

    function testShortFinalPage() external {
        this.odd(_fixture("stages"),_fixture("pairs"),_fixture("odd-order"),_fixture("weights"));
    }

    function odd(bytes calldata p,bytes calldata pairs,bytes calldata order,bytes calldata weights) external {
        this.stage(p[:5632]);
        this.stage(p[5632:5808]);
        this.register(pairs[:2640],order);
        other.install(20746,ODD_ROOT,keccak256(pairs[:2640]),weights[:297],book);
        other.prepare(weights[:297]);
        require(other.count==33 && keccak256(other.loadRows())==keccak256(weights[:297]));
    }

    function isolated(bytes calldata input) external {
        other.store(input);
        other.prepare(input);
        bytes memory checked=other.loadRows();
        require(keccak256(checked)==keccak256(input));
        require(R20Roster.weightAt(checked,1023)==type(uint64).max);
        require(R20Roster.activeAt(checked,1023)==0);
    }

    function testWeightWidths() external {
        bytes memory data=bytes.concat(new bytes(9*1023),bytes8(type(uint64).max),hex"01");
        vm.expectRevert(R20Roster.WrongRoster.selector);
        this.isolated(bytes.concat(data,new bytes(9)));
        this.isolated(data);
        vm.expectRevert(R20Roster.WrongRoster.selector);
        this.checkEmpty();
    }
}
