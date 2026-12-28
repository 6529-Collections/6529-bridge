// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {TrialHistory as H} from "./TrialHistory.sol";

interface HistoryVm {
    function expectRevert(bytes4 reason) external;
}

contract TrialHistoryTest {
    HistoryVm private constant vm = HistoryVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant PREFIX = 0x34d4d7a3fa537f0a2a850f9a7b8edbf708357b2c3e78c7bf5baa650c2b492c22;
    bytes32 private constant PARENT = 0x78be6d34d74cedf7b16f181d9789a8663aed39818f4121aed61c2c31b453ae45;

    function _peaks() private pure returns (bytes32[] memory peaks) {
        peaks = new bytes32[](6);
        peaks[0] = 0x966dab86ea8a47c8299ea8893093837d5f451aa5942985f0dec6d08b0750df33;
        peaks[1] = 0x19dfd0cbf075ceb6c85b4d1345603e780b1cc8f3b8db5e73d29684c9a1d261a8;
        peaks[2] = 0xa33b0e11e3b96d388eb0be8997cba7a79e28cdfe2351c21d41853046acfab2d7;
        peaks[3] = 0x90c5f148711408bb032b54c6c8f0c4e8faa2fa601312edcbb3f371da9e90821f;
        peaks[4] = 0x8522f8c697eb066c39c012f78fbba01cdc402eec66f0ecbab0e788e8917107d7;
        peaks[5] = 0xab0f61974de21a434ed546a8b4572583fb43723968c3d7227ef9f7f0983f01ec;
    }

    function _first() private pure returns (bytes memory) {
        return hex"0000000000000120000001a15bc1f40000000000000000240000510b0000000278be6d34d74cedf7b16f181d9789a866"
            hex"3aed39818f4121aed61c2c31b453ae453386245357c8e7b1c1e9ebc6b1d73095fbfada850394b04bf75323f4dbbb698f"
            hex"2cdb9d4cee17990b11bce55a049bc857c9cf6a50cabf55cb8b36b97beacf12ee";
    }

    function open(bytes32 expected, bytes32[] memory peaks) external pure {
        H.open(287, expected, peaks);
    }

    function append(bytes32 parent, bytes memory context) external pure returns (bytes32) {
        H.Frontier memory f = H.open(287, PREFIX, _peaks());
        return H.append(f, parent, context);
    }

    function testCutoverAndResume() external pure {
        bytes32[] memory initial = _peaks();
        require(
            sha256(abi.encode(uint64(287), PREFIX, initial))
                == 0x4226c82a8380b75f8ab46c1ff4a4695a81560330f93924a9005ea870c187564f
        );
        H.Frontier memory f = H.open(287, PREFIX, initial);
        bytes32 afterFirst = H.append(f, PARENT, _first());
        require(afterFirst == 0x0645de42503d628a8681117b8888dccad13ab5771d19dc9678ec13c2a5b5bbb9);
        require(f.height == 288 && H.root(f) == afterFirst);
        for (uint256 i; i < 5; ++i) {
            require(f.peaks[i] == 0);
        }
        bytes32[] memory next = new bytes32[](2);
        next[0] = f.peaks[8];
        next[1] = f.peaks[5];
        H.Frontier memory resumed = H.open(288, afterFirst, next);
        bytes memory second = hex"0000000000000121000001a15bc687e000000000000000240000510b00000002c9a824f7be2800f6511a5d7559c7bcc4"
            hex"6cc46c86c9b5886e19f8fd4239a89eeec5ee18d3553aa8ec5872ae5c8c9cdc2865325a528e55605d9619afed4c68bde0"
            hex"f4d64be7576abb506bd3b70c985ee4842f6582aa6db94f6b581db8d74991b4e2";
        require(
            H.append(resumed, 0xc9a824f7be2800f6511a5d7559c7bcc46cc46c86c9b5886e19f8fd4239a89eee, second)
                == 0xfad2a41683b4fca11f0ccb3218b552ff0bc22c2d162a815af8cc45adaa3fa97c
        );
    }

    function testRefuseDifferentFrontier() external {
        bytes32[] memory peaks = _peaks();
        vm.expectRevert(H.BadFrontier.selector);
        this.open(bytes32(0), peaks);
        (peaks[0], peaks[5]) = (peaks[5], peaks[0]);
        vm.expectRevert(H.BadFrontier.selector);
        this.open(PREFIX, peaks);
        vm.expectRevert(H.BadFrontier.selector);
        this.open(PREFIX, new bytes32[](5));
        vm.expectRevert(H.BadFrontier.selector);
        this.open(PREFIX, new bytes32[](7));
    }

    function testCheckContextAndHashMix() external {
        bytes memory context = _first();
        vm.expectRevert(H.BadContext.selector);
        this.append(PARENT, bytes.concat(context, hex"00"));
        vm.expectRevert(H.BadContext.selector);
        this.append(bytes32(uint256(1)), context);
        uint256[6] memory offsets = [uint256(7), 15, 23, 27, 31, 32];
        for (uint256 i; i < offsets.length; ++i) {
            context[offsets[i]] ^= 0x01;
            vm.expectRevert(H.BadContext.selector);
            this.append(PARENT, context);
            context[offsets[i]] ^= 0x01;
        }
        // The caller authenticates the proposer and mix. Their exact bytes
        // must still affect the history commitment.
        bytes32 expected = this.append(PARENT, context);
        context[64] ^= 0x01;
        require(this.append(PARENT, context) != expected);
        context[64] ^= 0x01;
        context[127] ^= 0x01;
        require(this.append(PARENT, context) != expected);
    }

    function replay(bytes calldata tail) external pure {
        H.Frontier memory f = H.open(287, PREFIX, _peaks());
        bytes32[41] memory roots;
        require(tail.length == 41 * 96);
        for (uint64 i; i < 41; ++i) {
            uint64 height = 288 + i;
            uint256 pos = 96 * i;
            bytes memory context = abi.encodePacked(
                height, uint64(1792540800000 + 300000 * i), height / 8, uint32(20747), uint32(2), tail[pos:pos + 96]
            );
            roots[i] = H.append(f, bytes32(tail[pos:]), context);
        }
        // keccak256 of the 41 consecutive native history hashes.
        require(keccak256(abi.encode(roots)) == 0xf10c5f0b37b1a9859b51a168591c9b668b6fc09756f37e796b51769ef82e65f0);
        require(f.height == 328 && H.root(f) == 0x33f02b948266c4b3a61fbb6fa9a854d9e8ac2e30ec5f0d736d0f3a3acf8a2439);
    }

    function testEveryNativeTrialHistoryCommitment() external view {
        // Trial 01 BlockContext bytes [32,128) for heights 288..328.
        // The prefix fixture and suffix are independently checked by shs_frontier.py.
        this.replay(
            hex"78be6d34d74cedf7b16f181d9789a8663aed39818f4121aed61c2c31b453ae453386245357c8e7b1c1e9ebc6b1d73095"
            hex"fbfada850394b04bf75323f4dbbb698f2cdb9d4cee17990b11bce55a049bc857c9cf6a50cabf55cb8b36b97beacf12ee"
            hex"c9a824f7be2800f6511a5d7559c7bcc46cc46c86c9b5886e19f8fd4239a89eeec5ee18d3553aa8ec5872ae5c8c9cdc28"
            hex"65325a528e55605d9619afed4c68bde0f4d64be7576abb506bd3b70c985ee4842f6582aa6db94f6b581db8d74991b4e2"
            hex"529445d5cc5db6865d23fb2dd5e1102ab72bf304d7efd3069e4c06a515ac0bf9c5ee18d3553aa8ec5872ae5c8c9cdc28"
            hex"65325a528e55605d9619afed4c68bde0c931f9d32d7ea3308d6025125a24a3ebd7d5160d8c30ee25c1036699736bc731"
            hex"ceb87f0b0edf6e1c097ca35619c81b534de5e1b72749ef9cb853848b9ffc1fa6c5ee18d3553aa8ec5872ae5c8c9cdc28"
            hex"65325a528e55605d9619afed4c68bde0624f52e660c2be4b7d31206e45c2c6e9e745d9be3c4aa6e07e866474113983f3"
            hex"a87b27881bf03d95142453a8a52ae643ce81fb1658a3ba5859627dc8ca2fb8953386245357c8e7b1c1e9ebc6b1d73095"
            hex"fbfada850394b04bf75323f4dbbb698f934603079e259f882b53d22262626c44e685e0e7c8664c2b1f7162a0e9136112"
            hex"ca1a0d21b829edb9deb8aac06bcdbe42af314cecbadbf9797af82049827faf3ec5ee18d3553aa8ec5872ae5c8c9cdc28"
            hex"65325a528e55605d9619afed4c68bde021f676f854a9fa63e313557d782f60d06a9a7ca59f26ec18f323b626a245b043"
            hex"b3505817c9657d11b3c1370ae05cf4b4138e958235ff442b5b9d65d38f6b0b2cec76f613de8e7fe7c37ef3c659902a75"
            hex"62db556e9b2790d87304d8417dc0015df9d1de3f983ab3925de4ff6e5c2b84f4305780ffb8b1625876edd571d4def6df"
            hex"c04b7041e056dc1ac994a8bdc9b2ecbc623a2c710148b69e60fa641894f9d2a2ec76f613de8e7fe7c37ef3c659902a75"
            hex"62db556e9b2790d87304d8417dc0015d019dabf4eaf68588d51b6e8d6b992517eb36bac55f3e8db115a35b377f22a454"
            hex"67d3b9b59ad5bdd34dd32fa1ad424ff98da2a9156aacb1ea9e624d346752ba3fc5ee18d3553aa8ec5872ae5c8c9cdc28"
            hex"65325a528e55605d9619afed4c68bde0e4634fe199ae3efa8226e8fb9b3bfe9be73fe295337afa6b2f8fb3a79d754763"
            hex"8f4a289efc906b57c289f57b8f98c0ddc71354c77a955c1415186a00d080c6d0c5ee18d3553aa8ec5872ae5c8c9cdc28"
            hex"65325a528e55605d9619afed4c68bde0b7d4ea8035aa2c5fbf606bc8063e2e2b2aeb888d1b4db27a219ec8ea35ee9004"
            hex"570d5f9a085851aea53f231d5b89eb3cfdad4f7f906886ebed9fea83750e9d07ccc2b1d7d7f789765adaf28d7b05e9d3"
            hex"f75d8f4641a7021b9162549126f2b0593a4fe412ec4025d5f6105e4673df927017304ba7408428631c1b02f32c8ce2b6"
            hex"623d5d1c994dcee0c99442c50dbccb9a80562b28ff9ae800cad846fd00a03c273122d19ab8584424bd9411d16e8eac82"
            hex"5d9e3152c22f0d1fc94262a5573c4d114f8e37b2b368dca72060c047d3909b4bdacf9e8b60fb712eb65b9f6ff8a24ff0"
            hex"2b98143a432937506890461f371a28c98aeff554788a3800852cc8b440cbc3f5ec76f613de8e7fe7c37ef3c659902a75"
            hex"62db556e9b2790d87304d8417dc0015db3e168183f7860609b2acba368339918aa0430fe081dc2fa77bec82c40fc9036"
            hex"2f5591169c50a62e2a365db78017435df665a8cb522c7da7df2d3c182e65d79c3122d19ab8584424bd9411d16e8eac82"
            hex"5d9e3152c22f0d1fc94262a5573c4d1110bdea9adc5cb3698d21dac69560ee49c07a72b40789cc6cbe9f999fdf0586a7"
            hex"c1c39fde6ca7f912e91f7e986d267240bb8914f53d7700d59d742d5ea8cbaa97c5ee18d3553aa8ec5872ae5c8c9cdc28"
            hex"65325a528e55605d9619afed4c68bde0c19b3afb48d3fa4fe56e1699149283872c2ad375563f9311b480445ce68352f5"
            hex"5e39310075a8fb90ceafa5dd34dff504ca1f35a327d88ccb58041cd930d4e6d63122d19ab8584424bd9411d16e8eac82"
            hex"5d9e3152c22f0d1fc94262a5573c4d114b0440a7905bb0168c83214e8bcf9157a588fde1836c4bbde196a3ce13c8b92e"
            hex"e195e2a4a03c47d9795043401e0c2ba32621c80c9a53965672cf6363e0ca188d5ecef1df3ba516f6c487c006c11c530c"
            hex"803e0bdd979339b9d258e4f682cf320670da53f6a287141fa32fd94b9396337774940525085d3ce92b8d9d530a8ac868"
            hex"499e02a7208ed3402f87e42f4703d39e2b329bfadceee76cafa75a43f8cb2d94c5ee18d3553aa8ec5872ae5c8c9cdc28"
            hex"65325a528e55605d9619afed4c68bde0d17d2d7119626a4edbd3572dc4fa3f826d7180a1088da93061ef9a5b86bb1869"
            hex"a0c4782784f8f1a0d7000ea10d61b7afe92833da80a7ce046768220532d08b4eec76f613de8e7fe7c37ef3c659902a75"
            hex"62db556e9b2790d87304d8417dc0015d6705c72d8a414c1d00960d397e812df763b7a8cff084e4fb59fbbd214e20b8b6"
            hex"da7a4c89e2e23ec808c561df8999ee2daa1d8b9bf4c528144d8308f80b90a52b3122d19ab8584424bd9411d16e8eac82"
            hex"5d9e3152c22f0d1fc94262a5573c4d111ce00f55379a7778eff9f4eb59a0ce7a5925787ef988a2ef6e6f1d576ab06181"
            hex"1050d56286069e5dcdc570e56a451ae329e9db7b0aa47a0dcc27158e11caa387ec76f613de8e7fe7c37ef3c659902a75"
            hex"62db556e9b2790d87304d8417dc0015d936127cb5b2fdece79bca6839ae6d74ff40e43a3c12024c474f2cc06fa861c64"
            hex"b254ea9768738b5ab95b4732f315174ee9c2f14064d4496724bba6edb92149c8c5ee18d3553aa8ec5872ae5c8c9cdc28"
            hex"65325a528e55605d9619afed4c68bde090c9501330df0b4050ba88db0b64e562b50c813c9933ab0cf01fcf592f5b5269"
            hex"387d5b9c3bee8d8c099cac06f9d3cb96b45fb9790491c30e788de45565304f925ecef1df3ba516f6c487c006c11c530c"
            hex"803e0bdd979339b9d258e4f682cf3206129aaa6c48b84203b526fc719f32acaa1d3d52d67f668996c9163c6f71224b76"
            hex"d2ac802c9b0b72212fa908663d77b0dad6060e2c27165ba0119252659e924c5aec76f613de8e7fe7c37ef3c659902a75"
            hex"62db556e9b2790d87304d8417dc0015ddd747be61ab2f809740cbe9ce19ab2a2fe6d904dbc3bb087d2159288e8b23cc5"
            hex"430ae68b453c9658f2d584f485665075ee23abac46a9f43744182d8a1c15605dccc2b1d7d7f789765adaf28d7b05e9d3"
            hex"f75d8f4641a7021b9162549126f2b059ced39064faabf901984a4c7dabb81906144b0759d5f001a662ef71f979ad0e11"
            hex"ceaaa0ede21c5ee9c58343b997506525c5b8223c3e34f4be073c98c36e7c9156ccc2b1d7d7f789765adaf28d7b05e9d3"
            hex"f75d8f4641a7021b9162549126f2b059fdace76e89b93ca3ff07bc000e10f1cb632be5ec480ba182adb582b90282b651"
            hex"a69bdb79dec9b0ecd920e80fb0e906aece9bccbc05fae93532a2bdbddfffc7843386245357c8e7b1c1e9ebc6b1d73095"
            hex"fbfada850394b04bf75323f4dbbb698f43c53ed4ade0f6cdca6c83c9e0f4b5fbef233c9b6929c770cc68a9d06cb0ed43"
            hex"ea0074eb1412e34b1672b84e07c213984d62edebec5a50eeec96674d271233e3ccc2b1d7d7f789765adaf28d7b05e9d3"
            hex"f75d8f4641a7021b9162549126f2b0592184ba33be82f4504b31acbbae937e927f43ea3d7b7a3ea91597179b5bb30a71"
            hex"d06cfcba2c2cff21cde99478f852d91c4f29933f4167f36b68bc9cdf7e424cc03386245357c8e7b1c1e9ebc6b1d73095"
            hex"fbfada850394b04bf75323f4dbbb698f2a5ab2bc4d327e7427c37e762914caf43682613bc6f15b8e2afe574ad8d18cc1"
            hex"4178bc89e65d2ad558ed85ee997c0399b852c8b0af246966074ba9a32c26c8ddc5ee18d3553aa8ec5872ae5c8c9cdc28"
            hex"65325a528e55605d9619afed4c68bde07e3ae467149db90104cf2e681f936b1208eef80cc60d238e6b000f9674f74622"
            hex"36c50d648332d11cc92222d6640cc15e8bb86950cc64b05fca486bead39f8c4c3122d19ab8584424bd9411d16e8eac82"
            hex"5d9e3152c22f0d1fc94262a5573c4d1101afee81e47dddd95a2a7276e127698ea76fc3c347ea70ee270a53d016e9a77e"
            hex"186b2044db64371ac092eb4767bafb37df4a48c4b125dbec9d209409a6076714ec76f613de8e7fe7c37ef3c659902a75"
            hex"62db556e9b2790d87304d8417dc0015d2d9b3483db947941546b5bcff318bb073a0f6f1585b46c44023b139ba39b34ca"
            hex"9d7051fe912b88b7047d283bfe7a562710a6aa802dc477abae55c5ec1e9da5943386245357c8e7b1c1e9ebc6b1d73095"
            hex"fbfada850394b04bf75323f4dbbb698f85d3c51b45f7f63cb70350c08fa9633b75d61d9bacaf3f9276c97ffba70e0a4c"
            hex"368856dcb1aaf5bed1740697a9b92b7c75b52556b769a4d03137e732261817c7ec76f613de8e7fe7c37ef3c659902a75"
            hex"62db556e9b2790d87304d8417dc0015ddfa7d1a7cc01d395beadc6301e683122344d5234e1b480a9332182021ef25c65"
            hex"0f9f76dfd51bc8810becf9769631cd405db760c86239b62b2a8ec8f5b764215dccc2b1d7d7f789765adaf28d7b05e9d3"
            hex"f75d8f4641a7021b9162549126f2b05906eded802768c6021a48ab04d817a2c3134203bb68115996e207d323eb2b3f68"
            hex"ff433ba05c3bafd6c1015651c3cee9b1e8e01682cd89c78156f50fd31a346c47ec76f613de8e7fe7c37ef3c659902a75"
            hex"62db556e9b2790d87304d8417dc0015d3920bb148b78663a6b94acd47800b3847a4f699218c3c9f0205e62d2eddc3a63"
            hex"0db4176f4710c8e1160a9ca266f8214e2176a1505795a7878023954123c61ede5ecef1df3ba516f6c487c006c11c530c"
            hex"803e0bdd979339b9d258e4f682cf320625262b643d436bc23334856c3d38ce804a5080df1e4d73d44fac9d3840322a50"
            hex"e5a8617cd139e063b061291499d8dd74757500c1edcf9e6667a56e4d3a76b69f3122d19ab8584424bd9411d16e8eac82"
            hex"5d9e3152c22f0d1fc94262a5573c4d11166353c3dccb81f4bf98d368949a4318806839dcdad3c67ba8ae7fb7a5307a3b"
            hex"c166bebc2f590e10071080dee4a20a455748cd12ec93856af3b5958e5383bf9d3386245357c8e7b1c1e9ebc6b1d73095"
            hex"fbfada850394b04bf75323f4dbbb698f5417ee5f1fc11125c72c7cd13d76e0072cc63712e12b9df6cdd93feaaf5c1e48"
            hex"fc418fd9c25f1961da85a29c35a59c4c0bbea66efff51d2f34515854ed9d6dcf5ecef1df3ba516f6c487c006c11c530c"
            hex"803e0bdd979339b9d258e4f682cf32064417723e3af5bd3ca675710dfd0f8490d1656280fcae5adc06869b6e82be844d"
            hex"cec4c44f26083b85ab3b7c393504deb6a6766bbe8755efa59a6c1ae4c1ca0b4fec76f613de8e7fe7c37ef3c659902a75"
            hex"62db556e9b2790d87304d8417dc0015dd4049f986b008a1bfe056f65e7c6e9676b9cf42f85a44a220f5837d8855a63ee"
        );
    }
}
