// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {WalletTdhReader} from "../../../src/r19/WalletTdhReader.sol";
import {DailyFixture} from "./DailySynchronized.t.sol";
import {DailyProof, DailyWallet} from "./DailyWallet.sol";

contract DailyWalletTest is DailyFixture {
    struct WalletFixture {
        address wallet;
        DailyProof.Header[6] headers;
        DailyProof.Opening[6] proofs;
    }

    DailyWallet app;

    function setUp() public override {
        super.setUp();
        app = new DailyWallet(address(reader));
    }

    function walletInputs() private view returns (WalletFixture memory w) {
        (w.wallet, w.headers, w.proofs) = abi.decode(
            vm.readFileBinary("fixtures/r19/daily-wallet.abi"), (address, DailyProof.Header[6], DailyProof.Opening[6])
        );
        require(w.wallet == 0xbbdbf9736Bc3784F5DeA8fa8fFe6363BfECA2127);
    }

    function testSameWalletCrossesTenThousandInBothDirections() public {
        Fixture memory f = inputs();
        WalletFixture memory w = walletInputs();
        uint64[6] memory expected = [uint64(10028), 10560, 8930, 9268, 11011, 11442];
        for (uint256 i; i < 6; ++i) {
            if (i == 3) reader.renew(f.successors, f.renewal);
            accept(f, i);
            WalletTdhReader.Standing memory s = app.atLatest(f.days_[i], w.headers[i], w.wallet, w.proofs[i]);
            require(s.walletTDH == expected[i] && s.identityTDH == s.walletTDH && s.walletCount == 1);
            require((s.walletTDH >= 10000) == (i < 2 || i >= 4));
        }
    }

    function testOnlyTheAcceptedTipOnTheLocalChain() public {
        Fixture memory f = inputs();
        WalletFixture memory w = walletInputs();
        vm.expectRevert(DailyWallet.WrongDay.selector);
        app.atLatest(f.days_[0], w.headers[0], w.wallet, w.proofs[0]);
        accept(f, 0);
        vm.expectRevert(DailyWallet.WrongDay.selector);
        app.atLatest(f.days_[1], w.headers[1], w.wallet, w.proofs[1]);
        accept(f, 1);
        vm.expectRevert(DailyWallet.WrongDay.selector);
        app.atLatest(f.days_[0], w.headers[0], w.wallet, w.proofs[0]);
        vm.chainId(1);
        vm.expectRevert(DailyWallet.WrongFeed.selector);
        app.atLatest(f.days_[1], w.headers[1], w.wallet, w.proofs[1]);
    }

    function testHeaderWalletAndStandingBelongToTheSameDay() public {
        Fixture memory f = inputs();
        WalletFixture memory w = walletInputs();
        accept(f, 0);
        vm.expectRevert(DailyProof.WrongHeader.selector);
        app.atLatest(f.days_[0], w.headers[1], w.wallet, w.proofs[0]);
        vm.expectRevert(DailyProof.WrongWallet.selector);
        app.atLatest(f.days_[0], w.headers[0], address(1), w.proofs[0]);
        vm.expectRevert(DailyProof.WrongWallet.selector);
        app.atLatest(f.days_[0], w.headers[0], w.wallet, w.proofs[1]);
        w.proofs[0].standing.walletTDH++;
        vm.expectRevert(DailyProof.WrongWallet.selector);
        app.atLatest(f.days_[0], w.headers[0], w.wallet, w.proofs[0]);
        w.proofs[0].standing.walletTDH--;
        w.proofs[0].siblings[0] ^= bytes32(uint256(1));
        vm.expectRevert(DailyProof.WrongWallet.selector);
        app.atLatest(f.days_[0], w.headers[0], w.wallet, w.proofs[0]);
    }
}
