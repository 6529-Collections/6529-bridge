// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IR20Roots} from "../r20_weights/IR20Roots.sol";
import {R20Weights} from "../r20_weights/R20Weights.sol";

interface IPairPlan {
    function bootstrap() external view returns (bytes32);
    function schema() external view returns (bytes4);
    function pairRoots(uint32 day) external view returns (bytes32 previous, bytes32 current);
    function pairTable(uint32 day)
        external
        view
        returns (bytes32 identitiesHash, bytes32 weightsHash, uint32 count, uint64 w, uint64 x, uint64 f);
}

/// Must return only an independently validated full list in native key order.
interface IIdentityBook {
    function bootstrap() external view returns (bytes32);
    function identities(uint32 day) external view returns (bytes32 rosterRoot, bytes32 identitiesHash, uint32 count);
}

/// Private internal adapter, created once by the consumer. The inherited opener
/// uses this interface only for digest equality, count and weight decoding.
contract PairSource is IR20Roots {
    error WrongPlan();
    IPairPlan private immutable plan;
    bytes32 private immutable code;
    bytes32 public immutable bootstrap;

    constructor(IPairPlan p, bytes32 pin, bytes32 expected) {
        plan = p;
        code = expected;
        bootstrap = pin;
        _check();
    }

    function _check() private view {
        if (
            block.chainid != 31337 || address(plan).code.length == 0 || address(plan).codehash != code || bootstrap == 0
                || plan.bootstrap() != bootstrap || plan.schema() != 0x0c290002
        ) revert WrongPlan();
    }

    function table(uint32 day) external view returns (bytes32, bytes32, uint32, uint64, uint64, uint64) {
        _check();
        return plan.pairTable(day);
    }
}

abstract contract PairBase is R20Weights {
    constructor(PairSource internalSource, bytes32 pin)
        R20Weights(internalSource, pin, address(internalSource).codehash)
    {}
}

/// Same-pair reweighting. Pin the deployed consumer and its two immutable
/// dependencies separately. There is no submitter-provided source or order.
contract PairWeights is PairBase {
    IPairPlan public immutable plan;
    IIdentityBook public immutable book;
    bytes32 public immutable bookCode;
    mapping(uint32 day => bool) public fresh;

    constructor(IPairPlan p, bytes32 pin, bytes32 planCode, IIdentityBook b, bytes32 verifiedBook)
        PairBase(new PairSource(p, pin, planCode), pin)
    {
        plan = p;
        book = b;
        bookCode = verifiedBook;
        _checkBook();
    }

    function _checkBook() private view {
        if (address(book).code.length == 0 || address(book).codehash != bookCode || book.bootstrap() != bootstrap) {
            revert Unauthenticated();
        }
    }

    /// A previously opened table is reusable across subsequent days.
    function identities(uint32 day) external view returns (bytes32 root, bytes32 digest, uint32 count) {
        (count,,,) = this.totals(day);
        (digest,,,,,) = source.table(day);
        (, root) = plan.pairRoots(day);
        if (root == 0 || digest == 0) revert Unavailable();
    }

    function _prior(uint32 day) internal view override returns (bytes32 digest, uint32 count) {
        (bytes32 prior, bytes32 current) = plan.pairRoots(day + 1);
        if (prior == 0 || current == 0) revert Unavailable();
        bytes32 root;
        if (fresh[day + 1]) {
            _checkBook();
            (root, digest, count) = book.identities(day + 1);
            if (root != current) revert DifferentKeys();
        } else {
            try this.totals(day) returns (uint32 n, uint64, uint64, uint64) {
                count = n;
                (digest,,,,,) = source.table(day);
                (, root) = plan.pairRoots(day);
            } catch {
                _checkBook();
                (root, digest, count) = book.identities(day);
            }
            if (root != prior) revert DifferentKeys();
        }
    }

    /// A key or account change requires an independently opened current list.
    /// Both the flag and the weight pages roll back together on any failure.
    function openFresh(uint32 day, bytes calldata rows) external {
        fresh[day] = true;
        this.open(day, rows);
    }
}
