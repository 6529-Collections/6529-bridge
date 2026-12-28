"""Clock, price and service sensitivities in integer seconds, gas and wei."""

from collections import Counter
from dataclasses import asdict, dataclass

from .inputs import check, us

ETH = 10**18
SECOND = 1_000_000
INTERVALS = (15, 30, 60, 240, 1440)
PRICES = (10**8, 10**9, 3 * 10**9, 5 * 10**9, 10**10)
DAY = 86400


def ceil(n, d):
    return (n + d - 1) // d


def mean(values):
    return ceil(sum(values), len(values))


@dataclass(frozen=True)
class Terms:
    procurement_s: int = 0
    transport_s: int = 12
    inclusion_s: int = 48
    finality_s: int = 1000
    application_s: int = 60
    pay_age_s: int = 1530
    grace_s: int = 300
    ramp_s: int = 900
    cap_wei: int = ETH // 50
    topup_wei: int = 3 * ETH // 100
    preparation_wei: int = ETH // 10000
    per_hour_wei: int = 0
    withdrawal_gas: int = 50_460

    def __post_init__(self):
        check(all(type(v) is int and v >= 0 for v in vars(self).values())
              and self.ramp_s and self.pay_age_s, "invalid terms")


def coverage(events, start, end, ttl, action):
    """Latest snapshot at request start. Report non-overlapping seconds in [start,end)."""
    check(end > start and min(start, ttl, action) >= 0, "invalid horizon")
    total = 0
    longest = 0
    supplied_until = start
    for i, (ready, stamp) in enumerate(events):
        next_time = events[i+1][0] if i+1 < len(events) else end
        if i+1 < len(events):
            check(next_time >= ready, "out of order")
        left = max(start, ready)
        right = min(end, stamp + ttl - action, next_time)
        if right > left:
            longest = max(longest, left - supplied_until)
            total += right - left
            supplied_until = right
    return dict(seconds=total, horizon=end-start, longest_gap=max(longest, end-supplied_until),
                basis_points=total * 10000 // (end-start))


def readiness(tx, terms, *, observation=False):
    # The sealed timeline may include a historical replay. Never substitute
    # the observer's wall clock for a consensus timestamp.
    slot = tx["observedSlot"] if observation else tx["supportSlot"]
    return (slot * 30 + terms.procurement_s + ceil(us(tx["buildMs"]), SECOND)
            + terms.transport_s + terms.inclusion_s)


def windows(data, terms, start_slot, lifetimes):
    start, end = start_slot * 30, data["through"] * 30
    native = [(r["seenAtSlot"] * 30, r["slot"] * 30) for r in data["records"].values()]
    support, mined, observed = [], [], []
    for row in data["updates"]:
        stamp = row["epoch"] * 240
        # Later accepted prefixes require the earlier submissions to have landed.
        # Simultaneous arrivals allow only the newest result to serve new reads.
        for target, ready in ((support, row["supportSlot"] * 30), (mined, readiness(row, terms))):
            target.append((max(ready, target[-1][0] if target else 0), stamp))
        if "observedSlot" in row:
            at = readiness(row, terms, observation=True)
            observed.append((max(at, observed[-1][0] if observed else 0), stamp))
    stages = dict(native=native, supported=support, inclusion=mined,
                  finalized=[(ready + terms.finality_s, stamp) for ready, stamp in mined])
    if observed:
        stages["from_observation"] = [(ready + terms.finality_s, stamp) for ready, stamp in observed]
    return [dict(lifetime_s=ttl, stages={kind: coverage(stream, start, end, ttl, terms.application_s)
                 for kind, stream in stages.items()}) for ttl in lifetimes]


def stats(rows):
    check(rows, "empty sample")
    builds = [us(r["buildMs"]) for r in rows]
    losses = [r["lossGas"] for r in rows if "lossGas" in r]
    return dict(count=len(rows), gas=sum(r["gas"] for r in rows), size=sum(r["size"] for r in rows),
                mean_gas=mean([r["gas"] for r in rows]), mean_bytes=mean([r["size"] for r in rows]),
                build_us=sum(builds), mean_build_us=mean(builds), worst_build_us=max(builds),
                local_submit_us=sum(us(r["submitMs"]) for r in rows), measured_duplicates=len(losses),
                duplicate_gas=sum(losses) if losses else None,
                duplicate_bytes=sum(r["size"] for r in rows if "lossGas" in r) if losses else None,
                auth_epochs=[r["epoch"] for r in rows if "authorizes" in r],
                active_and_counted=dict(Counter(f'{r["active"]}/{r["weight"]}' for r in rows)),
                native_delay_s=dict(Counter((r["targetEpoch"] - r["epoch"]) * 240 for r in rows)),
                support_age_s=dict(Counter((r["supportSlot"] - 8 * r["epoch"]) * 30 for r in rows)))


def duplicate(tx):
    # Direct receipts only. An unmeasured duplicate uses the Prague calldata floor.
    return tx["lossGas"] if "lossGas" in tx else 21000 + 10 * (tx["size"] + 3 * tx["nonzero"])


def charge(tx, terms, price, losses, wrapper):
    check(type(price) is int and price > 0 and type(losses) is int and losses >= 0, "invalid economics")
    gas = tx["gas"] + wrapper + terms.withdrawal_gas + duplicate(tx) * losses
    build = ceil(us(tx["buildMs"]) * terms.per_hour_wei, 3600 * SECOND)
    compute = (losses + 1) * (build + terms.preparation_wei)
    return gas, compute, gas * price + compute


def offer(previous, stamp, when, terms):
    """Evaluate the illustrative routine curve plus conditional user funding."""
    if stamp - previous < 240 or not 0 <= when - stamp <= terms.pay_age_s:
        return 0
    elapsed = max(0, when - previous - terms.pay_age_s - terms.grace_s)
    return terms.topup_wei + terms.cap_wei * min(terms.ramp_s, elapsed) // terms.ramp_s


def affordable(previous, stamp, ready, needed, terms):
    """First integer inclusion second covering cost, with inclusive reward age."""
    deadline = stamp + terms.pay_age_s
    if ready > deadline or needed > offer(previous, stamp, deadline, terms):
        return None
    if needed <= offer(previous, stamp, ready, terms):
        return ready
    delay = ceil((needed - terms.topup_wei) * terms.ramp_s, terms.cap_wei)
    return previous + terms.pay_age_s + terms.grace_s + delay


def decisions(rows, terms, price, losses, wrapper, cold_extra=0, *, observation=False, initial_epoch=0):
    """Replay opportunities. Decline ineligible or uneconomic work. A skipped
    package gets no credit. Assume a fresh proof from the last paid root would
    cost the same. This is a price sensitivity, not a verified alternate history.
    """
    previous = initial_epoch * 240
    last = 0
    loaded = {initial_epoch // 360} if initial_epoch else set()
    authorized = {0}
    visited = set()
    credited = sponsored = operating = delayed = 0
    details = []
    for tx in rows:
        stamp = tx["epoch"] * 240
        day = tx["epoch"] // 360
        if day not in authorized:
            details.append(dict(epoch=tx["epoch"], status="no_handover", paid_wei=0))
            continue
        ready = max(last, readiness(tx, terms, observation=observation))
        gas, fixed, cost = charge(tx, terms, price, losses, wrapper)
        # Only the first measured transaction of a day included its list.
        # After a decline, approximate the work it would take to load it.
        surcharge = cold_extra if day in visited and day not in loaded else 0
        visited.add(day)
        gas += surcharge
        cost += surcharge * price
        deadline = stamp + terms.pay_age_s
        peak = offer(previous, stamp, deadline, terms) if ready <= deadline else 0
        earliest = affordable(previous, stamp, ready, cost, terms)
        status = "expired" if ready > deadline else "below_cost"
        earned = 0
        if earliest is not None:
            status = "now" if earliest == ready else "wait"
            earned = offer(previous, stamp, earliest, terms)
            credited += earned
            sponsored += earned - terms.topup_wei
            operating += cost
            delayed += earliest - ready
            previous, last = stamp, earliest
            loaded.add(day)
            if tx.get("authorizes") == 20746 + day + 1:
                authorized.add(day+1)
        details.append(dict(epoch=tx["epoch"], status=status, earliest_s=earliest,
                            age_s=ready-stamp, cold_proxy_gas=surcharge, max_wei=peak, required_wei=cost, paid_wei=earned,
                            max_price_wei=(peak-fixed)//gas if peak >= fixed else None))
    return dict(counts=dict(Counter(d["status"] for d in details)), credits_wei=credited,
                routine_wei=sponsored, user_wei=credited-sponsored,
                operating_wei=operating, extra_wait_s=delayed, decisions=details)


def paid_windows(sample, terms, start, end, lifetimes):
    """Application service if only profitable opportunities are taken."""
    accepted = [(d["earliest_s"] + terms.finality_s, d["epoch"] * 240)
                for d in sample["decisions"] if d.get("earliest_s") is not None]
    return [dict(lifetime_s=ttl, **coverage(accepted, start, end, ttl, terms.application_s))
            for ttl in lifetimes]


def annual(rows, terms, price, losses, wrapper, minutes):
    """Full-service procurement target. No assumption that the operator accepts."""
    check(minutes in INTERVALS, "unsupported cadence")
    # Idealized daily phase: each request rounds forward to a 4-minute
    # epoch. This ignores the missing day boundary and missing candidates.
    targets = [ceil(t, 240) * 240 for t in range(0, DAY + 1, minutes * 60)]
    gaps = Counter(b - a for a, b in zip(targets, targets[1:]))
    count = 365 * (len(targets) - 1)
    direct = mean([r["gas"] for r in rows])
    loss = mean([duplicate(r) for r in rows])
    gas = direct + wrapper + terms.withdrawal_gas + losses * loss
    fixed = mean([charge(r, terms, price, losses, wrapper)[1] for r in rows])
    # At most one period of accrued subsidy. Price at each observed support age,
    # using a hypothetical preceding checkpoint one requested interval behind.
    quotes = topups = short = deficit = 0
    for row in rows:
        stamp = row["epoch"] * 240
        cost = charge(row, terms, price, losses, wrapper)[2]
        for gap, times in gaps.items():
            credit = offer(stamp - gap, stamp, readiness(row, terms), terms)
            quotes += credit * times
            if credit:
                topups += terms.topup_wei * times
            short += times * int(credit < cost)
            deficit += times * max(0, cost - credit)
    gross = quotes * 365 // len(rows)
    users = topups * 365 // len(rows)
    operating = count * (gas * price + fixed)
    return dict(minutes=minutes, requested=count, direct_gas_wei=count * direct * price,
                operator_outlay_wei=operating, illustrative_credits_wei=gross,
                routine_wei=gross-users, user_wei=users,
                operator_net_wei=gross-operating, required_flat_wei=gas*price+fixed,
                gap_s=dict(gaps), short_basis_points=short * 10000 // ((len(targets)-1)*len(rows)),
                required_extra_wei=ceil(deficit * 365, len(rows)),
                credit_cap_wei=count*(terms.cap_wei+terms.topup_wei),
                max_price_wei=max(0, terms.cap_wei+terms.topup_wei-fixed)//gas)


def analyze(data, paired, terms, prices, losses, lifetimes, cold_extra):
    rows = data["updates"]
    recurring = [r for i, r in enumerate(rows) if i and r["epoch"]//360 == rows[i-1]["epoch"]//360]
    check(recurring, "need a subsequent same-day delivery")
    wrapper = max(pair["wrapper_gas"] for pair in paired)
    cases = []
    start = rows[0]["epoch"] * 240
    end = data["through"] * 30
    for price in prices:
        for competition in losses:
            sample = decisions(rows, terms, price, competition, wrapper, cold_extra)
            sample["paid_windows"] = paid_windows(sample, terms, start, end, lifetimes)
            case = dict(price_wei=price, losses=competition, sample=sample,
                        without_cold_surcharge=decisions(rows, terms, price, competition, wrapper)["counts"],
                        annual_daily_load_proxy_wei=365 * cold_extra * price,
                        annual=[annual(recurring, terms, price, competition, wrapper, m)
                                for m in INTERVALS])
            if "observedSlot" in rows[0]:
                observed = decisions(rows, terms, price, competition, wrapper, cold_extra, observation=True)
                observed["paid_windows"] = paid_windows(observed, terms, start, end, lifetimes)
                case["sample_from_observation"] = observed
            cases.append(case)
    return dict(through_slot=data["through"], records=len(data["records"]),
                skipped=data.get("skips", {}), total=stats(rows), recurring=stats(recurring),
                setup_gas=sum(i["gas"] for i in data["deployments"]), reader_gas=data["reader"],
                cold_or_new_days=[r["epoch"] for i, r in enumerate(rows)
                                  if not i or r["epoch"]//360 != rows[i-1]["epoch"]//360],
                native_lag_slots=dict(Counter(r["seenAtSlot"]-r["slot"] for r in data["records"].values())),
                deliveries=[dict(epoch=r["epoch"], direct_gas=r["gas"], direct_bytes=r["size"],
                                 duplicate_gas=r.get("lossGas"), build_us=us(r["buildMs"]),
                                 submit_us=us(r["submitMs"]), support_slot=r["supportSlot"],
                                 acquisition_slot=r.get("observedSlot")) for r in rows],
                first=stats(rows[:1]), observed_pairs=paired, wrapper_gas_proxy=wrapper, cold_extra_gas=cold_extra,
                coverage=windows(data, terms, 0, lifetimes),
                from_first_selected=windows(data, terms, rows[0]["epoch"] * 8, lifetimes),
                inputs=asdict(terms), cases=cases)
