"""Check the approved CALL against the signed blocks on the local NETWORK schedule."""

from struct import pack, unpack

from eth_hash.auto import keccak

from identity.verify import recover

from .codec import HOUR, NETWORK, START, ZERO, check, h, hx, number, raw, root, word
from .eth_input import CHAIN, check_accounts, params, single_tx
from .transactions import CALL, approval_entries, call_hash, struct_hash, typed_digest

NETWORK_SCHEDULE = bytes.fromhex("0cf20d7e3a6be85fa40b08560c71a8f39b8105225753ef6db42d98c95cf52189")
DIRECT = ("ApproveEthCall(bytes32 proposalId,bytes32 account,uint16 opType,uint16 opVersion,"
          "EthCallApproveBody action,uint64 expiresAt)")
REGISTER = bytes([2])*20
LINE = bytes([0x19])*20
TARGET = bytes([0x29])*20
TARGET_CODE = bytes.fromhex("c56073f1861dd07bc2a7d9ac0f962cfbe7ce62e245c0bab22fa8d0e54c5d27eb")


def proposals(rows, roster):
    create_id, creator, create = single_tx(rows, 440, "01080002")
    _, payer, approve = single_tx(rows, 441, "01090002")
    _, executor, execute = single_tx(rows, 442, "010c0002")
    check(creator == payer == executor, "NETWORK transaction signer")
    proposal = h("ObjectId.v1", create_id, 0, 0x010b)
    check(execute == approve[:32] == proposal, "proposal reference")
    issuer, expiry, op, version = unpack(">32sQHH", create[:44])
    check(issuer == h("SystemAccount.v1", keccak(b"NETWORK")) and (op, version) == (0x0d03, 1)
          and expiry > START + 442*HOUR, "NETWORK account or expiry")
    index = number(create[-4:])
    entries = roster["entries"]
    check(index < len(entries) and creator == raw(entries[index]["account"]), "proposal creator")
    action = create[44:-8]
    message = struct_hash(DIRECT + CALL, proposal, issuer, op, version, call_hash(action), expiry)
    digest = typed_digest(NETWORK, message)
    weight = 0
    previous = ZERO
    for account, index, proof in approval_entries(approve):
        check(previous < account and index < len(entries), "approval order")
        seat = entries[index]
        check(seat["active"] and raw(seat["account"]) == account == recover(digest, proof).rjust(32, b"\0"),
              "direct approval signer")
        previous = account
        weight += seat["weight"]
    check(weight == roster["x"] == roster["w"] == 540000, "NETWORK weight")
    return proposal, issuer, action


def call_entry(rows, roster, rules):
    proposal, issuer, action = proposals(rows, roster)
    calldata = keccak(b"increment()")[:4]
    digest = keccak(calldata)
    before, notice, window, seq = 0, 604800, 86400, 0
    expected = pack(">20s20s20s32s16sBQ32sI4sQIIQ", LINE, LINE, TARGET, TARGET_CODE, bytes(16),
                    0, 100000, digest, 4, calldata, before, notice, window, seq)
    check(expected == action, "CALL fields")
    policy = b"".join(rules[k] for k in (0x0503, 0x0504, 0x0505, 0x0506, 0x0643, 0x0644, 0x0645))
    check(policy == pack(">6HQ", 2, 3, 1, 2, 1, 2, 604800000), "NETWORK policy")
    rule = h("ProtocolRule.v1", keccak(b"NETWORK"), keccak(policy))
    payload = b"".join([keccak(b"6529.OutboxCall.v1"), LINE.rjust(32, b"\0"), TARGET.rjust(32, b"\0"),
                        TARGET_CODE, word(0), word(0), word(100000), digest, word(0)])
    end = (START + 442*HOUR)//1000 + notice + window
    entry = h("OutboxEntry.v1", NETWORK, CHAIN, 0, 3, issuer, rule, LINE.rjust(32, b"\0"), seq, 1,
              keccak(payload), before, notice, end, proposal, REGISTER.rjust(32, b"\0"))
    return dict(index=0, issuerKind=3, issuer=hx(issuer), policyHash=hx(rule), line=hx(LINE), seq=seq,
                kind=1, dataHash=hx(keccak(payload)), notBefore=before, noticeSec=notice, expiresAt=end,
                origin=hx(proposal), register=hx(REGISTER), entryId=hx(entry), payload=hx(payload),
                count=1, prevExpiresAt=0, siblings=[], root=hx(root("OutboxRoot.v2", [entry])))


def check_network(data, states, roster):
    rows = {b["slot"]: b for b in data["blocks"]}
    rules = params(data)
    check(number(rules[0x120e]) == CHAIN and number(rules[0x0f46]) == 2, "register parameters")
    check_accounts(rows, states, roster, rules, [(2, 6, 1)], max(states)+1)
    expected = call_entry(rows, roster, rules)
    entry, = data["entries"]
    check(data["outboxIds"] == [expected["entryId"]] and entry == expected, "NETWORK outbox")
