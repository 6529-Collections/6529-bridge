"""State.v2 word order shared with the released validator. Fixture fields only."""
from eth_abi import encode
from eth_hash.auto import keccak

GENESIS = keccak(b"6529.local.genesis.v1")
RULE = keccak(b"6529.local.adjacent.slh-sha2-128s.v1")
ROSTER = bytes.fromhex("e19053cb3b8b54a341cabae0e62518fa5f98c3218c4dd079d1f07ac9e91c3d32")
FIELDS = ("networkId ruleVersion height nativeTime epoch appStateRoot registrationRoot "
          "tdhAccountingRoot tdhExportHash tdhExportAcc ethInputRoot rosterRoot nextRosterRoot "
          "nextRosterHeight outboxRoot txHistoryAcc ruleScheduleRoot").split()
TYPES = ["bytes32", "uint32"] + ["uint64"] * 3 + ["bytes32"] * 8 + ["uint64"] + ["bytes32"] * 3


def pack(values):
    return encode(TYPES, [values[k] for k in FIELDS])


def commit(values):
    return keccak(keccak(b"6529.State.v2") + pack(values))


def local(height, app, outbox):
    # No real TDH, schedule transitions or external-input accumulator in this model.
    values = {k: (bytes(32) if t == "bytes32" else 0) for k, t in zip(FIELDS, TYPES)}
    values.update(networkId=GENESIS, ruleVersion=0xffffffff, height=height,
                  nativeTime=1000 * (1_800_000_000 + 240 * height), epoch=height,
                  appStateRoot=app, rosterRoot=ROSTER, outboxRoot=outbox, ruleScheduleRoot=RULE)
    return commit(values)
