"""Reader and local no-asset application, compiled from pinned sources."""

import json
import os
import subprocess
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from tools.r19.shs_cost import hx

from . import v36
from .build import EXPORT, SOURCE_HASH
from .native import BOOTSTRAP, CONTROLLER_CODE

APP = "research/r20_claim35/ExportEligibility.sol"
APP_SOURCE = "260027553d343d3677c67c26483d1a89c6af6e2e7f59b8f1dc2de8e3d3d41bab"


@dataclass(frozen=True)
class Profile:
    version: int
    seats: int
    bootstrap: str
    minimum: int
    high: int
    build: str
    summary: str
    modules: str
    target: str
    controller: str
    reader_creation: str
    reader_runtime: str
    case: str
    short_app: str
    long_app: str


MODULES37 = "085319c118077284f1af70bffd88b5f0758556c97bc78e55f98b50c2a104ccfe"
READER37 = "c4f95b7f12b55ab1296e9c24ef365884ceca4f41039c2c96a5bfd44a27ec616b"

MODULES38 = "1878f21175f2a0b814bf4f3ba458c0c04ae6209adba8462109a419209f95747c"
READER38 = "7635b6ca5b00c903000c795a4936479e0cd6acd101d948bb7e5b5dab6cb5d306"

PROFILES = {
    (36, 1024): Profile(
        36,
        1024,
        BOOTSTRAP,
        324_640,
        511,
        v36.BUILD,
        v36.SUMMARY,
        v36.MODULES,
        v36.PUBLISHED,
        CONTROLLER_CODE,
        v36.CREATION,
        "0x3e044a417994f88f295a23d9f7e2a121d161233fd94eb464bb73d1086d486c3c",
        "31feed09ee04992d3223ed920e6f85cc076c7b6a15922126e4dfc42b4b230fa3",
        "0x61c6e0dcae2fae3f69c5cba79a09b724663b9ae2ca75ab49dd4010c1d19c7c6d",
        "0x22846bb59448531a3320d7b3aa77c100a8b005dfc6b300c003d1374e6719f69c",
    ),
    (37, 1024): Profile(
        37,
        1024,
        BOOTSTRAP,
        324_640,
        511,
        "15719076dafabae93b758ebb411c3f52aa14b38860b109f11a9718957fadb6b8",
        "856533676e6f242794d26ba6821c703e77d795cbc48135ee0e5f899ceb32f33e",
        MODULES37,
        "0x8328fd661bd211ccaa0095f52f6a056fed63f040a8cfa9741e4ef28bc6b48184",
        CONTROLLER_CODE,
        READER37,
        "0xb4e57163563e42d555c0f7d9b4b2a8348173b1bca727a8bbac3d3f5ed8ed0f4a",
        "cf2fe6a69693f6c2d076e36178a9d91cd3da6323903a5e6b99d0f8549e8cd6d3",
        "0xcbf2ec54f391939cc921297207c68f3cd4daa53babbee3c6139941cf54cec15f",
        "0x767d6cafaebd5f81a35c289f8277c2a6aedfab9068b11c37f17188c5bbbebef5",
    ),
    (37, 256): Profile(
        37,
        256,
        "0x047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83",
        236_640,
        6,
        "2a1dfbf9385e02026fd3fdfd9f6b9a2f5c68cd8350d8910a7ac481ed800c8013",
        "c9397d382a43600a876561f090dfb48a3b3b458fd79a52de72c2e6faab5967cc",
        MODULES37,
        "0x3566fe1803aed600fa3c6a130cfd66914f630c511537c07e09588e4ff2e7a946",
        CONTROLLER_CODE,
        READER37,
        "0xce7e2a874014a44eacc6f017d92add50593d1b7ad3d243433dcbb2a38b93b600",
        "04b70772d59da035cb8eee9f0253035558859f80ed11e87b3352b841a1f1767b",
        "0x4c1dba1286aedc8052124796305ba5bee08b1b609dbbfe18064d307dc26f0a7f",
        "0xac6c30b24d055fc07d993564172ee45f9da76b1e55041c3375d36c06fa375f6e",
    ),
    (38, 1024): Profile(
        38,
        1024,
        BOOTSTRAP,
        324_640,
        511,
        "714af3e40398d571eb463bd7fcfb29a9ad26dcd1ac28ed750ade1e05ae69ab83",
        "7299c5c2b0eaeef89edfa98b44b516619a7b203d063c577105f51cc01b83aa36",
        MODULES38,
        "0x480d59dd912b3bbf521b5f77e40b1ce76942d0011e6411e97f04c4917733da21",
        CONTROLLER_CODE,
        READER38,
        "0x932fabc1ad5db041323e7f902ca14ce5245b6e74c2960dccebf93731da9e430d",
        "efdea81419aed92246d4c55e6eab25957246e11f6f9a3fb977ec8d3e07160501",
        "0x26c38292368e5e3d3c324f136a86872912b79f59cf1c217a7c5f0531a2fe28fe",
        "0x663a2f177708ba658ff82cbc9a2499b8d33b4cf47118f941888d55f27e28fbe3",
    ),
    (38, 256): Profile(
        38,
        256,
        "0x047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83",
        236_640,
        6,
        "8324a4d4fd3cdce3dd9b16f688e45119091f62cba5998a83e0fe8852925edabd",
        "86acd9a5285ce88729bb64528a762da1ec985f5b00fc30cb53ef9a845c87a6a3",
        MODULES38,
        "0xc2fbb63195d8d46519e2898bb65bc72b924fceb9eb75106a9b68f2464828b82a",
        CONTROLLER_CODE,
        READER38,
        "0xadfa348955387e1dbee98eb5b11f6c4aa30155cb17090d598e6d399b7580cbee",
        "203ab3c3e3cd14efae7e5b44ac820c1fa5da76c3db0e4054a12e524499793562",
        "0x1a0d27e04c2930348358dae5b982b8e5111504cd129299b5d30ea5bf05d75fc5",
        "0xf383b2036095c7decd7514857a87cce98043afaa5f50c0e1aec7c2123702f9ff",
    ),
}


def compile_readers(policy):
    check(
        PROFILES.get((policy.version, policy.seats)) == policy, "unapproved deployment"
    )
    files = (
        EXPORT,
        APP,
        "src/Outbox.sol",
        "src/StateV2.sol",
        "src/r19/StateProof.sol",
        "test/r19/state/IStateBridge.sol",
        "research/r20/FinalizedArchive.sol",
    )
    sources = {p: {"content": Path(p).read_text(encoding="utf8")} for p in files}
    for key, pin in ((EXPORT, SOURCE_HASH), (APP, APP_SOURCE)):
        check(sha256(sources[key]["content"].encode()).hexdigest() == pin, "source pin")
    sources[EXPORT]["content"] = sources[EXPORT]["content"].replace(
        "o.verifierVersion != 31", f"o.verifierVersion != {policy.version}"
    )
    names = {EXPORT: "ExportView", APP: "ExportEligibility"}
    request = {
        "language": "Solidity",
        "sources": sources,
        "settings": {
            "optimizer": {"enabled": True, "runs": 200},
            "viaIR": True,
            "evmVersion": "prague",
            "metadata": {"bytecodeHash": "none"},
            "outputSelection": {
                p: {n: ["abi", "evm.bytecode.object"]} for p, n in names.items()
            },
        },
    }
    solc = (
        Path(os.environ["APPDATA"]) / "svm/0.8.37/solc-0.8.37"
        if os.name == "nt"
        else "solc"
    )
    result = json.loads(
        subprocess.run(
            [solc, "--standard-json"],
            input=json.dumps(request).encode(),
            capture_output=True,
            timeout=120,
            check=True,
        ).stdout
    )
    errors = [
        e["formattedMessage"]
        for e in result.get("errors", [])
        if e["severity"] == "error"
    ]
    check(not errors, "\n".join(errors))
    artifacts = {}
    for path, name in names.items():
        compiled = result["contracts"][path][name]
        creation = bytes.fromhex(compiled["evm"]["bytecode"]["object"])
        expected = (
            policy.reader_creation
            if path == EXPORT
            else "d53efaf0b8f203086b0b6e78c95344fb6cacbc8ac5aab7ff43c959ae09017ce3"
        )
        check(sha256(creation).hexdigest() == expected, "creation pin")
        artifacts[name] = {"abi": compiled["abi"], "bytecode": {"object": hx(creation)}}
    return artifacts
