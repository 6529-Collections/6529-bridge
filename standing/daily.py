"""Open a complete daily wallet list given a separately supplied cycle root."""

from typing import NamedTuple

from reader.codec import blob, check, fields, list_root, tagged, uint, word


# daily::TdhDailyApply::daily_cycle_root always uses the daily network.
DAILY_NETWORK = bytes.fromhex("25e6b17a932ef0ac9ee3d4931c7fa43f6a90758493f8939617d28dbfe043a070")


class WalletLeaf(NamedTuple):
    wallet: bytes
    cid: bytes
    identity_tdh: int
    wallet_tdh: int
    wallet_count: int

    def digest(self):
        return tagged("6529.TdhWalletLeaf.v1", self.wallet.rjust(32, b"\0"), self.cid,
                      word(self.identity_tdh), word(self.wallet_tdh), word(self.wallet_count))


def _u64(s):
    check(type(s) is str and 1 <= len(s) <= 20 and s.isascii() and s.isdecimal()
          and (s == "0" or s[0] != "0"), "expected canonical unsigned decimal")
    return uint(int(s))


def _leaf(row):
    fields(row, "wallet cid identityTDH walletTDH walletCount")
    count = uint(row["walletCount"], 8)
    check(count > 0, "empty cluster")
    return WalletLeaf(blob(row["wallet"], 20), blob(row["cid"]), _u64(row["identityTDH"]),
                      _u64(row["walletTDH"]), count)


def open_daily(day, *, cycle, rule_id, export_hash):
    """Use the requested cycle and TDH rule. The caller supplies the trusted tdhExportHash."""
    fields(day, "cycle boundary tdhRuleId cutoffNumber cutoffHash cutoffTimestamp walletRoot "
                "walletCount identityCount totalTDH tokenRoot tokenCount wallets")
    check(uint(day["cycle"], 32) == uint(cycle, 32) > 0, "wrong cycle")
    check(blob(day["tdhRuleId"]) == rule_id, "wrong TDH rule")
    count = uint(day["walletCount"], 32)
    check(type(day["wallets"]) is list and len(day["wallets"]) == count, "missing wallet data")
    root = tagged(
        "6529.TdhCycleRoot.v1", DAILY_NETWORK, word(cycle), word(_u64(day["boundary"])), rule_id,
        word(_u64(day["cutoffNumber"])), blob(day["cutoffHash"]), word(_u64(day["cutoffTimestamp"])),
        blob(day["walletRoot"]), word(count), word(uint(day["identityCount"], 32)),
        word(_u64(day["totalTDH"])), blob(day["tokenRoot"]), word(uint(day["tokenCount"], 32)))
    check(root == export_hash, "daily export root")
    leaves = [_leaf(row) for row in day["wallets"]]
    check(all(a.wallet < b.wallet for a, b in zip(leaves, leaves[1:])), "wallet order")
    wallet_root = list_root("6529.TdhWalletRoot.v1", [leaf.digest() for leaf in leaves])
    check(wallet_root == blob(day["walletRoot"]), "wallet root")
    return {leaf.wallet: leaf for leaf in leaves}
