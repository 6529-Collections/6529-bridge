"""Allow only these independent synthetic genesis tuples. The relayer chooses neither digest nor schedule."""

from dataclasses import dataclass

from reader.codec import check


@dataclass(frozen=True)
class Origin:
    name: str
    inputs: str
    manifest: str
    bootstrap: str
    start: str
    release: bytes


Y = Origin(
    "stock6529y",
    "f14f6761ea67ea75c4f7cf9ea065ac0eae9a2f8c3c2d0ddc54148699215b6691",
    "208395db6b3d5249651115e1e071262dc206d528637b38abb504bacca8b17c30",
    "2457d387dc94d88b9a909a2d7208a880217dfead392e4cc910717de0662d0216",
    "781c3cf7321e19de99b3fc0ebb0c1ea1df1d86be516af303febcccf4f9456f86",
    bytes.fromhex("64969872cc802fe428946f0d370cce5a6abfbb3b515b9b0f4fcfd5d93c04bb48"),
)
Z = Origin(
    "stock6529z",
    "b68785ba642802509cbbde853f4f00494112f1055173cb8dd0f817fd71afb428",
    "2dcc431cdbbbc61461aa22f7d699b40830fe1269cd2b03039ab27b2b77383741",
    "216f48f3005d81144177a854656125fbb3c00b943faad2c870554d169e024e00",
    "239edf575b12c5f9545793701b845762e02ded7e591797c8ea03c9f1bd01b3a2",
    bytes.fromhex("82169a777b49e3735a1f94edd00ddab082e70fc3c46dc968c50dada55322c26d"),
)


def origin(profile):
    check(type(profile) is str and profile in ("y", "z"), "unsupported stock profile")
    return Y if profile == "y" else Z
