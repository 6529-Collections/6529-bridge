"""One synthetic network with a pre-vote seal and a separate receipt pin."""

from research.r20_list import Activation

PROFILE = "f0ca74985e10582e6035bd27be0cab557d9ad45b1a4499714dadd4d359b5bb41"
PIN = bytes.fromhex("863becef94e0e8b0c071e93dfdbb8286001661d497bed28dc1e7522b9138f51a")
NETWORK = b"6529-handover-native-lab-v002-01"
OLD = bytes.fromhex("9acfe103ce3094e6117de7d9fdceb6564e0841e119c0448990647d214b398334")
FIX = bytes.fromhex("41e6bc46e722ffad25af19556a35515193db1d56a68b7797d64c98edb313d5a0")
NEXT = bytes.fromhex("516b69653c8e92b4b22bb072e6d74b7c8a1df914fc6c83f0547a9a5e4d8c8c00")
CONTEXT = Activation.at_fix(
    OLD,
    day=20746,
    day_start_slot=0,
    slot_ms=300000,
    slots_per_epoch=8,
    fix_ms=79200000,
    fix_slot=264,
    fix_schedule_root=FIX,
    fix_rule_version=1,
    suite=1,
)


# Captured after native import and the distinct local V24 replay.
OBSERVATION = bytes.fromhex(
    "e82afa6cce0900cbb135a5d905280c7045a0acf6e62a67a14b1eb684623a079e"
)
