"""Independent 1024g bootstrap and history pins. Neither comes from the reader."""

# PROFILE_1024 keys are profile, profileKeccak, anchorRoot, bootstrap and
# genesis (five digests keyed by file name, following the 256f layout).
# SEAL_1024 keys are closed and blocks. All digests use lowercase hex.
PROFILE_1024 = {
    "anchorRoot": "1d4794bba12a5567e4100ba5ac45031c2b1aeb3a5f40e113e079eeaf4c94e1e1",
    "profile": "d8338fbfb4cb5733b0b83fd1fc0ab8431824e270d1e83a47b0dcbe91902b7d6c",
    "profileKeccak": "e99ab30d8d0f182009efb4f905c3b40817c8b29b33d764275d532d55f2e9e59d",
    "bootstrap": "c6dd73af363bdee03a767c632b7cea9907741b3db889800855c0ae27c9a1c20e",
    "genesis": {
        "identities": "5035775589b8b43dd33ac34e1dde49b8f10f26639c0154af981686929e2253ed",
        "network-id": "f92d1a2cd8d92e673d4feb380ac14f833a5eeaea059b7228a33711c457c6987f",
        "release-schedule": "edf1001a06f234f2a3f04888e4e5202a6019ddbeccaab3d521d458224dc7a529",
        "roster": "5fff7727d2bf559146c9e140627678931b828725159f75328831f9214d94799d",
        "schedule": "cc6002011cb9d1382c93d9015ef5958aa05b9be8faca80ab56b5d13d06ca0c87",
    },
}
SEAL_1024 = {
    "closed": "fad859e41036c2550aa5d40fc52a596c5d538785d063a394b88259c7d9eb86b9",
    "blocks": "36db7d23819b6028425191978b298c46399bb86ae1177d09e7c2132db060b6f4",
}
