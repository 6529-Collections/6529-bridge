"""Read-only verification of one synthetic payment receipt. No bridge call interface."""
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from eth_hash.auto import keccak

EVIDENCE = Path(__file__).with_name("execution-v2.json")
PIN = "f469f7d028cf89b004cf7a21bbb569d681bc0eb98c6cff07ac31bd28eca69ca9"
ANCHOR = bytes.fromhex("f0b61a8005cf37d9b0481ac61ad9e2da4c75b8ffb5444fabadbabb7b61552cd7")
TIP = bytes.fromhex("d5a33c7b3dda2129904a3fda1348895e2cbba2d12d70df2b265bb236ea453efc")
TX = bytes.fromhex("57f659bc17cab6f6d3d5a7919b8131cad84660bfcf552d313573f26ac5ab9382")
LEAF = bytes.fromhex("6af0ea9acf64591530abf9e3bc1669dc5483f0d1e1ba4c61c42db85c7ce3a61d")
Z, NET, DAY, UNIT = bytes(32), bytes([7])*32, 20769, 10**18
SIG = 7856


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def b(s):
    check(s.startswith("0x"), "hex")
    return bytes.fromhex(s[2:])


def u(x, size=8):
    return x.to_bytes(size, "big")


def w(x):
    return u(x, 32)


def n(data):
    return int.from_bytes(data, "big")


def sha(data):
    return sha256(data).digest()


def h(tag, *parts):
    return keccak(keccak(tag.encode()) + b"".join(parts))


def root(tag, leaves):
    level = leaves
    while len(level) > 1:
        level = [h("6529.MerkleNode.v1", *level[i:i+2]) if i+1 < len(level) else level[i]
                 for i in range(0, len(level), 2)]
    return h(tag, w(len(leaves)), level[0] if level else Z)


@lru_cache(maxsize=1)
def binary():
    openssl = os.getenv("OPENSSL") or shutil.which("openssl")
    if not openssl and os.name == "nt" and shutil.which("git"):
        candidate = Path(shutil.which("git")).resolve().parents[1]/"usr"/"bin"/"openssl.exe"
        if candidate.is_file():
            openssl = str(candidate)
    check(openssl and Path(openssl).is_absolute(), "set OPENSSL to OpenSSL with SLH-DSA support")
    return openssl


@lru_cache(maxsize=256)
def slh(pk, msg, sig):
    check(len(pk) == len(msg) == 32 and len(sig) == SIG, "signature dimensions")
    openssl = binary()
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)
        (path/"pk").write_bytes(bytes.fromhex("3030300b0609608648016503040314032100") + pk)
        (path/"msg").write_bytes(msg)
        (path/"sig").write_bytes(sig)
        r = subprocess.run([openssl, "pkeyutl", "-verify", "-rawin", "-pubin", "-keyform", "DER",
                            "-inkey", "pk", "-in", "msg", "-sigfile", "sig"],
                           cwd=temp, timeout=10, capture_output=True)
        check(r.returncode == 0 and r.stdout.strip() == b"Signature Verified Successfully", "SLH signature")


def recover(tx, sig):
    """Recover the public secp256k1 signer of the EIP-712 transaction."""
    p = 2**256 - 2**32 - 977
    order = 0xfffffffffffffffffffffffffffffffebaaedce6af48a03bbfd25e8cd0364141
    base = (0x79be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798,
            0x483ada7726a3c4655da4fbfc0e1108a8fd17b448a68554199c47d08ffb10d4b8)

    def add(a, c):
        if not a or not c:
            return a or c
        x, y = a
        j, k = c
        if j == x and (k+y) % p == 0:
            return None
        slope = (3*x*x*pow(2*y, -1, p) if x == j else (k-y)*pow(j-x, -1, p)) % p
        z = (slope*slope - x - j) % p
        return z, (slope*(x-z) - y) % p

    r, s, v = n(sig[:32]), n(sig[32:64]), sig[64]
    check(0 < r < order and 0 < s <= order//2 and v in (27, 28), "wallet signature")
    y = pow(r**3+7, (p+1)//4, p)
    check((y*y - r**3 - 7) % p == 0, "wallet point")
    point = (r, y if y % 2 == v-27 else p-y)
    a, c = s*pow(r, -1, order) % order, -n(tx)*pow(r, -1, order) % order
    public = None
    for i in reversed(range(256)):
        public = add(public, public)
        if a >> i & 1:
            public = add(public, point)
        if c >> i & 1:
            public = add(public, base)
    check(public is not None, "wallet key")
    return keccak(w(public[0])+w(public[1]))[-20:]


def member(encoded, fields, words, key):
    """Canonical StateProof v1 membership in an already linked native block."""
    data = b(encoded)
    compact = b"".join(x[-{2:4, 3:8, 4:8, 5:8, 14:8}.get(i, 32):]
                       for i, x in enumerate(words) if i)
    prefix = bytes.fromhex("411400010001") + fields + compact
    check(data.startswith(prefix), "proof header")
    data = data[len(prefix):]
    registration = key[0] == 12
    tag = "6529.RegistrationRoot.v1" if registration else "6529.AppStateRoot.v1"
    check(data[0] == 1 + registration and h(tag, w(n(data[1:9])), data[9:41]) == words[6+registration],
          "proof root")
    check(data[41:].startswith(u(len(key), 4) + key + b"\x01"), "member key")
    j = 46 + len(key)
    length = n(data[j:j+4])
    value = data[j+4:j+4+length]
    tail = data[j+4+length:]
    depth, bitmap = n(tail[:2]), n(tail[4:36])
    check(value[:4] == key[:2] + b"\0\1" and tail[2:4] == b"\1\0" and depth <= 256
          and bitmap % (1 << (256-depth)) == 0 and bitmap.bit_count() == n(tail[36:40])
          and len(tail) == 40 + bitmap.bit_count()*32, "member encoding")
    path = h("6529.StatePath.v1", key)
    current = h("6529.StateLeaf.v1", path, keccak(value))
    j = 40
    for bit in range(256-depth, 256):
        sibling = Z
        if bitmap >> bit & 1:
            sibling = tail[j:j+32]
            check(sibling != Z, "empty sibling")
            j += 32
        pair = (sibling, current) if n(path) >> bit & 1 else (current, sibling)
        current = h("6529.StateNode.v1", *pair)
    check(current == data[9:41], "membership")
    return value[4:]


class Registry:
    def __init__(self, genesis):
        self.active, self.pending, self.nonces, self.used = {}, {}, {}, set()
        self.day = DAY-1
        for anchor in genesis["anchors"]:
            user, key, head = map(b, (anchor["account"], anchor["root"], anchor["statement"]))
            check(key not in self.used and user not in self.active, "anchor")
            self.active[user] = key, Z, head, 0, {}
            self.used.add(key)
            self.nonces[user] = 0
        for grant in genesis["grants"]:
            self.apply(grant)
        self.advance()

    def advance(self):
        self.active.update(self.pending)
        self.pending.clear()
        self.day += 1

    def apply(self, encoded):
        data = b(encoded)
        body = data[:182]
        user, kind, seat, key = body[42:74], body[9], body[118:150], body[150:]
        master, control, head, seq, seats = self.pending.get(user, self.active[user])
        check(kind in (2, 4) and (kind == 2) == (seat != Z) and key not in self.used and key != Z
              and body[:118] == b"6529PQ01\1"+bytes([kind])+NET+user+head+u(seq+1)+u(self.day+1, 4),
              "grant link")
        new = sha(b"6529.PQAuthority.v1"+body)
        slh(master, new, data[182:182+SIG])
        slh(key, sha(b"6529.PQPossession.v1"+body), data[182+SIG:])
        self.used.add(key)
        self.pending[user] = (master, key if kind == 4 else control, new, seq+1,
                              seats | {seat:key} if kind == 2 else seats)

    def commitment(self):
        def pack(keys):
            master, control, head, sequence, seats = keys
            return master+control+head+u(sequence)+u(len(seats))+b"".join(k+seats[k] for k in sorted(seats))
        raw = b"6529.PQAuthorityState.SLH-DSA-SHA2-128s.v1"+NET+u(DAY,4)+u(self.day,4)+u(len(self.active))
        for user, keys in sorted(self.active.items()):
            raw += user+u(self.nonces[user])+pack(keys)
            raw += b"\1"+pack(self.pending[user]) if user in self.pending else b"\0"
        return sha(raw+u(len(self.used))+b"".join(sorted(self.used)))

    def authorize(self, user, item, operation, field):
        _, key, head, _, _ = self.active[user]
        nonce = self.nonces[user]+1
        msg = sha(b"6529.PQControl.SLH-DSA-SHA2-128s.v1"+NET+user+u(self.day,4)+head+u(nonce)+operation)
        c = item["control"]
        check((b(c["network"]), b(c["account"]), c["day"], b(c["head"]), c["nonce"], b(c["operation"]),
               b(c["digest"]), b(item["publicKey"])) == (NET, user, self.day, head, nonce, operation, msg, key),
              "account control")
        slh(key, msg, b(item[field]))
        self.nonces[user] = nonce
        return msg


def payment(step, fields, words, reg):
    tx, = step["transactions"]
    payer, recipient, wallet, asset = map(b, [tx["account"], tx["recipient"], tx["wallet"], tx["asset"]])
    amount, fee, work = int(tx["amount"]), int(tx["feePaid"]), tx["ruUsed"]
    check(amount == UNIT and 0 < fee <= UNIT and 0 < work <= 200000 and
          (tx["count"], tx["index"], tx["code"], tx["detail"]) == (1, 0, 0, 0), "payment")
    # Re-encode this exact transfer profile. No sponsored or delegated transactions.
    now, key = n(words[4]), wallet.rjust(32, b"\0")
    header = (u(1,4)+payer+b"\1"+key+bytes(13)+u(now)+u(now+60000)+b"\0\3\0"
              +u(UNIT,16)+u(200000)+u(10**9,16))
    body = asset+u(amount,16)+b"\1"+recipient+b"\0"
    unsigned = bytes.fromhex("40010001")+NET+header+bytes.fromhex("09010001")+body
    wire = b(tx["wire"])
    signatures = wire[len(unsigned):]
    check(wire.startswith(unsigned) and len(signatures) == 79 and signatures[-4:] == bytes(4)
          and signatures[:10] == bytes.fromhex("00000001000100000041"), "transfer encoding")
    ht = ("TxHeader(uint32 ruleVersion,bytes32 principal,uint8 keyType,bytes32 keyId,bytes32 authRef,"
          "uint32 nonceLane,uint64 nonce,uint64 notBefore,uint64 expiresAt,uint64 ethRefNumber,"
          "bytes32 ethRefHash,uint8 feeMode,bytes32 sponsorRef,uint128 maxFee,uint64 maxWork,uint128 tipPerRU)")
    bt = "BalanceTransferBody(bytes32 assetId,uint128 amount,uint8 recipientKind,bytes32 recipient,bytes32 memo)"
    domain = h("EIP712Domain(string name,string version,bytes32 salt)", keccak(b"6529 Network"), keccak(b"1"), NET)
    hh = h(ht, w(1),payer,w(1),key,Z,Z,Z,w(now),w(now+60000),Z,Z,w(3),Z,w(UNIT),w(200000),w(10**9))
    result = h("BalanceTransfer(TxHeader header,BalanceTransferBody body)"+bt+ht,
               hh, h(bt,asset,w(amount),w(1),recipient,Z))
    txid = keccak(b"\x19\x01"+domain+result)
    check(txid == TX == b(tx["txId"]), "EIP-712 transfer")
    check(recover(txid, signatures[10:75]) == wallet, "wallet recovery")
    check(root("6529.BodySection.v1", [h("6529.TxLeaf.v1",txid,keccak(signatures))]) == b(tx["txsRoot"]),
          "tx signature leaf")
    leaf = h("6529.TxResult.v1", txid, Z,Z,w(fee),w(work))
    check(leaf == b(tx["resultLeaf"]) and root("6529.TxResults.v1",[leaf]) == b(tx["resultsRoot"])
          == b(step["nativeHeader"])[280:312], "execution result")
    before, after = step["before"], step["after"]
    check((int(before["payerBalance"]), int(before["recipientBalance"]), before["nextNativeNonce"],
           before["nextControlNonce"]) == (100*UNIT, 0, 0, 1), "starting amounts")
    check((int(after["payerBalance"]), int(after["recipientBalance"]), after["nextNativeNonce"],
           after["nextControlNonce"]) == (99*UNIT-fee, UNIT, 1, 2), "accounting")
    expected = {
        "payer":(bytes.fromhex("090101")+payer+asset, u(99*UNIT-fee,16)),
        "recipient":(bytes.fromhex("090101")+recipient+asset, u(UNIT,16)),
        "nonce":(bytes.fromhex("0202")+payer+key+bytes(4), u(1)),
        "wallet":(bytes.fromhex("0102")+wallet, payer+b"\1"+keccak(wallet)+u(DAY,4)+b"\0")
    }
    for name,(k,v) in expected.items():
        check(member(tx["proofs"][name], fields, words, k) == v, "payment proof "+name)
    previous = reg.commitment()
    digest = reg.authorize(payer, tx, h("6529.PQNativeTx.v1",txid), "approval")
    check(reg.commitment() == b(tx["registryAfterApproval"]), "approval registry")
    approval = h("6529.PQAccountApproval.v1",NET,payer,previous,reg.commitment(),txid,digest)
    check(approval == b(tx["approvalDigest"]), "approval digest")
    return txid + leaf + b(step["nativeRoot"]) + approval


def block(encoded, words, epoch, parent):
    data = b(encoded)
    check(len(data) == 418+25*n(data[318:322]) and data[:88] == bytes.fromhex("41010001")
          +NET+u(1,4)+u(epoch*2)+u(epoch)+parent, "native parent")
    state = keccak(b"".join(words))
    check(data[216:248] == state, "native state")
    fields = h("6529.BlockHeaderFields.v1", NET, w(1), w(epoch*2), w(epoch), parent,
               data[88:120], keccak(data[120:216]), data[248:280], data[280:312],
               w(n(data[312:316])), w(n(data[316:318])), keccak(data[318:-96]))
    return fields, h("6529.BlockRoot.v1", w(1), state, fields)


def body(step):
    raw, header = b(step["nativeBlock"]), b(step["nativeHeader"])
    check(raw.startswith(bytes.fromhex("41030001")+header), "block framing")
    data = raw[4+len(header):]
    check(len(data) == n(header[312:316]) and data[:4] == bytes.fromhex("41020001")
          and n(data[4:8]) == len(step["bodySections"]), "body framing")
    pos, sections, transfers = 8, [], []
    for section in step["bodySections"]:
        code, count = n(data[pos:pos+2]), n(data[pos+2:pos+6])
        check(code == section["id"] and 0 < count <= 16, "section")
        pos += 6
        items = []
        for _ in range(count):
            size = n(data[pos:pos+4])
            item = data[pos+4:pos+4+size]
            pos += 4+size
            if code == 6:
                transfers.append(item)
                check(len(step["transactions"]) == 1, "transaction count")
            else:
                items.append(h("6529.BodyItem.v1",w(code),keccak(item)))
        digest = root("6529.BodySection.v1",items) if code != 6 else b(step["transactions"][0]["txsRoot"])
        check(digest == b(section["root"]), "section root")
        sections.append(h("6529.BodySectionLeaf.v1",w(code),digest))
    check(pos == len(data) and root("6529.BodyRoot.v1",sections) == header[248:280]
          and transfers == [b(tx["wire"]) for tx in step["transactions"]], "native body")


def roster(rows, reg, day, words, future=False, proof=None, fields=None):
    check(len(rows) == 12, "roster size")
    raw = b"6529.PQRoster.v1\0\1" + u(len(rows),2)
    level, last, active, first = [], Z, 0, 0
    for row in rows:
        key, user, pk = map(b, [row["keyId"],row["account"],row["publicKey"]])
        weight = row["weight"]
        check(user in reg.active, "unknown roster account")
        keys = reg.pending.get(user,reg.active[user]) if future else reg.active[user]
        check(key > last and weight > 0 and keys[4].get(key) == pk, "seat binding")
        last = key
        flags = bytes([row["first"],row["active"],1])
        raw += key+user+u(weight)+flags+pk
        active += weight*flags[1]
        first += weight*flags[0]
        level.append((h("6529.ChainRosterLeaf.v1",key,user,w(weight),w(flags[0]),w(flags[1])),weight))
    while len(level)>1:
        pairs = []
        for (left,a),(right,c) in zip(level[::2],level[1::2]):
            pairs.append((h("6529.MerkleSumNode.v1",left,w(a),right,w(c)), a+c))
        level = pairs + (level[-1:] if len(level)%2 else [])
    top,total = level[0]
    native = h("6529.ChainRosterRoot.v1",w(day),w(len(rows)),top,w(total),w(active),w(first))
    check(native == words[13 if future else 12], "native roster root")
    if proof:
        record = member(proof,fields,words,bytes.fromhex("0c17")+u(day,4))
        check(record[:32] == native and record[64:96] == u(12,4)+u(6,4)+u(total)+u(active)+u(first),
              "registration record")
    return sha(raw)


def certificate(step, target, old_mix):
    rows = step["roster"]
    total = sum(r["weight"] for r in rows)
    draw = n(h("6529.ChainProposer.v1",NET,w(step["slot"]),old_mix)) % total
    for row in rows:
        draw -= row["weight"]
        if draw < 0:
            break
    check(b(row["keyId"]) == b(step["transition"]["proposer"]), "proposer draw")
    tip = sha(target)
    slh(b(row["publicKey"]),h("6529.PQProposal.v1",tip),b(step["proposalSignature"]))
    cert = b(step["certificate"])
    count = n(cert[196:198])
    check(cert[:196] == b"PNC1"+target and len(cert)==198+count*(2+SIG), "certificate target")
    last, signed = -1, 0
    for i in range(198,len(cert),SIG+2):
        index = n(cert[i:i+2])
        check(last < index < len(rows), "vote order")
        slh(b(rows[index]["publicKey"]),tip,cert[i+2:i+2+SIG])
        signed += rows[index]["weight"]
        last = index
    check(3*signed > 2*total and signed == step["signedWeight"] and total == step["totalWeight"], "quorum")
    return tip


def _evidence(data):
    """Check the contents, independently of the file digest used by verify()."""
    g, steps, inclusion = data["genesis"], data["steps"], data["inclusion"]
    check(data["format"] == "6529.local.execution.v1" and b(data["network"]) == NET
          and len(steps)==8, "fixture profile")
    reg = Registry(g)
    issuer = b(g["policy"]["issuer"])
    adapter, domain = bytes([9])*20, bytes([4])*32
    check((b(g["policy"]["adapter"]),b(g["policy"]["domain"])) == (adapter,domain), "receipt route")
    policy = h("6529.PQOutboxPolicy.v1",domain,adapter.rjust(32,b"\0"),issuer)
    prev = g["state"]
    words = list(map(b,prev["stateWords"]))
    rules = h("6529.PQAdjacent.SLH-DSA-SHA2-128s.v1",words[17],policy)
    _, native = block(g["nativeHeader"],words,0,Z)
    current, future = g["roster"], None
    seats = roster(current,reg,DAY,words)
    head, = map(b,g["beaconHeads"])
    mix = h("6529.PQSeed.v1",NET,root("6529.PQHeads.v1",[head]))
    tip = h("6529.PQAnchor.v1",rules,native,reg.commitment(),seats,mix)
    check(tip == ANCHOR == b(g["tip"]) == b(prev["tip"]) and native == b(prev["nativeRoot"])
          and reg.commitment() == b(prev["registry"]), "initial pin")
    for epoch, step in enumerate(steps,1):
        day = DAY+epoch//4
        check(step["before"] == prev and (epoch,epoch*2,day,tip) ==
              (step["epoch"],step["slot"],step["day"],b(step["source"])), "step continuity")
        prev = step["after"]
        words = list(map(b,step["nativeStateWords"]))
        check(len(words)==18 and words[:6] == [keccak(b"6529.State.v2"),NET,w(1),w(epoch),
              w(DAY*86400000+epoch*21600000),w(epoch)] and words[15]==Z, "state clock")
        fields, native = block(step["nativeHeader"],words,epoch,native)
        check(native == b(step["nativeRoot"]) == b(prev["nativeRoot"]), "block root")
        body(step)
        if day != reg.day:
            check(future is not None and day==reg.day+1, "handover")
            current, future = future,None
            reg.advance()
        check(step["roster"]==current and step["rosterProof"], "roster continuity")
        seats = roster(current,reg,day,words,False,step["rosterProof"],fields)
        check(seats==b(prev["rosterRoot"]), "roster commitment")
        check(len(step["transactions"])==len(step["decisions"])==len(step["changes"])==int(epoch==1)
              and len(step["auth"])==int(epoch==4), "unexpected operations")
        for auth in step["auth"]:
            msg = h("6529.PQNativeAuth.SLH-DSA-SHA2-128s.v1",NET,tip,native,issuer,Z)
            check(b(auth["account"])==issuer and b(auth["digest"])==msg
                  and b(auth["publicKey"])==reg.active[issuer][0], "AUTH")
            slh(reg.active[issuer][0],msg,b(auth["signature"]))
        if epoch == 1:
            payload = payment(step,fields,words,reg)
            reg.apply(step["changes"][0])
            d, = step["decisions"]
            check(b(d["payload"]) == payload and b(d["issuer"]) == issuer and d["nonce"]==1
                  and b(d["domain"]) == domain and b(d["adapter"]) == adapter
                  and d["deadline"]==1794641600, "receipt binding")
            uid = h("6529.LocalPaymentReceipt.v1",keccak(payload))
            leaf = h("6529.bridge.message.v1",domain,adapter.rjust(32,b"\0"),w(1),w(d["deadline"]),keccak(payload))
            check(leaf==LEAF==b(d["leaf"]) and uid==b(d["id"]), "receipt leaf")
            reg.authorize(issuer,d,h("6529.PQDecision.v1",policy,uid,leaf),"authorization")
            outbox = root("6529.OutboxRoot.v2",[leaf])
            outbound = h("6529.PQOutbox.v1",outbox,root("6529.PQDecisions.v1",[uid]))
        check(step["fixDays"] == ([day+1] if epoch in (2,6) else []), "fix schedule")
        if epoch in (2,6):
            future = step["nextRoster"]
        check(step["nextRoster"]==(future or []) and bool(step["nextRosterProof"])==bool(future),
              "next roster")
        tomorrow = roster(future,reg,day+1,words,True,step["nextRosterProof"],fields) if future else Z
        check(words[14]==w((day+1-DAY)*8 if future else 0) and (future or words[13]==Z), "fix height")
        opening, = map(b,step["openings"])
        check(h("6529.PQLink.v1",opening)==head, "randomness link")
        head = opening
        old_mix = mix
        mix = h("6529.PQMix.v1",mix,w(epoch),root("6529.PQHeads.v1",[opening]))
        words[15] = outbox
        state = keccak(b"".join(words))
        check(words == list(map(b,step["stateWords"])) and step["stateWords"]==prev["stateWords"]
              and state==b(prev["state"])==b(step["stateCommitment"]) and outbox==b(prev["outboxRoot"])
              and reg.commitment()==b(prev["registry"]), "experimental commitment")
        t = step["transition"]
        check([b(t[x]) for x in ("native","registry","tomorrow","mix","outbox")] ==
              [native,reg.commitment(),tomorrow,mix,outbound], "transition")
        linked = h("6529.PQTransition.v1",native,state,reg.commitment(),tomorrow,mix,outbound,b(t["proposer"]))
        target = b"6529.PQVote.v1\0\1"+NET+rules+u(epoch)+seats+u(epoch-1)+tip+linked
        check(target==b(step["target"]), "vote target")
        tip = certificate(step,target,old_mix)
        check(tip==b(step["tip"])==b(prev["tip"]), "signed tip")
    check(tip == TIP and inclusion["count"] == 1 and inclusion["index"] == 0 and inclusion["path"] == []
          and all(inclusion[k]==step[k] for k in ("target","transition","stateWords"))
          and inclusion["message"]=={k:d[k] for k in ("nonce","deadline","payload","adapter","domain")},
          "receipt inclusion")
    return {"epochs":8,"transaction":TX.hex(),"receipt":LEAF.hex(),"tip":tip.hex(),"evidenceOnly":True}


def verify(raw):
    check(sha(raw).hex()==PIN, "unrecognized transcript")
    return _evidence(json.loads(raw))


if __name__ == "__main__":
    print(json.dumps(verify(EVIDENCE.read_bytes())))
