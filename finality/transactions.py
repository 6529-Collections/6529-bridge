"""EIP-712 identifiers for the two checked schedules' transaction forms."""

from struct import unpack

from eth_hash.auto import keccak

from identity.verify import recover

HEADER = (
    "TxHeader(uint32 ruleVersion,bytes32 principal,uint8 keyType,bytes32 keyId,bytes32 authRef,"
    "uint32 nonceLane,uint64 nonce,uint64 notBefore,uint64 expiresAt,uint64 ethRefNumber,"
    "bytes32 ethRefHash,uint8 feeMode,bytes32 sponsorRef,uint128 maxFee,uint64 maxWork,uint128 tipPerRU)"
)
CREATE = "IdentityCreateBody(bytes16 legacyId,string handle,bytes profileDocCid)"
RATE = ("RatingSetBody(uint8 matter,uint8 targetKind,bytes32 target,bytes32 category,"
        "string categoryName,int64 value,uint64 priorVersion)")
INPUT = ("ExternalInputSubmitBody(uint8 trie,uint64 number,address account,bytes32 key,"
         "uint8 skip,bytes[] nodes,uint16 logPos,uint16 line,uint8 last)")
CALL = ("EthCallApproveBody(address line,address from,address target,bytes32 targetCodeHash,"
        "uint128 value,uint8 operation,uint64 gasLimit,bytes32 callDataHash,bytes data,"
        "uint64 notBefore,uint32 noticeSec,uint32 windowSec,uint64 seq)")
PROPOSE = ("ProposalCreate2EthCallBody(bytes32 account,uint64 expiresAt,uint16 opType,"
           "uint16 opVersion,EthCallApproveBody action,uint32[] creatorIndices)")
ENTRY = "ApprovalEntry(uint8 form,bytes32 account,uint32[] indices,bytes proof,bytes[] coProofs)"
APPROVE = "ProposalApprove2Body(bytes32 proposalId,ApprovalEntry[] entries)"
EXECUTE = "ProposalExecute2Body(bytes32 proposalId)"
TRANSFER = ("BalanceTransferBody(bytes32 assetId,uint128 amount,uint8 recipientKind,"
            "bytes32 recipient,bytes32 memo)")


def struct_hash(schema, *values):
    words = [keccak(schema.encode())]
    for value in values:
        if isinstance(value, int):
            value = value.to_bytes(32, "big", signed=value < 0)
        words.append(value)
    return keccak(b"".join(words))


def index_hash(index):
    return keccak(index.to_bytes(32, "big"))


def input_fields(data):
    # Each submitted proof is one complete account path.
    if len(data) < 71:
        raise ValueError("account proof")
    trie, number, address, key, skip, count = unpack(">BQ20s32sBI", data[:66])
    log, line, last = unpack(">HHB", data[-5:])
    if (trie, number, key, skip, log, last) != (1, 32, bytes(32), 0, 0, 0) or count not in (1, 2):
        raise ValueError("account proof")
    nodes = []
    offset = 66
    for _ in range(count):
        size = int.from_bytes(data[offset:offset+4], "big")
        offset += 4
        nodes.append(data[offset:offset+size])
        offset += size
    if offset != len(data)-5:
        raise ValueError("account proof length")
    return line, address, nodes


def input_hash(data):
    line, address, nodes = input_fields(data)
    proofs = keccak(b"".join(keccak(node) for node in nodes))
    return struct_hash(INPUT, 1, 32, address.rjust(32, b"\0"), 0, 0, proofs, 0, line, 0)


def call_hash(data):
    if len(data) < 177:
        raise ValueError("CALL action")
    line, sender, target, code, value, op, gas, digest, size = unpack(">20s20s20s32s16sBQ32sI", data[:153])
    call = data[153:-24]
    if size != len(call) or keccak(call) != digest:
        raise ValueError("CALL data")
    return struct_hash(CALL, *(x.rjust(32, b"\0") for x in (line, sender, target)), code,
                       int.from_bytes(value, "big"), op, gas, digest, keccak(call), *unpack(">QIIQ", data[-24:]))


def proposal_hash(data):
    if len(data) < 52:
        raise ValueError("proposal")
    account, expiry, op, version = unpack(">32sQHH", data[:44])
    count, index = unpack(">II", data[-8:])
    if (op, version, count) != (0x0d03, 1, 1):
        raise ValueError("proposal action")
    return struct_hash(PROPOSE + CALL, account, expiry, op, version, call_hash(data[44:-8]), index_hash(index))


def approval_entries(data):
    # Six direct approvals. Each wallet names one roster index and has no co-proofs.
    if len(data) != 36 + 6*114 or int.from_bytes(data[32:36], "big") != 6:
        raise ValueError("approvals")
    for i in range(36, len(data), 114):
        form, account, count, index, size, proof, extra = unpack(">B32sIII65sI", data[i:i+114])
        if (form, count, size, extra) != (1, 1, 65, 0):
            raise ValueError("direct approval")
        yield account, index, proof


def approval_hash(data):
    entries = [struct_hash(ENTRY, 1, account, index_hash(index), keccak(proof), keccak(b""))
               for account, index, proof in approval_entries(data)]
    return struct_hash(APPROVE + ENTRY, data[:32], keccak(b"".join(entries)))


def typed_digest(network, message):
    domain = struct_hash("EIP712Domain(string name,string version,bytes32 salt)",
                         keccak(b"6529 Network"), keccak(b"1"), network)
    return keccak(b"\x19\x01" + domain + message)


def transaction_id(encoded, signatures, network):
    # The fixture only uses one wallet signer with no proof, optional
    # references, profile document or handle.
    if (len(signatures) != 79 or signatures[:10] != bytes.fromhex("00000001000100000041")
            or signatures[-4:] != bytes(4) or not encoded.endswith(signatures)):
        raise ValueError("transaction signatures")
    if encoded[:36] != bytes.fromhex("40010001") + network:
        raise ValueError("transaction network")
    header = encoded[36:177]
    if (len(header) != 141 or header[:4] != bytes.fromhex("00000013") or header[36] != 1
            or header[69] or header[98] or header[100]):
        raise ValueError("unsupported transaction header")
    lane, nonce, start, expiry = unpack(">IQQQ", header[70:98])
    hdr = struct_hash(HEADER, int.from_bytes(header[:4], "big"), header[4:36], 1, header[37:69], 0,
                      lane, nonce, start, expiry, 0, 0, header[99], 0,
                      int.from_bytes(header[101:117], "big"), int.from_bytes(header[117:125], "big"),
                      int.from_bytes(header[125:141], "big"))
    operation = encoded[177:181]
    data = encoded[181:-len(signatures)]
    if operation == bytes.fromhex("01010001") and data == bytes(9):
        name, schema = "IdentityCreate", CREATE
        body = struct_hash(schema, 0, keccak(b""), keccak(b""))
    elif operation == bytes.fromhex("07010001") and len(data) >= 86:
        name, schema = "RatingSet", RATE
        category = data[70:-16]
        if len(category) != int.from_bytes(data[66:70], "big"):
            raise ValueError("rating category length")
        value, prior = unpack(">qQ", data[-16:])
        body = struct_hash(schema, data[0], data[1], data[2:34], data[34:66], keccak(category), value, prior)
    elif operation == bytes.fromhex("0d020001"):
        name, schema, body = "ExternalInputSubmit", INPUT, input_hash(data)
    elif operation == bytes.fromhex("01080002"):
        name, schema, body = "ProposalCreate2EthCall", CALL + PROPOSE, proposal_hash(data)
    elif operation == bytes.fromhex("01090002"):
        name, schema, body = "ProposalApprove2", ENTRY + APPROVE, approval_hash(data)
    elif operation == bytes.fromhex("010c0002") and len(data) == 32:
        name, schema, body = "ProposalExecute2", EXECUTE, struct_hash(EXECUTE, data)
    elif operation in (bytes.fromhex("13010001"), bytes.fromhex("13020001")) and len(data) == 80:
        name = "BridgeLock" if operation[1] == 1 else "BridgeBurn"
        schema = name + "Body(bytes32 lineId,uint128 amount,bytes32 recipient)"
        body = struct_hash(schema, data[:32], int.from_bytes(data[32:48], "big"), data[48:])
    elif operation == bytes.fromhex("09010001") and len(data) == 82 and data[-1] == 0:
        name, schema = "BalanceTransfer", TRANSFER
        body = struct_hash(schema, data[:32], int.from_bytes(data[32:48], "big"), data[48], data[49:81], 0)
    else:
        raise ValueError("unsupported transaction body")
    message = struct_hash(f"{name}(TxHeader header,{name}Body body)" + schema + HEADER, hdr, body)
    tx_id = typed_digest(network, message)
    if recover(tx_id, signatures[10:75]).rjust(32, b"\0") != header[37:69]:
        raise ValueError("wallet signer")
    return tx_id
