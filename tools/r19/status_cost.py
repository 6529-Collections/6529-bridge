"""Rehearse the finite Sepolia pilot on a fresh, isolated Anvil.

No endpoint or signer option. A new Anvil instance simulates the destination
chain ID. We recheck local receipts and storage under that instance's roots.
Those checks do not establish remote finality or real testnet gas usage.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import sleep

from eth_abi import decode, encode
from eth_hash.auto import keccak
import rlp
from trie import HexaryTrie

from reader.codec import check
from .annual_cost_claims import NATIVE_TYPES, result_types
from .annual_cost_local import artifact
from .compact import PACKAGE, pin
from .compact_cost import tx_record
from .daily_cost import simulated_sepolia, hx
from .sepolia import ROOT, calldata, raw
from .validator_window import parse_record

CHAIN = 11155111
START = "aca550111eddf6d5ca833570c5dfb43aed29b32535875a60a70286ef19782e0c"
PROOFS = "8461a1aff6c3f8af336d9c78a79a17c6430ada118644b0f766940ee20d9185bb"
PIN = raw("0xae7ba119e6e681fc0d5568ed6a6c413843d0d28ae1c8e42e8a0e91ccc53e20a1")
BEFORE = raw("0x197906b575cb4df72db2ad0a2f9140b34f4c95206459a4f49a1757bf69561b2c")
END = raw("0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0")
SUBJECT = raw("0x940a0704c52a8f434ac3bf7fa23e2135d8747c59")
PRINCIPAL = raw("0xad87ebe496a9a9c5d7b32b38868f0ce869ddc381d8182c4af984b19ea00e8204")
OBS = "(bytes32,int128,int128,int128,uint32,uint64,uint64)"
VALUES = (PRINCIPAL,36,17,17,20752,24540,24540)
DOMAIN = keccak(b"6529.RecordedStatus.v1")


def fixed(name, digest, types):
    data=(ROOT/"fixtures/r19/state"/name).read_bytes()
    check(sha256(data).hexdigest()==digest, "different evidence")
    result=decode(types,data)
    check(encode(types,result)==data, "noncanonical evidence")
    return result


def inputs():
    start, initial, update=fixed("prooflive-link.abi",START,PACKAGE)
    encoded, wallet, _, _, p, leaf = fixed("prooflive.abi", PROOFS, NATIVE_TYPES)
    record=parse_record(encoded,start[6][0])
    check((record.root,record.height,record.epoch,record.slot,record.rule)==(END,1855,232,1856,7)
          and initial[1][2]==1743 and raw(wallet)==SUBJECT,"different network, wallet or checkpoint")
    proof=((p[3],p[4]),p[6],p[7],p[8],(p[0],p[1],*leaf))
    return start,initial,update,proof,keccak(encoded[-576:])


def digest(app,source):
    return keccak(encode(["bytes32","uint256","address","address","bytes32","bytes32","address",OBS],
                         [DOMAIN,CHAIN,app,source,PIN,END,SUBJECT,VALUES]))


def check_receipt(rpc, receipt, tx):
    block=rpc("eth_getBlockByHash",receipt["blockHash"],False)
    tid=receipt["transactionHash"]
    check(block["transactions"]==[tid] and receipt["transactionIndex"]=="0x0" and
          block["hash"]==receipt["blockHash"] and block["number"]==receipt["blockNumber"] and
          receipt["from"]==tx["from"] and receipt["to"]==tx.get("to") and receipt["status"]=="0x1",
          "different local receipt")
    wire=raw(rpc("eth_getRawTransactionByHash",tid))
    check(keccak(wire)==raw(tid) and wire[0]==2 and int(receipt["type"],16)==2,"expected type-2 payment")
    fields=rlp.decode(wire[1:])
    check((int.from_bytes(fields[0],"big"),fields[5],fields[6],fields[7])==
          (CHAIN,raw(tx["to"]) if "to" in tx else b"",b"",raw(tx["data"])),"wrong destination or payload")
    logs=[[raw(e["address"]),list(map(raw,e["topics"])),raw(e["data"])] for e in receipt["logs"]]
    check(all(e["blockHash"]==block["hash"] and e["transactionHash"]==tid and int(e["logIndex"],16)==i
              and not e.get("removed") for i,e in enumerate(receipt["logs"])), "wrong event sequence")
    rec=b"\x02"+rlp.encode([1,int(receipt["cumulativeGasUsed"],16),raw(receipt["logsBloom"]),logs])
    for name, payload in (("transactionsRoot",wire),("receiptsRoot",rec)):
        trie=HexaryTrie({})
        trie[rlp.encode(0)]=payload
        check(trie.root_hash==raw(block[name]),"different local "+name)
    return logs


def storage(rpc, app, expected):
    """Resolve slot 0 via EIP-1186 and verify both Patricia paths."""
    block=rpc("eth_getBlockByNumber","latest",False)
    key=bytes(32)
    path=rpc("eth_getProof",app,[hx(key)],block["number"])
    account=HexaryTrie.get_from_proof(raw(block["stateRoot"]),keccak(raw(app)),
                                     [rlp.decode(raw(n)) for n in path["accountProof"]])
    nonce,balance,root,code=rlp.decode(account)
    check(nonce and not balance and root==raw(path["storageHash"]) and
          code==keccak(raw(rpc("eth_getCode",app,block["number"])))==raw(path["codeHash"]),
          "wrong local account")
    item,=path["storageProof"]
    value=HexaryTrie.get_from_proof(root,keccak(key),[rlp.decode(raw(n)) for n in item["proof"]])
    check(int(item["key"],16)==0 and rlp.decode(value)==expected.lstrip(b"\0") and
          int(item["value"],16)==int.from_bytes(expected,"big") and
          raw(rpc("eth_getStorageAt",app,hx(key),block["number"]))==expected, "wrong local observation")
    return dict(blockHash=block["hash"],stateRoot=block["stateRoot"],account=app,codeHash=hx(code),
                slot=hx(key),value=hx(expected),accountNodes=len(path["accountProof"]),storageNodes=len(item["proof"]))


def run(artifacts, *, split=False):
    helper=artifact(artifacts,"LinkProofs","LinkProofs")
    feed=artifact(artifacts,"NativeStatus","SepoliaNativeReplay")
    app=artifact(artifacts,"NativeStatus","NativeStatus")
    start,initial,update,proof,state=inputs()
    check(pin(start,initial,keccak(raw(helper["deployedBytecode"]["object"])))==PIN,"wrong runtime")
    with simulated_sepolia() as rpc:
        check(rpc("eth_chainId")==hex(CHAIN) and rpc("eth_blockNumber")=="0x0", "expected fresh local chain")
        accounts=rpc("eth_accounts")
        bills=[]
        def call(to, contract, method, *args):
            data=calldata(contract,method,*args)
            return decode(result_types(contract,method),raw(rpc("eth_call",{"to":to,"data":data},"latest")))[0]

        def issue(label, data, seat=0, to=None, preview=None):
            check(rpc("eth_chainId")==hex(CHAIN) and rpc("web3_clientVersion").lower().startswith("anvil")
                  and len(raw(data)) <= (49152 if to is None else 131072),"wrong local chain or length")
            tx=dict(data=data,gas=hex(16_000_000),value="0x0")
            tx["from"]=accounts[seat]
            if to:
                tx["to"]=to
            answer=raw(rpc("eth_call",tx,"latest"))
            if preview is not None:
                other={**tx,"from":accounts[preview]}
                check(seat!=preview and raw(rpc("eth_call",other,"latest"))==answer, "different relay preview")
            tid=rpc("eth_sendTransaction",tx)
            for _ in range(100):
                receipt=rpc("eth_getTransactionReceipt",tid)
                if receipt:
                    break
                sleep(0.02)
            check(receipt and receipt["transactionHash"]==tid,"missing local receipt")
            logs=check_receipt(rpc,receipt,tx)
            entry=tx_record(receipt,label,data)
            bills.append(entry)
            if to is None:
                deployed=receipt["contractAddress"]
                check(0<len(answer)<=24576 and raw(rpc("eth_getCode",deployed,"latest"))==answer,"wrong runtime")
                entry.update(runtimeHash=hx(keccak(answer)),runtimeBytes=len(answer))
                return deployed
            check(receipt["contractAddress"] is None,"unexpected deployment")
            return answer,logs

        reader=issue("LinkProofs",helper["bytecode"]["object"])
        source=issue("SepoliaNativeReplay",calldata(feed,"constructor",start,initial,reader))
        target=issue("NativeStatus",calldata(app,"constructor",source))
        check(call(source,feed,"bootstrap")==PIN and call(source,feed,"latest")[1]==BEFORE
              and call(target,app,"source")==source and call(target,app,"digest")==bytes(32),"wrong pilot")
        if split:
            issue("advance",calldata(feed,"advance",update),1,source,preview=2)
        data=calldata(app,"record",b"" if split else update,proof)
        stored,events=issue("record",data,2,target,preview=1)
        check(stored==digest(target,source)==call(target,app,"digest") and call(target,app,"read",proof)==VALUES,
              "wrong historical values")
        topic=keccak(("Recorded(bytes32,bytes32,address,"+OBS+")").encode())
        check(events[-1]==[raw(target),[topic,END,stored,SUBJECT.rjust(32,b"\0")],encode([OBS],[VALUES])],
              "wrong application event")
        latest=call(source,feed,"latest")
        check(latest[:6]==(start[6][0],END,state,232,1856,1855) and latest[7]==7, "wrong final checkpoint")
        for to,body,reason in [(target,data,"AlreadyStored()"),(source,calldata(feed,"advance",update),"BadSequence()")]:
            rpc("eth_call",{"from":accounts[1],"to":to,"data":body},"latest",expected_error=hx(keccak(reason.encode())[:4]))
        evidence=storage(rpc,target,stored)
        return dict(localOnly=True,simulatedChainId=CHAIN,split=split,root=hx(END),state=hx(state),bootstrap=hx(PIN),
                    gas=sum(b["gas"] for b in bills),receipts=bills,publication=evidence)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path)
    ap.add_argument("--artifacts",type=Path,default=ROOT/"work/foundry-out")
    options=ap.parse_args()
    results=[run(options.artifacts,split=s) for s in (False,True)]
    check(results[0]["publication"]["value"]==results[1]["publication"]["value"],"different observation")
    with options.output.open("x") as out:
        json.dump(results,out,indent=2)
    for r in results:
        print("separate" if r["split"] else "atomic",r["gas"],[(b["action"],b["gas"],b["size"]) for b in r["receipts"]])
