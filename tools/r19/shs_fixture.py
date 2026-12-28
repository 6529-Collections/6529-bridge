"""Validate a frozen synthetic native SHS manifest and prepare the local ABI.

Only public rehearsal inputs are consumed. The configuration, roster assignment
and reveal-chain commitments were fixed before the duty signatures were made.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from eth_abi import encode, decode
from eth_hash.auto import keccak

from reader.codec import check
from .sepolia import raw
from .shs_prefix import HEAD, save

CONFIG = "(bytes32,bytes32,bytes32,uint64,uint16,uint16)"
GRANT = "(bytes32,uint64,uint64,bytes[3])"
DAY = f"(uint32,bytes32,{GRANT}[])"
OPENINGS = [CONFIG,DAY,"bytes32[]"]
DOCUMENT = "0bc3bb963ec6eabce29aa6775412cd2eaf4a0604d00fbfd1cac8dbe1db699744"
MANIFEST = raw("0x6a4c2b8ab847b747fa6c665e96674d6e50bd755d90589bb91d34b02889849cbc")
REGISTERED_HEAD = raw("0x33f63820141d0da556b2e48a998e04753891f7349d562844e3ca3c71588c1a1c")
REGISTERED_MANIFEST = raw("0x2cdb6f603a1648abd92dd3285b197933aee1882f47597e6725558f045a3b9371")


def tagged(name, types, args):
    return keccak(encode(["bytes32", *types],[keccak(name.encode()), *args]))


def keys(value, *, registered=False):
    trial, head, expected = (2, REGISTERED_HEAD, REGISTERED_MANIFEST) if registered else (1, HEAD, MANIFEST)
    check(value["format"]=="native-shs-subset-v1" and value["synthetic"] is True and
          value["wire_version"]==1 and value["trial_id"]==trial and raw(value["parent"])==head,"different trial")
    c = value["config"]
    config = (raw(c["network"]),raw(c["activation"]),raw(c["schedule_root"]),c["cutover_slot"],
              c["domain_version"],c["suite_id"])
    cfg = tagged("6529.NativeShsConfig.v1",["bytes32"]*3+["uint64","uint16","uint16"],config)
    check(cfg == raw(c["pin"]) and config[3:] == (288,1,1), "different clock or scheme")
    d = value["grant"]
    grants, heads, rows = [], [], []
    public = set()
    for index, g in enumerate(d["rows"]):
        role_keys = tuple(raw(g[role]) for role in ("vote","proposal","randao"))
        check(g["index"]==index and all(len(k)==40 and any(k) for k in role_keys),"different key encoding")
        public.update(role_keys)
        record = (raw(g["key_id"]),g["first_slot"],g["slot_count"],role_keys)
        check(record[1:3]==(288,64) and (not grants or grants[-1][0]<record[0]),"wrong assignment")
        grants.append(record)
        heads.append(raw(g["opening_head"]))
        rows.append(tagged("6529.NativeShsGrant.v1",["bytes32","uint64","uint64"]+["bytes32"]*3,
                           [*record[:3],*map(keccak,role_keys)]))
    check(len(public)==3*len(rows) and len(rows)>0 and d["day"]==20747,"wrong key set")
    day=(d["day"],raw(d["roster_root"]),tuple(grants))
    grant=tagged("6529.NativeShsDay.v1",["bytes32","uint32","bytes32","bytes32[]"],[cfg,*day[:2],rows])
    check(grant==raw(d["pin"]),"different grant")
    opening=value["openings"]
    check((opening["first_epoch"],opening["epochs"])==(36,8),"wrong opening window")
    opening_pin=tagged("6529.TrialOpenings.v1",["bytes32","uint64","uint64","bytes32[]"],[grant,36,8,heads])
    check(opening_pin==raw(opening["pin"]),"different opening head")
    pin=tagged("6529.TrialManifest.v1",["bytes32"]*4+["uint16"],[cfg,grant,opening_pin,head,1])
    check(pin==expected==raw(value["manifest_pin"]),"unexpected native trial")
    data=encode(OPENINGS,[config,day,heads])
    check(encode(OPENINGS,decode(OPENINGS,data))==data,"encoding")
    return data


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    data=args.manifest.read_bytes()
    check(sha256(data).hexdigest()==DOCUMENT,"different frozen manifest")
    encoded=keys(json.loads(data))
    save(args.output,encoded)
    print(len(encoded),sha256(encoded).hexdigest())
