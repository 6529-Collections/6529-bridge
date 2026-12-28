"""V29 table transforms over the generated packed V28 sources."""

from pathlib import Path

from research.long_link.build import replace
from research.r20_fast64.build import portion
from research.r20_small64.build import ADDRESSES

HERE = Path(__file__).resolve().parent
REGISTRY = ADDRESSES["R20Medium"]  # nonce ten, after Checks and before the V29 host


def include(name):
    return (HERE / (name + ".sol.inc")).read_text(encoding="utf-8") + "\n"


def roster(s):
    s = replace(s, "MAX_KEYS = 256;", "MAX_KEYS = 1024;")
    s = portion(s, "    struct Day {", "        // LT-sum", """
    struct Day {
        bytes32 root;
        uint64 w;
        uint64 x;
        uint64 f;
        uint16 count;
        uint32 borrowedDay;
        bytes32 pairs;
        address directory;
        bytes32 rowsHash;
    }
""" + include("Identity") + include("Daily"))
    s = replace(s, "day, entries.length, hashes[0]", "day, uint256(d.count), hashes[0]")
    s = portion(s, "        for (uint256 i; i < 8 && i*32", "    /// Native EpochDraw", """
        d.root = trustedRoot;
    }

""")
    s = portion(s, "    error MissingPage();\n    function column(", "    function keyOf(", "")
    s = portion(s, "    function store(Day storage d, bytes memory", "    function rowAt(", "")
    s = replace(s, "contract WeightPage {", "contract DataPage {")
    s = replace(s, "        uint256 order;\n", "")
    s = portion(s, "            if (rosterSlot && (j & 31)", "            if (mask & (1 << i) == 0)", """
            uint256 i = rosterSlot ? orderAt(d,j) : j;
""")
    return s


def permit(s):
    s = replace(s, "e.verifierVersion != 28", "e.verifierVersion != 29")
    return replace(s, "count > 256", "count > 1024")


def kernel(s):
    # The caller replaces the V28 HOST constant before this transform and
    # binds the full ordered list of runtime hashes after adding Registry.
    s = replace(s, "    mapping(bytes32=>address) internal staged;", """
    R20Roster.Book internal book;
    address internal constant REGISTRY = """ + REGISTRY + """;
    event Installed(uint32 indexed day, bytes32 indexed roster, bytes32 indexed pairs, bytes32 weights);
""")
    s = replace(s, "        d.accountOrder = p.accountOrder;", "        d.directory = p.directory;")
    s = portion(s, "    function install(uint32 day, R20Roster.Entry[] calldata entries) external inHost", "contract Sign is Format", """
    function install(uint32 day, bytes32 pairs, bytes calldata rows) external inHost {
        R20Roster.Day storage d = rosters[day];
        bytes32 trusted = authorized[day];
        if (trusted == 0 || d.root != 0) revert BadRoster();
        d.install(day, trusted, pairs, rows, book);
        emit Installed(day, trusted, pairs, d.rowsHash);
    }
}

contract Registry is Format {
    constructor() {}

    function stage(bytes calldata payload) external inHost returns(address) {
        return R20Roster.stage(book,payload);
    }
    function register(bytes calldata pairs, bytes calldata order) external inHost returns(address) {
        return R20Roster.register(book,pairs,order);
    }
}
""")
    s = portion(s, "        if (d.root == 0) _tables(abi.encodeCall(Tables.ensure,", "        if (d.root != e.rosterRoot)", """
        if (d.root == 0 || link.current.length != 0 || d.root != authorized[day]) revert BadRoster();
""")
    s = portion(s, "    function install(uint32 day,R20Roster.Entry[] calldata entries) external {", "    function reuse(bytes calldata plan, bytes calldata roster, bytes calldata rows) external {", """
    function install(uint32 day, bytes32 pairs, bytes calldata rows) external {
        _tables(abi.encodeCall(Tables.install,(day,pairs,rows)));
    }

    function weightsHash(uint32 day) external view returns(bytes32) {
        return rosters[day].rowsHash;
    }

    function directory(bytes32 pairs) external view returns(address) {
        return book.directories[pairs];
    }
""")
    i = s.index("    function stage(bytes calldata payload) external returns (address page)")
    return s[:i] + """
    function stage(bytes calldata payload) external returns(address) {
        (bool ok, bytes memory out) = REGISTRY.delegatecall(abi.encodeCall(Registry.stage,(payload)));
        return abi.decode(_result(ok,out),(address));
    }
    function register(bytes calldata pairs, bytes calldata order) external returns(address) {
        (bool ok, bytes memory out) = REGISTRY.delegatecall(abi.encodeCall(Registry.register,(pairs,order)));
        return abi.decode(_result(ok,out),(address));
    }
}
"""
