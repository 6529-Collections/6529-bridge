"""Differential encoding tests for the bounded readers. No signed source required."""

import re
import shutil
import subprocess
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from finality.codec import h, hx, root, word
from reader.codec import check, u
from research.seats_input.frame import descriptor
from research.thousand_input.codec import body
from research.thousand_input.wire import call

from .build import ROOT, SIZES, replace


def _vectors(n, slot):
    count = n // 8 - int(slot == 312)
    time = 20746 * 86400000 + slot * 300000
    context = u(slot) + u(time) + u(39) + u(20747, 4) + u(2, 4) + word(1) + word(2) + word(3)
    vote = u(slot-1) + word(1) + u(37) + word(4) + u((slot-1)//8) + word(5) + word(6)
    indices = [n - 1 - (count-1-i)*8 for i in range(count)]
    data, body_root = body(context, [(vote, i) for i in indices], n)
    check(len(data) == 314 + n // 8, "wrong grouped body")

    # Arbitrary byte strings for hashing only. The full sidecar is an
    # independent reference for the verifier's digest-only reconstruction.
    payloads = [bytes(2264)] + [u(i, 4) + bytes(2260) for i in indices]
    desc = descriptor(word(7), word(1), slot, 123, body_root, payloads)
    reveal = keccak(word(8) + desc + word(7))
    lanes = keccak(u(2, 4) + u(1, 1) + u(0) + u(0x9184e72a0000, 16)
                   + u(2, 1) + u(0) + u(0x174876e8000, 16))
    header = h("BlockHeaderFields.v1", 9, 2, slot, slot, 1, 2, reveal, body_root,
               root("TxResults.v1", []), len(data), 1, lanes)
    state = h("State.v2", 9, 2, slot, time, 39, 0, 0, 0, 0, 0, 0, 6, 0, 0, 0, 0, 0)
    hashes = [keccak(x) for x in payloads[1:]]
    for batch in (32, SIZES[n][1]):
        raw = call("votes", (bytes(32), 0, indices, hashes, payloads[1:1+batch]))
        wrapped = 4 + len(encode(["bytes"], [raw[4:]]))
        check(wrapped <= 125000, "oversize advance")
        print(n, slot, batch, "direct", len(raw), "advance", wrapped)
    return hx(body_root), hx(h("BlockRoot.v1", 1, state, header))


def _test(n, openings):
    width = n // 8
    src = (ROOT / "research/thousand_link/ThousandCodec.t.sol").read_text()
    # Keep one test string in memory. All bounds are below 2**16.
    src = replace(src, "bytes memory padding = new bytes(2260);",
                  "bytes memory payload = new bytes(2264);")
    src = replace(src, "f.hashes[i] = keccak256(abi.encodePacked(f.voters[i], padding));",
                  """payload[2] = bytes1(uint8(f.voters[i] >> 8));
            payload[3] = bytes1(uint8(f.voters[i]));
            f.hashes[i] = keccak256(payload);""")
    src = src.replace("ThousandCodec", "ManyCodec")
    sizes = {"999": n-1, "1000": n, "124": width-1, "125": width}
    src = re.sub(r"\b(999|1000|124|125)\b", lambda m: str(sizes[m[0]]), src)
    src = src.replace("[42]", "[32]").replace("[41]", "[31]")
    vectors = iter((*_vectors(n, 312), *_vectors(n, 313)))
    src, count = re.subn(r"0x[0-9a-f]{64}", lambda _: next(vectors), src)
    check(count == 4, "wrong reference count")

    # Exercise the exact private packed-weight accessor independently
    # at every index, including reads near the edges of the allocation.
    weight = openings[openings.index("    function _weight("):openings.index("    function _mask(")]
    return src.rstrip()[:-1] + "    error BadOpening();\n" + weight + f"""
    function testPackedWeights() external pure {{
        bytes memory table = new bytes({n*8});
        for (uint32 i; i < {n}; ++i) {{
            table[8*i] = bytes1(uint8(i/256+1));
            table[8*i+7] = bytes1(uint8(i%256));
        }}
        for (uint32 i; i < {n}; ++i) {{
            require(_weight(table,i) == (uint64(i/256+1) << 56) | uint64(i%256));
        }}
    }}
}}
"""


def test_build(dest, size):
    dest = Path(dest).resolve()
    check(size in SIZES and not dest.is_relative_to(ROOT), "wrong build")
    work = dest / "checks"
    work.mkdir()
    for path in ("foundry.toml", "src/StateV2.sol", "src/Outbox.sol", "test/r19/native/NativeFfg.sol",
                 "test/r19/shs/TrialCodec.sol", "test/r19/shs/NativeShsPieces.sol",
                 "research/many_link/ManyCodec.sol"):
        (work/path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(dest/path, work/path)
    openings = (dest/"research/many_link/ManyOpenings.sol").read_text()
    trial = _test(size, openings)
    trial = replace(trial, '"./ManyCodec.sol"', '"../research/many_link/ManyCodec.sol"')
    trial = replace(trial, '"../../test/r19', '"./r19')
    (work/"test/ManyCodec.t.sol").write_text(trial, newline="\n")
    subprocess.run(["forge", "test", "--offline", "-j", "2", "--fuzz-seed", "0x6529",
                    "--match-contract", "ManyCodecTest"], cwd=work,
                   stdin=subprocess.DEVNULL, check=True)
