"""Reproduce the isolated trial 02 native handover from its frozen public inputs.

The old client signs the registration in the ordinary block. Its extra state
write at slot 264 is experimental. Both sender accounts belong to local Anvil.
The signature and vote checks in BlsWindow must pass before exporting the proof.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import blob, check, num, parse, u
from . import native_relay as wire
from .daily_cost import chain, hx
from .native_delivery import LATEST, receipt_events
from .sepolia import ROOT
from .shs_archive import entries, frames
from .shs_cost import Lab
from .shs_fixture import OPENINGS, REGISTERED_HEAD, REGISTERED_MANIFEST, keys
from .shs_frames import package
from .shs_frontier import REGISTERED_ANCHOR, REGISTERED_PREFIX_SHA, REGISTERED_SUFFIX_SHA, idle_context
from .shs_links import make
from .shs_prefix import LAYOUT, save
from .validator_window import parse_record

HASHES = {
    "profile.json": "104454736d4b9c1e8a8b7e24e321c3ef3db3714ec6b1e6a8a3847a4ce65cdd18",
    "blocks.bin": "6618b05889d5907695cb449cbc7e7405704f2d8828896321d058d00b53ed0c70",
    "handover.json": "19b7b7a8d79c3ae0dcffae6c852980a4418ccfeae79844ca74f929a9573a64a4",
    "manifest.json": "64d42a163fcc7297012e248f601e7ca043f46608d1195dfbd381af8682e07ccf",
    "rosters.json": "70b8bcc9c5243ff84b439b069ac69a30ed1b717d091566bc7375383315843bf3",
    "states.json": "074d43b9a9528d743c764e7d8d379f6f239fffa357d2da5530ffb013d1b16ffb",
    "suffix.json": REGISTERED_SUFFIX_SHA,
}


def fixed(path):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == HASHES[path.name], "wrong trial input " + path.name)
    return data


def record(batch, states, height):
    raw, fields = batch[height-1][:2]
    row = states[height]
    end = 422 + 25 * num(raw[322:326])
    header, context = raw[4:end], idle_context(raw[end:])
    data = u(height//8) + u(fields[3]) + blob(row["root"]) + header + blob(row["state"],576)
    rec = parse_record(data, fields[0])
    check(rec.slot == rec.height == row["slot"] == row["height"] == height and rec.fields == blob(row["fieldsHash"]),
          "different prior header")
    return rec, header, context


def registration(batch, states, hand, trial):
    auth = hand["authorization"]
    rec, _, _ = record(batch, states, 264)
    effective = u(20747, 4)
    key = bytes.fromhex("0c28") + effective
    check(rec.root == blob(auth["root"]) and blob(auth["key"],6) == key, "wrong fixing block or key")
    proof = blob(auth["stateProof"], None)
    cfg, grant, opens = trial["config"], trial["grant"], trial["openings"]
    value = (bytes.fromhex("0c280001") + blob(cfg["pin"]) + blob(grant["roster_root"]) +
             blob(grant["pin"]) + blob(opens["pin"]) + u(len(grant["rows"]),4) + u(288) + u(352))
    # Record.value verifies and consumes the four-byte family and version.
    check(rec.value(key,proof) == value[4:] and value == blob(auth["value"],152), "wrong registration")
    roster = rec.value(bytes.fromhex("0c17")+effective, blob(auth["nextRosterProof"],None))
    check(roster[:32] == blob(grant["roster_root"]), "wrong next roster")
    later, _, _ = record(batch,states,280)
    seen = hand["realized"]
    view = later.value(bytes.fromhex("0c1a"), blob(seen["stateProof"],None))
    check(later.root == blob(seen["root"]) and len(view)==145
          and view[81:121] == u(33) + rec.root, "wrong realization")
    return proof


def replay(lab, initial, rosters, batch, states, hand, trial, registration_proof):
    name = "BlsWindow"
    def read(method, *args):
        return lab.call(name,method,*args)
    def post(method, *args, seat=0):
        lab.push(name,method,*args,seat=seat)
        bill = lab.receipts[-1]
        bill["events"] = receipt_events(lab.rpc("eth_getTransactionReceipt",bill["tx"]))
        return bill["events"]

    post("constructor", REGISTERED_ANCHOR, initial, bytes(32))
    check(read("grantPin") == bytes(32) and read("bootstrap") == REGISTERED_ANCHOR, "wrong deployment mode")
    post("openRoster",20746,entries(rosters[0]),seat=1)
    for begin, end in zip([0,*range(12,277,12),279,280], [*range(12,277,12),279,280,287], strict=True):
        events = post("relay",batch[begin:end],seat=1+begin//12%2)
        check([e for e in events if e[0]=="relayed"] ==
              [("relayed",i,i,states[i]["root"]) for i in range(begin+1,end+1)], "different old history")
        check(read("head") == blob(states[end]["root"]) and read("mix")==blob(states[end]["randaoMix"]),
              "different old branch")
        if end == 279:
            check(read("authorized",20747)==bytes(32) and decode(LATEST,read("latest"))[3]<264, "early enrollment")
        if end == 280:
            check(("final",33,states[264]["root"],264) in events and
                  ("authorized",20747,rosters[1]["root"],states[264]["root"]) in events,"missing old authority")
    root,epoch,slot,height,rule,_ = decode(LATEST,read("latest"))
    check((root,epoch,slot,height,rule)==(blob(states[264]["root"]),33,264,264,1), "expected old finalized fix")
    check(read("head")==REGISTERED_HEAD and read("authorized",20747)==blob(rosters[1]["root"]), "unready prefix")
    post("openRoster",20747,entries(rosters[1]),seat=2)
    for e in (34,35):
        included = [i for i,r in enumerate(rosters[0]["entries"])
                    if decode(["bool"],read("seen",e,blob(r["keyId"])))[0]]
        check(included==hand["participation"][str(e)], "different participation")
    for e in (35,36,37):
        check(read("initialSeed",e)==blob(hand["seedMix"][str(e)]), "different seed")
    config,day,heads=decode(OPENINGS,trial)
    check(read("config")==encode([OPENINGS[0]],[config]), "different config")
    init=(ROOT/"fixtures/r19/lean-xmss/init.bin").read_bytes()
    lab.push("TrialDuties","constructor",lab.addresses[name],bytes(32),day,heads,init,registration_proof)
    check(lab.call("TrialDuties","manifest")==REGISTERED_MANIFEST,"different derived manifest")
    ffg,=decode([wire.FFG],read("finality"))
    check(ffg[3]==(33,root) and ffg[-1]==34,"different retained checkpoint")
    return ffg


def build(source, artifacts):
    profile, states, rosters, hand, manifest = [parse(fixed(source/(name+".json"))) for name in
                                               ("profile","states","rosters","handover","manifest")]
    initial=wire.start(profile)
    check(wire.pin(initial)==REGISTERED_ANCHOR and initial[2]==blob(states[0]["root"])
          and entries(profile["firstRoster"])==entries(rosters[0]),"wrong trial bootstrap")
    archive=source/"blocks.bin"
    check(keccak(fixed(archive))==blob(hand["blocksKeccak"]), "different archive")
    batch=frames(archive,[s["state"] for s in states[1:]])
    check(len(batch)==287 and len(rosters)==2, "wrong trial duration")
    prefix=encode(LAYOUT,[initial,*map(entries,rosters),batch])
    check(sha256(prefix).hexdigest()==REGISTERED_PREFIX_SHA,"wrong BLS prefix")
    trial=keys(manifest,registered=True)
    proof=registration(batch,states,hand,manifest)
    rec, header, context=record(batch,states,287)
    with chain() as rpc:
        lab=Lab(rpc,artifacts)
        bits,prev,justified,final,prev_weight,curr_weight,oldest=replay(lab,initial,rosters,batch,states,hand,trial,proof)
    parent=dict(**states[287],rule=rec.rule,parent=hx(header[56:88]),header=hx(header),network=hx(rec.network),
                timeMs=rec.native_ms,stateCommitment=hx(header[216:248]),context=hx(context),
                seedMix=hand["seedMix"]["35"],bits=bits,prevJustifiedEpoch=prev[0],prevJustifiedRoot=hx(prev[1]),
                justifiedEpoch=justified[0],justifiedRoot=hx(justified[1]),finalizedEpoch=final[0],
                finalizedRoot=hx(final[1]),prevTargetWeight=prev_weight,currTargetWeight=curr_weight)
    targets={str(e):states[e*8]["root"] for e in (33,34,35)}
    check(targets==hand["targets"],"different targets")
    doc=dict(profile="registered-shs-trial-02",bootstrap=hx(REGISTERED_ANCHOR),activation=hx(initial[1]),
             network=hx(rec.network),scheduleRoot=hx(initial[4][-1]),genesis=hx(initial[2]),
             genesisFilesRoot=hx(initial[0]),historySha256=HASHES["blocks.bin"],cutoverSlot=288,
             firstDay=20746,slotsPerDay=288,slotsPerEpoch=8,voteInclusionEpochs=2,schedule=list(map(hx,initial[4])),
             prefixAbiSha256=REGISTERED_PREFIX_SHA,parent=parent,oldestEpoch=oldest,targets=targets,
             seedMix=hand["seedMix"],participation=hand["participation"],rosters=rosters,
             finalized=dict(epoch=33,height=264,slot=264,root=hx(final[1]),seenAtHeight=280))
    data=fixed(source/"suffix.json")
    check(keccak(fixed(source/"profile.json"))==blob(parse(data)["prefix_pin"])==blob(hand["profileKeccak"]), "different trial parent")
    extra=encode(["bytes","bytes"],[blob(hand["authorization"]["nextRosterProof"],None),blob(hand["realized"]["stateProof"],None)])
    outputs=dict(prefix=prefix,registration=proof,handover=extra,trial=trial,suffix=package(doc,data,prefix,registered=True),
                 links=make(prefix,parse(data)))
    return doc,lab.receipts,outputs


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source",type=Path)
    ap.add_argument("output",type=Path)
    ap.add_argument("--artifacts",type=Path,default=ROOT/"work/foundry-out")
    ap.add_argument("--fixtures",type=Path)
    args=ap.parse_args()
    doc,receipts,outputs=build(args.source,args.artifacts)
    args.output.mkdir(exist_ok=True)
    for key,data in outputs.items():
        name=key+"-02.abi"
        print(name,len(data),sha256(data).hexdigest())
        save(args.output/name,data)
        if args.fixtures:
            save(args.fixtures/name,data)
    for name,value in (("accepted02.json",doc),("receipts02.json",receipts)):
        save(args.output/name,(json.dumps(value,indent=2,sort_keys=True)+"\n").encode())


if __name__=="__main__":
    main()
