// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {FinalizedState, IStateBridge} from "../../test/r19/state/IStateBridge.sol";

interface IPairArchive is IStateBridge {
    function authorized(uint32 day) external view returns (bytes32);
    function table(uint32 day) external view returns (bytes32, bytes32, uint32, uint64, uint64, uint64);
    function reuse(bytes calldata plan, bytes calldata roster, bytes calldata rows) external;
}

/// Optional single-transaction transport, independent of payments.
/// All decisions about the table, votes and accepted state stay in the
/// original verifier. The wrapper cannot register an arbitrary root.
contract PairDelivery {
    error WrongOrigin();
    error Stale();
    error WrongDestination();

    IPairArchive public immutable archive;
    bytes32 public immutable runtime;
    bytes32 public immutable bootstrap;

    struct Request {
        bytes32 previous;
        bytes32 selected;
        uint32 day;
        bytes plan;
        bytes roster;
        bytes weights;
        bytes link;
    }

    constructor(IPairArchive source, bytes32 expectedCode, bytes32 expectedStart) {
        archive = source;
        runtime = expectedCode;
        bootstrap = expectedStart;
        _check();
    }

    function _check() private view {
        if (
            block.chainid != 31337 || address(archive).code.length == 0 || address(archive).codehash != runtime
                || bootstrap == 0 || archive.bootstrap() != bootstrap
        ) revert WrongOrigin();
    }

    function deliver(Request calldata q) external returns (FinalizedState memory result) {
        _check();
        if (q.previous == 0 || q.selected == 0 || archive.latest().blockRoot != q.previous) revert Stale();
        bytes32 expected = archive.authorized(q.day);
        if (expected == 0) revert WrongDestination();
        (bytes32 present,,,,,) = archive.table(q.day);
        // A concurrent installation is usable only when the archive has
        // already validated the authorized table. No caller can replace it.
        if (present == 0) {
            archive.reuse(q.plan, q.roster, q.weights);
        } else if (present != expected) {
            revert WrongDestination();
        }
        result = archive.advance(q.link);
        if (
            result.verifierVersion != 24 || result.blockRoot != q.selected || result.rosterRoot != expected
                || result.nativeTimeMs / 86400000 != q.day || archive.latest().blockRoot != q.selected
        ) revert WrongDestination();
    }
}
