"""Exact-width transforms of the content-addressed V27 roster and V26 proof code."""

from research.long_link.build import replace
from research.r20_fast64.build import portion
from research.r20_small64 import build as pages

ORDER = """    // Stable bottom-up merge. Installation has already checked strict key-ID order.
    function byAccount(Entry[] calldata entries) private pure returns (uint256[8] memory packed) {
        uint256 n = entries.length;
        uint256[] memory a = new uint256[](n);
        uint256[] memory b = new uint256[](n);
        bytes32[] memory owners = new bytes32[](n);
        for (uint256 i; i < n; ++i) {
            a[i] = i;
            owners[i] = entries[i].account;
        }
        for (uint256 width = 1; width < n; width <<= 1) {
            for (uint256 lo; lo < n; lo += width * 2) {
                uint256 mid = lo + width;
                if (mid > n) mid = n;
                uint256 hi = mid + width;
                if (hi > n) hi = n;
                uint256 left = lo;
                uint256 right = mid;
                for (uint256 k = lo; k < hi; ++k) {
                    bool takeLeft = right == hi || (left < mid && owners[a[left]] <= owners[a[right]]);
                    b[k] = takeLeft ? a[left++] : a[right++];
                }
            }
            (a,b)=(b,a);
        }
        for (uint256 j; j < n; ++j) packed[j>>5] |= a[j] << (8*(j&31));
    }

"""


def replacements(s, pairs):
    for a, b in pairs:
        s = replace(s, a, b)
    return s


def roster(s):
    s = pages.roster(s)
    s = portion(s, "    // Stable insertion sort", "    /// Native EpochDraw", ORDER)
    s = replacements(
        s,
        [
            ("MAX_KEYS = 64;", "MAX_KEYS = 256;"),
            ("address[2] pages;", "address[8] pages;"),
            ("uint256[2] accountOrder;", "uint256[8] accountOrder;"),
            ("bytes[2] memory content;", "bytes[8] memory content;"),
            ("i < 2 && i*32", "i < 8 && i*32"),
            (
                "bytes memory order = new bytes(0);",
                "bytes memory order = new bytes(n * 80);",
            ),
            ("order = bytes.concat(order,e.pubkey,e.account);", ""),
            (
                "content[page] = bytes.concat(content[page],e.keyId,e.account,point);",
                """if (i%32 == 0) content[page] = new bytes((n-i>=32 ? 32 : n-i)*192);
            // Point validation above requires exactly 48 compressed bytes.
            // Hash compressed key || account, then verify ID || account || padded point pages.
            bytes calldata compressed=e.pubkey;
            bytes memory target=content[page];
            bytes32 account=e.account;
            bytes32 keyId=e.keyId;
            assembly ("memory-safe") {
                let pair := add(add(order,32),mul(80,i))
                calldatacopy(pair,compressed.offset,48)
                mstore(add(pair,48),account)
                let row := add(add(target,32),mul(192,and(i,31)))
                mstore(row,keyId)
                mstore(add(row,32),account)
                mcopy(add(row,64),add(point,32),128)
            }""",
            ),
            ("uint32[] memory perm)", "bytes memory perm)"),
            ("indices, uint32[] memory)", "indices, bytes memory)"),
            ("perm = new uint32[](n);", "perm = new bytes(n);"),
            ("perm[i] = i;", "perm[i] = bytes1(uint8(i));"),
            ("indices[i - start] = perm[i];", "indices[i - start] = uint8(perm[i]);"),
            (
                "for (uint256 i; i<d.weights.length; i++) if(idAt(d,i)==id) return keyAt(d,i);",
                """uint256 lo;
        uint256 hi=d.weights.length;
        while(lo<hi) {
            uint256 i=(lo+hi)>>1;
            bytes32 v = idAt(d,i);
            if(v==id) return keyAt(d,i);
            if(v<id) lo=i+1;
            else hi=i;
        }""",
            ),
        ],
    )
    return s


def proofs(s):
    return replacements(
        s,
        [
            ("uint64 seen;", "uint256 seen;"),
            ("uint64[4] prior;", "uint256[4] prior;"),
            ("uint64 bits,", "uint256 bits,"),
            ("v.length > 16", "v.length > 40"),
            (
                "Range 9..16 above limits size to 1..8.",
                "Range 9..40 above limits size to 1..32.",
            ),
            ("bits |= uint64(", "bits |= uint256("),
        ],
    )


def kernel(s, pin):
    return replacements(
        pages.make(s, pin),
        [
            ("            27\n", "            28\n"),
            ("uint64 seen;", "uint256 seen;"),
            ("uint64 bits = b.prior[i];", "uint256 bits = b.prior[i];"),
            ("uint64 included =", "uint256 included ="),
            ("uint64 bit = uint64(1) << i;", "uint256 bit = uint256(1) << i;"),
            ("uint32[] previousOrder;", "bytes previousOrder;"),
            ("uint32[] currentOrder;", "bytes currentOrder;"),
            ("uint32[] memory ordered)", "bytes memory ordered)"),
        ],
    )


def permit(s):
    return replacements(
        s,
        [
            ("e.verifierVersion != 26", "e.verifierVersion != 28"),
            ("count > 64", "count > 256"),
        ],
    )
