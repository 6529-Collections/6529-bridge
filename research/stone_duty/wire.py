"""Local-only assembly for one upstream Stone CPU deployment and its executable."""

import json
from hashlib import sha256

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.sepolia import raw
from tools.r19.shs_cost import fixed

CPU = "02ef7d7bc9cad0b616ab8bd67b3a2cf95b29c233e286c048d332f15758d2a17e"
BRIDGE = "b659cbdf602e897bfc8b0e107958881a6ba53dc3906a9d361da14194c4a974b2"
PROGRAM = "eab77f5c9e3bd7b0f6cc5110283238e3d925ccb4f3a017a088abe8057724978a"
PARAMS = "2f47a3273c9e2f5a27f2271ba6a88cbfed3b4ed7f16b05989ed67877c8cacc8d"
HEADER = "e1372def7584ca6f16b0097fc8d2a3ef82d99c85cff69e7695615f3de16ad7d7"
SIGNATURE = "008ae099ef204bacab22a52d650569e1ffbb886ce5076c5dbcfd5d9f096c1a60"
ZERO_CASE = "afe8dc5e8d9f7be2899f7271897a3d8d8b0f2601e2d930bbdcb12d043d453e48"
# The receipt and verifier both check the program. No proof digest participates in their decisions.
UNIT = 24544
PACKED = "24dde8723f4dd78b9327ba81d94b7972eeae707965aff9b38e2ea79d325f5d7a"


class Stone:
    profile_types = ("bytes32", "bytes32", "uint256")
    table = "DutyReceipt"

    def __init__(self, directory, wire, pin, packed=False):
        self.art = json.loads(fixed(directory / "layout4.json", CPU))
        wrapper = json.loads(fixed(directory / "seven-build.json", BRIDGE))
        check(self.art.keys().isdisjoint(wrapper), "ambiguous deployment")
        self.art.update(wrapper)
        self.packed = packed
        if packed:
            variant = json.loads(fixed(directory / "packed-build.json", PACKED))
            self.art["DutyVerifier"] = variant["PackedDutyVerifier"]
        self.w = w = json.loads(fixed(directory / "seven" / wire, pin))
        self.program = bytes.fromhex(w["program"])
        self.proof = bytes.fromhex(w["proof"])
        check(
            len(self.program) == 2118 * 32 and keccak(self.program).hex() == PROGRAM,
            "guest",
        )
        check(
            (w["paramsHash"], w["headerHash"]) == (PARAMS, HEADER), "execution profile"
        )
        check(
            (w["duty"], w["first"], w["signatureHash"]) == (313, 288, SIGNATURE),
            "wrong native vote",
        )
        check(
            0 < len(self.proof) == w["proofWords"] * 32 and len(self.proof) <= 200000,
            "proof width",
        )
        check(
            len(w["p"]) == 22 and w["params"] == [18, 4, 24, 6, 6, 0, 4, 4, 4, 4, 3],
            "wrong layout",
        )
        self.args = (
            bytes.fromhex(w["pk"]),
            bytes.fromhex(w["message"]),
            bytes.fromhex(SIGNATURE),
        )
        self.profile = (bytes.fromhex(PARAMS), bytes.fromhex(HEADER), w["proofWords"])
        self.pin = pin
        self.runtime = {}

    def deploy(self, lab, build):
        """Charge every constructor. Only use fresh simulator accounts and pinned artifacts."""

        def deploy(name, types=(), args=(), alias=None):
            init = bytes.fromhex(self.art[name]["init"]) + encode(types, args)
            check(0 < len(init) <= 49152, "unexpected creation code")
            label = alias or name
            out = build / (label + ".sol")
            out.mkdir()
            contract = {
                "abi": [{"type": "constructor", "inputs": []}],
                "bytecode": {"object": "0x" + init.hex()},
            }
            (out / (label + ".json")).write_text(json.dumps(contract))
            prior = lab.out
            try:
                lab.out = build
                code, _ = lab.push(label, "constructor")
            finally:
                lab.out = prior
            self.runtime[label] = keccak(code)
            return lab.addresses[label]

        def store(data, label):
            return [
                deploy(
                    "ProgramChunk",
                    ["bytes"],
                    [data[i : i + UNIT]],
                    label + str(i // UNIT),
                )
                for i in range(0, len(data), UNIT)
            ]

        start = len(lab.receipts)
        memory = deploy("MemoryPageFactRegistry")
        aux = [
            deploy(n)
            for n in (
                "CpuConstraintPoly",
                "PedersenHashPointsXColumn",
                "PedersenHashPointsYColumn",
            )
        ]
        oods = deploy("CpuOods")
        cpu = deploy(
            "CpuVerifier",
            ["address[]", "address", "address", "uint256", "uint256"],
            [aux, oods, memory, 96, 24],
        )
        chunks = store(self.program, "Program")
        check(len(chunks) == 3, "guest code chunks")
        verifier = deploy(
            "DutyVerifier",
            ["address", "address", "address[3]", *self.profile_types],
            [memory, cpu, chunks, *self.profile],
        )
        code = self.runtime["DutyVerifier"]
        check(
            keccak(raw(lab.rpc("eth_getCode", verifier, "latest"))) == code,
            "runtime drift",
        )
        lab.push(self.table, "constructor", verifier, code, *self.profile)
        self.setup = (start, len(lab.receipts))
        self.prepare_transport(store)

    def prepare_transport(self, store):
        if self.packed:
            from .packing import evidence

            self.evidence = evidence(self.w)
            self.parts = (self.setup[1], self.setup[1])
            return
        split = max(0, len(self.proof) - 116000)
        addresses = store(self.proof[:split], "ProofPart")
        tail = [
            int.from_bytes(self.proof[i : i + 32], "big")
            for i in range(split, len(self.proof), 32)
        ]
        w = self.w
        self.evidence = encode(
            ["uint256[]", "uint256[]", "uint256[]", "uint256", "uint256", "address[]"],
            [w["params"], tail, w["p"], w["z"], w["alpha"], addresses],
        )
        self.parts = (self.setup[1], self.setup[1] + len(addresses))

    def info(self):
        return {
            "wireSha256": self.pin,
            "packed": self.packed,
            "guestKeccak": PROGRAM,
            "proofBytes": len(self.proof),
            "proofSha256": sha256(self.proof).hexdigest(),
            "runtimeKeccak": {k: v.hex() for k, v in self.runtime.items()},
        }
