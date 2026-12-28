"""Generate the paged derivative from the frozen 1,000-seat lab only."""

from hashlib import sha256
import json
from pathlib import Path

from reader.codec import check
from research.long_link.build import ROOT, replace
from research.thousand_prefix.build import compile_only

HERE = Path(__file__).resolve().parent
TARGET = "research/many_roles/ManyDuties.sol"
PIN = "76c6fafaa27848b9c2eecc927b19d59d9c4193d40306ff55c547f00183b10919"


def generate(size):
    check(size in (1000, 2000, 4096), "unsupported seat count")
    src = (HERE.parent / "thousand_roles/ThousandDuties.sol").read_text()
    check(sha256(src.encode()).hexdigest() == PIN, "different 1,000-seat reference")
    src = replace(src, "interface SeatIds", 'import {GrantArrays} from "./GrantArrays.sol";\n\ninterface SeatIds')
    src = replace(src, "contract ThousandDuties {", "contract ManyDuties is GrantArrays {")
    src = replace(src, "1,000-seat", f"{size:,}-seat")
    src = replace(src, "private constant COUNT = 1000;", f"public constant COUNT = {size};")
    src = replace(src, "PAGES = COUNT / PAGE;", "PAGES = (COUNT + PAGE - 1) / PAGE;")
    src = replace(src, "function register(bytes32[] calldata rows, bytes32[] calldata heads, bytes calldata proof) external {",
                  """function publish(bytes calldata data) external {
        if (assignment != 0) revert BadSetup();
        _publish(data);
    }

    function register(bytes32[] calldata digests, bytes calldata proof) external {
        (bytes32[] memory rows, bytes32[] memory heads) = _read(digests, COUNT);""")
    src = replace(src, "i < (page + 1) * PAGE", "i < (page + 1) * PAGE && i < COUNT")
    src = replace(src, "function openPage(uint32 page, bytes calldata packed) external {",
                  """function openPage(uint32 page, bytes calldata packed) external {
        if (page >= PAGES) revert WrongPage();
        uint32 width = COUNT - page * PAGE;
        if (width > PAGE) width = PAGE;""")
    src = replace(src, " || page >= PAGES ||", " ||")
    src = replace(src, "packed.length != PAGE * WIDTH", "packed.length != width * WIDTH")
    src = replace(src, "idsRange(DAY, page * PAGE, PAGE)", "idsRange(DAY, page * PAGE, width)")
    src = replace(src, "ids.length != PAGE", "ids.length != width")
    src = replace(src, "i < PAGE; ++i", "i < width; ++i")
    src = replace(src, "committee.length != 125", f"committee.length != {size // 8}")
    check(src.count("uint256[4] memory eligible") == 4, "different committee masks")
    return src.replace("uint256[4] memory eligible", f"uint256[{(size + 255)//256}] memory eligible")


def build(work, size):
    work = Path(work).resolve()
    source = generate(size)
    check(not work.exists() and not work.is_relative_to(ROOT), "choose a new external directory")
    work.mkdir()
    for name, expected in json.loads((HERE.parent / "thousand_prefix/sources.json").read_bytes()).items():
        if name in ("research/thousand_prefix/SeatBook.sol", "test/r19/scale/UnitRoster.sol"):
            continue
        data = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == expected, "different dependency " + name)
        path = work / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
    target = work / TARGET
    target.parent.mkdir(parents=True)
    target.write_bytes(source.encode())
    target.with_name("GrantArrays.sol").write_bytes((HERE / "GrantArrays.sol").read_bytes())
    compile_only(work, TARGET)
    return work / "work/foundry-out"
