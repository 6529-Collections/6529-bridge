"""One ERC-721 custody history. An off-chain consistency check, not a TDH rule."""
from dataclasses import dataclass

from .ledger import require, identifier, uint


@dataclass(frozen=True)
class Holding:
    asset: tuple
    owner: bytes
    since: int
    observed: int

    def observe(self, ledger, day, ethereum_owner, identities):
        """Use one finalized snapshot of both sides and a fixed test identity map.

        The caller supplies Ethereum ownership and the identity map. Neither is
        a proven entitlement. Missing history stops the continuity calculation.
        """
        uint(day,64)
        require(day == self.observed + 1, "missing or repeated day")
        vault, token_id = self.asset
        asset = ledger._asset(vault)
        require(asset.kind == "ERC721" and not asset.native, "Ethereum NFT required")
        ledger.check()
        identifier(ethereum_owner,20)
        imported = dict(ledger.supply).get(self.asset,0)
        holders = [(account, amount) for (v,i,account), amount in ledger.balances
                   if (v,i) == self.asset]
        if ethereum_owner == vault:
            # Neither an unsettled transfer nor a pending return proves ownership.
            require(imported == 1 and len(holders) == 1 and holders[0][1] == 1, "unsettled")
            owner = holders[0][0]
        else:
            require(imported == 0 and not holders, "two claims")
            owner = identities.get(ethereum_owner)
            identifier(owner)
        require(owner != bytes(12)+vault, "vault cannot earn")
        return Holding(self.asset, owner, self.since if owner == self.owner else day, day)
