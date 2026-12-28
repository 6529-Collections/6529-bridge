"""Prepare the consensus team's separate test-only observation for Foundry."""
import hashlib
import json
import sys

from eth_abi import encode
from encode_replay import ANCHOR, DST, FRAME, ROOT, raw, roster

SHA = "f469f7d028cf89b004cf7a21bbb569d681bc0eb98c6cff07ac31bd28eca69ca9"


def artifacts():
    blob = (ROOT/"identity"/"execution-v2.json").read_bytes()
    if hashlib.sha256(blob).hexdigest() != SHA:
        raise ValueError("wrong source")
    f = json.loads(blob)
    g = f["genesis"]
    s = g["state"]
    words = list(map(raw,s["stateWords"]))
    a = (words[1],words[17],raw(s["nativeRoot"]),raw(s["registry"]),raw(s["rosterRoot"]),
         words[12],raw(g["beaconHeads"][0]),int.from_bytes(words[4]),
         raw(g["policy"]["issuer"]),raw(g["policy"]["adapter"]))
    yield "genesis",encode([ANCHOR],[a])
    for e in f["steps"]:
        t = e["transition"]
        frame = (list(map(raw,e["stateWords"])),raw(t["native"]),raw(t["registry"]),raw(t["tomorrow"]),
                 raw(e["openings"][0]),raw(t["outbox"]),raw(t["proposer"]))
        cert = raw(e["certificate"])
        if cert[:196] != b"PNC1"+raw(e["target"]) or len(cert) != 198+7858*int.from_bytes(cert[196:198]):
            raise ValueError("certificate")
        yield str(e["epoch"]),encode([FRAME,"bytes","bytes","bytes","bytes32"],[
            frame,roster(e["roster"]),cert[198:],raw(e["proposalSignature"]),raw(e["tip"])])
    tx = f["steps"][0]["transactions"][0]
    message = raw(f["inclusion"]["message"]["payload"])
    if message != b"".join(map(raw,(tx["txId"],tx["resultLeaf"],f["steps"][0]["nativeRoot"],tx["approvalDigest"]))):
        raise ValueError("message")
    yield "observation",message


if __name__ == "__main__":
    for name,blob in artifacts():
        path = DST / ("identity-"+name+".abi")
        if sys.argv[1:] == ["--write"]:
            path.write_bytes(blob)
        if path.read_bytes() != blob:
            raise ValueError(name)
        print(name,len(blob))
