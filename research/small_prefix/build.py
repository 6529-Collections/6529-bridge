"""Split the pinned 1k proof path. Emit the Solidity tree only in private scratch."""
import json
import shutil
import subprocess

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import replace
from research.reweight_prefix.build import verify_build as verify_reference
from research.thousand_prefix.build import BOOK, NATIVE, EVIDENCE, WINDOW, artifact, bytecodes

from .input import HERE, WORK, ROOT, BASE, OUT, files, digest

PIN = "774083ff6bc595bdab32d3ed4f7cd9ca1965969d77eedd1c136da502f0fc239c"
PROOFS = "research/short_prefix/ShortProofs.sol"
N = "test/r19/native/"
BODY = N + "NativeBody.sol"
SIG = N + "SigCheck.sol"
HISTORY = "research/short_prefix/PriorHistory.sol"
HEAD = "// SPDX-License-Identifier: MIT\npragma solidity 0.8.37;\n"
HELPERS = ("NativeBody", "SigCheck", "NativeEvidence", "PriorHistory", "ShortProofs", "SignedFrames", "PrefixStage", "DutyView")


def capacity():
    check(shutil.disk_usage(ROOT).free > 19 * 2**30 and
          sum(f.stat().st_size for f in ROOT.rglob("*") if f.is_file()) < 110 * 2**20, "scratch bound")


def emit(name, text):
    path = WORK / name
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(text.encode())


def compile_targets(*targets):
    capacity()
    subprocess.run(["forge", "build", *targets, "--root", str(WORK), "--offline", "-j", "2", "--quiet"],
                   cwd=WORK, check=True, stdin=subprocess.DEVNULL)
    capacity()


def fingerprint(out, names):
    hashes = {}
    for name in names:
        code = bytecodes(out, name)
        hashes[name] = dict(size=[len(v) for v in code], keccak=[keccak(v).hex() for v in code])
        if name in HELPERS:
            art = artifact(out, name)
            check(not art["deployedBytecode"].get("immutableReferences") and not art["storageLayout"]["storage"],
                  "non-static dependency " + name)
    return hashes


def verify_build(out):
    check(fingerprint(out, (*HELPERS, "SeatBook", "BlsWindow")) == json.loads((HERE / "build.json").read_bytes()),
          "different small prefix build")


def sources():
    capacity()
    check(digest() == PIN, "different frozen source")
    verify_reference(BASE / "work/foundry-out", 1000)
    table = {path: data.decode() for path, data in files()}
    for name, src in table.items():
        if name not in (NATIVE, WINDOW, BODY, BOOK, EVIDENCE, PROOFS):
            emit(name, src)
    return table


def base(table):
    book = table[BOOK]
    for old, new, count in (
        ("PAGE = 128", "PAGE = 32", 1), ("[8] pages", "[32] pages", 1), ("[8] sums", "[32] sums", 1),
        ("j < 8;", "j < 32;", 2), ("j == 7 ? 104", "j == 31 ? 8", 2), ("mul(j, 1024)", "mul(j, 256)", 1),
        ("proof.length != 136", "proof.length != 216", 1), ("three existing", "five existing", 1),
        ("104 entries", "8 entries", 1), ("until all eight", "until all 32", 1)
    ):
        check(book.count(old) == count, old)
        book = book.replace(old, new)
    emit(BOOK, book)
    emit(BODY, replace(table[BODY], "contract NativeBody {", "contract NativeBody {\n    constructor() {}"))
    emit(SIG, HEAD + """
import {CheckpointBls} from "../CheckpointBls.sol";
contract SigCheck {
    constructor() {}
    function verify(bytes32 digest, bytes calldata keys, bytes calldata compressed, bytes calldata affine) external view {
        CheckpointBls.verify(digest, keys, compressed, affine);
    }
}
""")
    ev = replace(table[EVIDENCE], 'import {CheckpointBls} from "../CheckpointBls.sol";',
                 'import {SigCheck} from "./SigCheck.sol";')
    ev = replace(ev, "NativeBody public immutable bodies = new NativeBody();", "constructor() {}")
    ev = replace(ev, "bytes calldata key)", "bytes calldata key, NativeBody bodies, SigCheck signatures)")
    ev = replace(ev, "bytes calldata committee", "bytes calldata committee, SigCheck signatures")
    check(ev.count("CheckpointBls.verify") == 3, "three checks")
    emit(EVIDENCE, ev.replace("CheckpointBls.verify", "signatures.verify"))
    raw = table[PROOFS]
    point = raw[raw.index("    function _point"):raw.index("    function _get")]
    emit(HISTORY, HEAD + """
import {ShortProofs} from "./ShortProofs.sol";
import {StateFields, StateV2} from "../../src/StateV2.sol";
import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {NativeHistory} from "../../test/r19/state/NativeHistory.sol";
contract PriorHistory {
    constructor() {}
    error BadOpening();
""" + point.replace("_point(Point calldata", "point(ShortProofs.Point calldata").replace("private pure", "external pure") + """
    function verify(FinalizedState calldata a, FinalizedState calldata e, StateFields calldata state, bytes calldata path)
        external pure returns (bool)
    {
        return NativeHistory.verify(a, e, state, path);
    }
}
""")
    proofs = replace(table[PROOFS], 'import {NativeHistory} from "../../test/r19/state/NativeHistory.sol";',
                     'import {PriorHistory} from "./PriorHistory.sol";')
    proofs = replace(proofs, "contract ShortProofs {", "contract ShortProofs {\n    constructor() {}")
    proofs = replace(proofs, "bytes calldata active\n    ) external pure", "bytes calldata active, PriorHistory history\n    ) external view")
    check(proofs.count("NativeHistory.verify") == 3, "three history checks")
    proofs = replace(proofs, point, "").replace("_point(points", "history.point(points")
    emit(PROOFS, proofs.replace("NativeHistory.verify", "history.verify"))
    compile_targets(BOOK, EVIDENCE, PROOFS)
    print("base", {k: v["size"] for k, v in fingerprint(OUT, (*HELPERS[:5], "SeatBook")).items()}, flush=True)


if __name__ == "__main__":
    check(not OUT.exists(), "use a fresh output tree")
    base(sources())
