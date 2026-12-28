"""The application state stays in NativeRelay. Split pure checking via STATICCALL only."""
from .build import (sources, base, emit, replace, compile_targets, fingerprint, N, NATIVE,
                    WINDOW, HELPERS, OUT, WORK, check, json)

EXTRA = """
import {NativeBody} from "./NativeBody.sol";
import {SigCheck} from "./SigCheck.sol";
import {PriorHistory} from "../../../research/short_prefix/PriorHistory.sol";
"""
IFACE = """
interface IPrefix {
    function slot() external view returns (uint64);
    function height() external view returns (uint64);
    function head() external view returns (bytes32);
    function authorized(uint32) external view returns (bytes32);
    function roster(uint32) external view returns (bytes32, uint256, uint64, uint64, uint64);
    function network() external view returns (bytes32);
    function schedule(uint256) external view returns (bytes32);
    function book() external view returns (SeatBook);
    function verifier() external view returns (NativeEvidence);
    function bodies() external view returns (NativeBody);
    function proofs() external view returns (ShortProofs);
    function history() external view returns (PriorHistory);
    function signatures() external view returns (SigCheck);
    function signedFrames() external view returns (SignedFrames);
}
"""
FIELDS = ["bodies", "signatures", "verifier", "history", "proofs", "signedFrames", "stage", "dutyView"]


def between(text, a, b):
    return text[text.index(a):text.index(b)]


def stages(src):
    imports = src[:src.index("/// One branch")] + EXTRA
    signed = between(src, "    function _signed", "    function _receipt")
    signed = replace(signed, "function _signed(", "function _signed(IPrefix p, ")
    signed = replace(signed, "StateFields calldata s =", """SeatBook book = p.book();
        NativeEvidence verifier = p.verifier();
        bytes32 network = p.network();
        StateFields calldata s =""")
    signed = replace(replace(signed, "schedule[0]", "p.schedule(0)"), "authorized[20746]", "p.authorized(20746)")
    signed = replace(signed, "parent, w.mix, key);", "parent, w.mix, key, p.bodies(), p.signatures());")
    signed = replace(signed, "s.rosterRoot, keys);", "s.rosterRoot, keys, p.signatures());")
    emit(N + "SignedFrames.sol", imports + IFACE + """
contract SignedFrames {
    constructor() {}
    error WrongBranch();
    error InvalidVote();
    uint64 private constant T0 = 20746 * 86400000;

    function check(IPrefix p, ShortProofs.Carry memory w, NativeEvidence.Frame[4] calldata frames, bool first,
                    bytes calldata realized) external view returns (ShortProofs.Carry memory)
    {
        for (uint64 i; i < 4; ++i) {
            _signed(p, w, frames[i], (first ? uint64(280) : 284) + i);
            if (first && i == 0) p.proofs().realized(w.t, w.s, realized);
        }
        return w;
    }

""" + signed + "}\n")
    prep = between(src, "    function prepare(", "        _signed(w, frames[0]")
    prep = replace(prep, "external returns", "external view returns")
    prep = replace(prep, "_weights();", """_weights();
        IPrefix p = IPrefix(msg.sender);""")
    prep = replace(prep, "proofs.prior(points, paths, head, network, schedule[0],",
                   "p.proofs().prior(points, paths, p.head(), p.network(), p.schedule(0),")
    prep = replace(prep, "authorized[20746], book.activeWeights(20746));",
                   "p.authorized(20746), p.book().activeWeights(20746), p.history());")
    finish = between(src, "    function complete(", "        delete prepared[id]")
    finish = replace(finish, "        external\n", "        external view returns (ShortProofs.Carry memory w)\n")
    finish = replace(finish, between(finish, "        bytes32 id", "        // Sufficient"), """        IPrefix p = IPrefix(msg.sender);
        (, w) = abi.decode(payload, (bytes32, ShortProofs.Carry));
        w = p.signedFrames().check(p, w, frames, false, "");
        p.proofs().ending(w.tip, w, ending);
""")
    emit(N + "PrefixStage.sol", imports + """
import {IPrefix, SignedFrames} from "./SignedFrames.sol";
contract PrefixStage {
    constructor() {}
    error WrongBranch();
    error NoFinality();
    function _weights() private view returns (Ffg.Weights memory) {
        IPrefix p = IPrefix(msg.sender);
        (bytes32 root,,uint64 w,uint64 x,uint64 f) = p.roster(20746);
        if (block.chainid != 31337 || p.slot() != 0 || p.height() != 0 || root == 0 || root != p.authorized(20746)
            || w != x || f != 0) revert WrongBranch();
        return Ffg.Weights(w, x, f, true);
    }

""" + prep + """        w = p.signedFrames().check(p, w, frames, true, realized);
        payload = abi.encode(keccak256(msg.data), w);
    }

""" + finish + "    }\n}\n")
    compile_targets(N + "PrefixStage.sol", "test/r19/shs/DutyView.sol")


def application(table):
    orig = table[NATIVE]
    from .views import split
    window = replace(table[WINDOW], "d.root, keys);", "d.root, keys, signatures);")
    view, window = split(window)
    emit("test/r19/shs/DutyView.sol", view)
    stages(orig)
    pins = fingerprint(OUT, (*HELPERS, "SeatBook"))
    print("modules", {k: v["size"] for k, v in pins.items()}, flush=True)
    deps = EXTRA + """
import {SignedFrames} from "./SignedFrames.sol";
import {PrefixStage} from "./PrefixStage.sol";
import {DutyView} from "../shs/DutyView.sol";
"""
    fields = ""
    bind = ""
    for i, (name, field) in enumerate(zip(HELPERS, FIELDS, strict=True)):
        fields += f"    {name} public immutable {field};\n"
        bind += f"        if (helpers[{i}].codehash != 0x{pins[name]['keccak'][1]}) revert WrongBootstrap();\n"
        bind += f"        {field} = {name}(helpers[{i}]);\n"
    src = orig[:orig.index("    ShortProofs public proofs;")]
    src = replace(src, "/// One branch", deps + "\n/// One branch")
    src = replace(src, "    NativeEvidence public immutable verifier;\n", fields)
    src = replace(src, "Start memory start)", f"Start memory start, address[{len(HELPERS)}] memory helpers)")
    src = replace(src, "        NativeEvidence evidence = new NativeEvidence();\n", bind)
    src = replace(src, "evidence.anchor(", "verifier.anchor(")
    src = replace(src, "        verifier = evidence;\n", "")
    src = replace(src, "38d53a6dfbb84028b6a1ab1bb7dcf99fa8cf04c7399368608c2b0ba2140dce7e", pins["SeatBook"]["keccak"][0])
    src += """    mapping(bytes32 => bool) private prepared;

    function _checked() private view returns (bytes memory) {
        (bool ok, bytes memory result) = address(stage).staticcall(msg.data);
        if (!ok) assembly ("memory-safe") { revert(add(result, 32), mload(result)) }
        return result;
    }

"""
    src += between(orig, "    function _receipt", "        Ffg.Weights memory total = _weights();")
    src += """        payload = abi.decode(_checked(), (bytes));
        prepared[_receipt(payload)] = true;
    }

"""
    src += between(orig, "    function complete(", "        bytes32 id = _receipt(payload);").replace(
        "        Ffg.Weights memory total = _weights();\n", "")
    src += """        bytes32 id = _receipt(payload);
        if (!prepared[id]) revert WrongBranch();
        ShortProofs.Carry memory w = abi.decode(_checked(), (ShortProofs.Carry));
"""
    src += orig[orig.index("        delete prepared[id]"):]
    emit(NATIVE, src)
    window = replace(window, "bytes32 enrollment) NativeRelay(expected, start)",
                     f"bytes32 enrollment, address[{len(HELPERS)}] memory helpers) NativeRelay(expected, start, helpers)")
    emit(WINDOW, window)
    compile_targets(WINDOW)
    check(fingerprint(OUT, (*HELPERS, "SeatBook")) == pins, "dependency drift")
    actual = fingerprint(OUT, (*HELPERS, "SeatBook", "BlsWindow"))
    print("final", {k: v["size"] for k, v in actual.items()}, flush=True)
    (WORK / "build.json").write_text(json.dumps(actual, indent=2) + "\n")


if __name__ == "__main__":
    from .build import verify_build
    check(not OUT.exists(), "use a fresh output tree")
    table = sources()
    base(table)
    application(table)
    verify_build(OUT)
