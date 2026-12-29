"""Offline, price-first worker selection. All actors are authenticated by the native caller."""
from dataclasses import dataclass

from .emissions import UNIT
from .native_market import Ledger, Target, Fact, amount, require
from .settled import Offer

BOND = 3 * UNIT
ACCOUNT_BOUNTY = 65 * UNIT // 100
RESULT_BOUNTY = 60 * UNIT // 100
ESCROW = "system/bond"
PENALTY = "system/penalty"
FEES = "system/fees"


def wallet(s):
    return (isinstance(s, str) and len(s) == 42 and s.startswith("0x") and
            all(x in "0123456789abcdef" for x in s[2:]) and s != "0x" + "00"*20)


@dataclass(frozen=True)
class Admission:
    """A native fee record for a verified piece of evidence, never a payout instruction."""
    block: bytes
    part: str
    payer: str | None
    cost: int


class BondedLedger(Ledger):
    def price_hold(self, limit, price):
        self._check_price(limit, price)
        release = limit - price
        self.locked -= release
        self.reserve += release
        self._apply_price(price)

    def _check_price(self, limit, price):
        require(self.job and not self.job[3] and self.job[4] == limit and self.ready is None,
                "scheduled job")
        require(type(price) is int and 0 <= price <= limit and
                (price == 0 or (self.best and price == sum(self.best[1:]))), "price")

    def _apply_price(self, price):
        if price:
            self.job = (*self.job[:4], price)
        else:
            self.job = self.best = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.retired = set()
        # A ledger is bound to one endpoint. Several jobs can rely on one account proof.
        self.first_payer = {}
        self.reimbursed = set()

    def open(self, target, *args, **kwargs):
        require(target.statement not in self.retired, "already auctioned")
        return super().open(target, *args, **kwargs)


class Auction:
    """One active auction for an exact authorized target. No proof-dependent bid fields."""

    bid_seconds = 60

    def __init__(self, ledger: BondedLedger, target: Target, deadline: int, choice: int, scheduled: bool,
                 *, bind_before=None, quote_digest=None):
        require(ledger.now == choice - self.bid_seconds, "opening")
        self.window = bind_before is not None
        self.bind_at = bind_before if self.window else choice + 60
        require(type(self.bind_at) is int and choice + 2 <= self.bind_at < deadline - 1, "binding window")
        self.escrow = ESCROW + "/" + target.statement.hex()
        self.parked = False
        self.ledger, self.target = ledger, target
        self.deadline, self.choice, self.scheduled = deadline, choice, scheduled
        self.limit = ledger.open(target, deadline, choice, scheduled=scheduled)
        ledger.retired.add(target.statement)
        self.leader = None
        self.phase = "open"
        self.inputs = {}
        self.result = None
        self.dispatched = False
        self.quote_digest = quote_digest
        self.rank = None

    def _transfer(self, sender, to, n):
        balances = self.ledger.balances
        require(amount(n) and balances.get(sender, 0) >= n, "insufficient funds")
        balances[sender] -= n
        balances[to] = balances.get(to, 0) + n

    def bid(self, offer: Offer):
        """Only the best price needs to stay bonded. Replace the old lock atomically."""
        require(self.phase == "open" and self.ledger.now < self.choice, "bidding closed")
        require(wallet(offer.worker) and amount(offer.proving) and amount(offer.delivery)
                and offer.total <= self.limit and type(offer.expiry) is int
                and self.choice < offer.expiry < 1 << 64, "terms")
        prior = self.leader
        # Without a native domain replay only one price per address at a given total.
        if prior and not self.quote_digest:
            require((offer.total, offer.worker) != self.rank[:2], "need signed tie domain")
        digest = self.quote_digest(offer) if self.quote_digest else b""
        rank = (offer.total, offer.worker, digest)
        if prior and rank >= self.rank:
            return False
        if not prior or prior.worker != offer.worker:
            self._transfer(offer.worker, self.escrow, BOND)
            if prior:
                self._transfer(self.escrow, prior.worker, BOND)
        self.leader = offer
        self.rank = rank
        self.ledger.best = offer.worker, offer.proving, offer.delivery
        self.ledger.audit()
        return True

    @property
    def awarded_at(self):
        return self.choice

    def select(self):
        ledger = self.ledger
        require(self.phase == "open" and ledger.now == self.awarded_at, "selection")
        require(self.leader is not None, "no offer")
        if self.scheduled:
            # Keep the winning price locked. The allowance is only an upper bound.
            ledger.price_hold(self.limit, self.leader.total)
        self.phase = "selected"
        ledger.audit()
        return self.leader.worker

    def missed_selection(self):
        ledger = self.ledger
        require(self.phase == "open" and ledger.now > self.choice, "selection still possible")
        if self.scheduled:
            ledger.price_hold(self.limit, 0)
        else:
            # No worker was selected. Return only this pool, even if it received a bid.
            ledger.best = None
            ledger.resolve()
        if self.leader:
            self._transfer(self.escrow, self.leader.worker, BOND)
        self.phase = "closed"
        ledger.audit()

    def fits(self, proof_seconds, relay_seconds):
        """Local bidding policy. Include time to publish before the strict deadline."""
        require(type(proof_seconds) is int and type(relay_seconds) is int
                and min(proof_seconds, relay_seconds) > 0, "clock budget")
        ready = self.choice + proof_seconds
        if self.window:
            return ready < self.bind_at and ready + relay_seconds < self.deadline
        return ready <= self.bind_at and self.bind_at + relay_seconds < self.deadline

    def dispatch(self, worker, prove):
        """The worker service calls an expensive function only on an award."""
        require(self.phase == "selected" and self.leader.worker == worker and
                not self.dispatched and self.ledger.now < self.bind_at, "no work order")
        self.dispatched = True
        return prove(self.target)

    def submit(self, worker, output):
        now = self.ledger.now
        valid = self.awarded_at < now < self.bind_at if self.window else now == self.bind_at
        require(self.phase == "selected" and valid, "assignment")
        require(type(output) is bytes, "output")
        self.ledger.commit(worker, output)
        self.binding = self.ledger.ready
        self.phase = "submitted"

    def park(self):
        require(self.phase == "submitted" and not self.parked, "not active")
        self.ledger.park()
        self.parked = True

    def expire(self):
        """Without a native commitment, no courier can have a payable job."""
        require(self.phase == "selected" and self.ledger.now >= self.bind_at + int(not self.window), "outstanding")
        # The binding instant passed with no authorized output. Resolve as an unfilled order.
        self.ledger.best = None
        self.ledger.resolve()
        self._transfer(self.escrow, PENALTY, BOND)
        self.phase = "closed"
        self.ledger.audit()

    def _record_key(self, entry):
        # A slot and a receipt both prove the same result for this statement.
        return (entry.block, None if entry.part == "account" else self.target.statement)

    def observe(self, admission: Admission, fact: Fact = None):
        """Called only after the native importer verifies the account or the corresponding slot/log."""
        require(self.phase == "submitted", "inactive")
        cached = admission.payer is None
        require((type(admission.cost) is int and admission.cost == 0) if cached
                else wallet(admission.payer) and amount(admission.cost), "payer")
        require(type(admission.block) is bytes and len(admission.block) == 32
                and admission.block != bytes(32), "header")
        key = (admission.block, admission.part)
        require(key not in self.inputs, "duplicate input")
        if admission.part == "account":
            require(fact is None, "account only")
        else:
            require(admission.part in ("receipt", "storage")
                    and (admission.block, "account") in self.inputs and self.result is None, "account first")
            require(fact is not None and self.target.statement == fact.statement
                    and self.target.route == fact.route and fact.observed + 720 <= self.ledger.now,
                    "wrong target or immature")
            require(bool(fact.output) or admission.part == "storage", "missing log")
            output, committed = self.binding
            timely = output == fact.output and committed < fact.delivered < self.deadline
            require(timely or fact.observed >= self.deadline, "before cutoff")
            if fact.output:
                require(len(fact.output) == 32 and len(fact.courier) == 20 and fact.courier != bytes(20)
                        and 0 < fact.delivered <= fact.observed, "invalid record")
            else:
                require(not fact.courier and fact.delivered == 0, "invalid absence")
        if not cached:
            self._transfer(admission.payer, FEES, admission.cost)
        # Only the native facts layer can attest to a cached proof with no known payer.
        self.ledger.first_payer.setdefault(self._record_key(admission), admission.payer)
        self.inputs[key] = admission
        if fact is not None:
            self.result = admission, fact
        self.ledger.audit()

    def settle(self):
        """Anyone can trigger settlement. Only recorded participants receive credit."""
        require(self.phase == "submitted" and self.result is not None, "unresolved")
        admission, fact = self.result
        account = self.inputs[(admission.block, "account")]
        paid = self.ledger.reconcile(fact) if self.parked else self.ledger.resolve(fact)
        if paid:
            self._transfer(self.escrow, self.leader.worker, BOND)
        else:
            remaining = BOND
            for entry, award in ((account, ACCOUNT_BOUNTY), (admission, RESULT_BOUNTY)):
                key = self._record_key(entry)
                payer = self.ledger.first_payer[key]
                if payer and key not in self.ledger.reimbursed:
                    self._transfer(self.escrow, payer, award)
                    self.ledger.reimbursed.add(key)
                    remaining -= award
            self._transfer(self.escrow, PENALTY, remaining)
        self.phase = "closed"
        self.ledger.audit()
        return paid
