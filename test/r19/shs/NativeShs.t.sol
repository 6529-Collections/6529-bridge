// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {TrialXmss} from "../sepolia/SynchronizedStanding.sol";
import {NativeShs} from "./NativeShs.sol";

interface ShsVm {
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function chainId(uint256 chain) external;
    function etch(address account, bytes calldata code) external;
    function expectRevert(bytes4 selector) external;
}

contract NativeShsTest {
    ShsVm private constant VM = ShsVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    uint32 private constant LEAF = 0xa5c37e19;
    bytes32 private constant VECTOR = 0xf6ce9e2a2df357c019dc82e9f0472b277bd712ef4033240d398ecfbbf600bf99;
    NativeShs private shs;
    bytes private key;
    bytes private message;
    bytes private signature;

    function init() private view returns (bytes memory) {
        return VM.readFileBinary("fixtures/r19/lean-xmss/init.bin");
    }

    function setUp() public {
        shs = new NativeShs(init());
        this.loadAnswer(VM.readFileBinary("fixtures/r19/shs/answer.bin"));
    }

    function loadAnswer(bytes calldata answer) external {
        require(msg.sender == address(this) && answer.length == 2344 && keccak256(answer) == VECTOR);
        key = answer[:40];
        message = answer[40:80];
        signature = answer[80:];
    }

    function testPublishedAnswer() public view {
        require(shs.verify(key, message, LEAF, signature));
    }

    function testExpectedLeafMustMatchNativeDuty() public {
        VM.expectRevert(NativeShs.WrongLeaf.selector);
        shs.verify(key, message, LEAF + 1, signature);
        VM.expectRevert(NativeShs.WrongLeaf.selector);
        shs.verify(key, message, 0x197ec3a5, signature);
    }

    function testSignatureMustMatchExpectedKeyAndMessage() public {
        bytes memory other = key;
        other[0] ^= 0x01;
        VM.expectRevert(NativeShs.InvalidSignature.selector);
        shs.verify(other, message, LEAF, signature);
        other = message;
        other[0] ^= 0x01;
        VM.expectRevert(NativeShs.InvalidSignature.selector);
        shs.verify(key, other, LEAF, signature);
    }

    function testFullPathAndExactLengths() public {
        bytes memory other = signature;
        other[other.length - 1] ^= 0x01;
        VM.expectRevert(NativeShs.InvalidSignature.selector);
        shs.verify(key, message, LEAF, other);
        VM.expectRevert(NativeShs.WrongEncoding.selector);
        shs.verify(new bytes(39), message, LEAF, signature);
        VM.expectRevert(NativeShs.WrongEncoding.selector);
        shs.verify(key, new bytes(32), LEAF, signature);
        VM.expectRevert(NativeShs.WrongEncoding.selector);
        shs.verify(key, message, LEAF, new bytes(2263));
        VM.expectRevert(NativeShs.WrongEncoding.selector);
        shs.verify(key, message, LEAF, bytes.concat(signature, hex"00"));
    }

    function testWrongCreationCode() public {
        bytes memory creation = init();
        creation[0] ^= 0x01;
        VM.expectRevert(TrialXmss.WrongVerifier.selector);
        new NativeShs(creation);
        bytes memory draft = VM.readFileBinary("fixtures/r19/lean-xmss/eip8483.bin");
        VM.expectRevert(TrialXmss.WrongVerifier.selector);
        new NativeShs(draft);
    }

    function testWrongRuntime() public {
        VM.etch(address(shs.verifier()), hex"00");
        VM.expectRevert(TrialXmss.WrongVerifier.selector);
        shs.verify(key, message, LEAF, signature);
    }

    function testOnlyLocalChain() public {
        bytes memory creation = init();
        VM.chainId(1);
        VM.expectRevert(TrialXmss.WrongVerifier.selector);
        new NativeShs(creation);
        VM.expectRevert(TrialXmss.WrongVerifier.selector);
        shs.verify(key, message, LEAF, signature);
    }
}
