"""Independent reader for the Keccak checkpoints at 288, 296 and 304.

It rebuilds the statement that the Ethereum verifier checks from the saved calldata
and the published weight table. It imports nothing from the repository.
Needs Python 3.10+ and pycryptodome.
"""
from Crypto.Hash import keccak as _keccak

NETWORK = bytes.fromhex("3cb8c951f075c50f0255f3eeb3d802fb653291bc6cb77893ead8b11ec6bc6956")
ANCHOR = bytes.fromhex("b6a8deac2bf365d224ead5bf2d9ff321409365808b855aa9b34ec9e059769769")   # trusted block 264
ACTIVATION = bytes.fromhex("10fa5936756db18d5640add00092c247395431ade5615716314b0451f740c6b6")
ALL_RULES = bytes.fromhex("bb620603f88caf9e45fb3d0d6afc3659e130555ee83be9db3a2052f1d1d39a30")
RULES = bytes.fromhex("516b69653c8e92b4b22bb072e6d74b7c8a1df914fc6c83f0547a9a5e4d8c8c00")
OLD_ROSTER = bytes.fromhex("7c29a058809408dae08379da385bdb8a3a3181f39b3a145cd6ce30ab4fcf8a7b")
PROGRAM_IV = bytes.fromhex("063a7a6d171bcbaef6cac2e9f5bbc2f5b04704e2db51089c3012973bbb0f989c")
DAY, FIRST, SPAN, SEATS, EPOCH = 20747, 288, 64, 4096, 8
ZERO = bytes(32)


class Mismatch(Exception):
    pass


def need(ok, what):
    if not ok:
        raise Mismatch(what)


# ------------------------------------------------------------------ hashing and ABI
def K(data):
    return _keccak.new(digest_bits=256, data=data).digest()


def word(v):
    return v.to_bytes(32, "big") if isinstance(v, int) else v


def words(*v):
    return b"".join(map(word, v))


def tag(name):
    return K(b"6529." + name.encode())


def H(name, *v):
    """Keccak over ABI words that start with a hashed tag."""
    return K(tag(name) + words(*v))


def pair(a, b):
    return K(a + b)


def num(b):
    return int.from_bytes(b, "big")


def be(n, size):
    return n.to_bytes(size, "big")


STATE = ("w",) * 17
PRIOR = (STATE, "w")
FRAME = (STATE, "w", "w", "w", "w", ["w"], "b")
META = (PRIOR, PRIOR, "w", ("b",) * 4, ["b"], ["w"])
GROUP = ("w",) * 4
INPUT = ("b", "b", "b", (GROUP,) * 32)


def dynamic(t):
    return t == "b" or isinstance(t, list) or (isinstance(t, tuple) and any(map(dynamic, t)))


def size(t):
    return 32 if dynamic(t) or t == "w" else sum(map(size, t))


def abi(t, data, at=0):
    """Decode: "w" word, "b" bytes, (..) tuple, [t] array."""
    if t == "w":
        need(at + 32 <= len(data), "short ABI")
        return data[at:at + 32]
    if t == "b":
        n = num(data[at:at + 32])
        need(at + 32 + n <= len(data), "short ABI bytes")
        return data[at + 32:at + 32 + n]
    if isinstance(t, list):
        n = num(data[at:at + 32])
        need(n < 4096, "long ABI array")
        return list(abi((t[0],) * n, data, at + 32)) if n else []
    out, head = [], at
    for part in t:
        out.append(abi(part, data, at + num(data[head:head + 32]) if dynamic(part) else head))
        head += size(part)
    return tuple(out)


def pack(t, v):
    """The one canonical encoding. Anything else in the input is refused."""
    if t == "w":
        return v
    if t == "b":
        return word(len(v)) + v + bytes(-len(v) % 32)
    if isinstance(t, list):
        return word(len(v)) + pack((t[0],) * len(v), v)
    head, tail, base = b"", b"", sum(map(size, t))
    for part, item in zip(t, v, strict=True):
        if dynamic(part):
            head, tail = head + word(base + len(tail)), tail + pack(part, item)
        else:
            head += pack(part, item)
    return head + tail


def strict(t, data):
    out = abi(t, data)
    need(pack(t, out) == data, "encoding")
    return out


# ------------------------------------------------------------------ native records
FIELDS = ("network rule height time epoch app registration tdh exportHash exportAcc ethInputs roster "
          "nextRoster nextHeight outbox history schedule").split()


class State(dict):
    def __init__(self, row):
        super().__init__(zip(FIELDS, row))
        self.hash = H("State.v2", *row)

    def n(self, k):
        return num(self[k])


def block_root(state, fields):
    return H("BlockRoot.v1", 1, state.hash, fields)


def node(a, b):
    return H("MerkleNode.v1", a, b)


def clock(slot):
    return 20746 * 86_400_000 + slot * 300_000


def on_schedule(s, slot, roster):
    need(s["network"] == NETWORK and s.n("rule") == 2 and s.n("height") == slot and s.n("epoch") == slot // EPOCH
         and s.n("time") == clock(slot) and s["schedule"] == RULES and s["roster"] == roster
         and s.n("nextHeight") == 0 and s["nextRoster"] == ZERO, f"state fields at {slot}")


def entry(root, kind, epoch, value, route):
    """A present record in the registration tree. The route starts at the leaf."""
    path = K(tag("StatePath.v1") + be(kind, 2) + (b"" if epoch is None else be(epoch, 8)))
    total, depth = num(route[:8]), num(route[8:10])
    used = (depth + 7) // 8
    bitmap, spare = divmod(num(route[10:10 + used]), 1 << 8 * used - depth)
    rest = route[10 + used:]
    need(spare == 0, "spare path bits")
    at, bits = H("StateLeaf.v1", path, K(value)), num(path)
    for level in reversed(range(depth)):               # level 0 is next to the root
        side = ZERO
        if bitmap >> (depth - 1 - level) & 1:
            side, rest = rest[:32], rest[32:]
            need(len(side) == 32 and side != ZERO, "record path")
        at = H("StateNode.v1", side, at) if bits >> (255 - level) & 1 else H("StateNode.v1", at, side)
    need(not rest and H("RegistrationRoot.v1", total, at) == root, f"record {kind:04x}")
    return value


def anchored(key, proof):
    """A record under the trusted block 264, in the public state proof format."""
    need(proof[:6] == bytes.fromhex("411400010001"), "proof version")
    f = proof[38:458]
    cuts = [32, 4, 8, 8, 8] + [32] * 8 + [8] + [32] * 3
    row, at = [], 0
    for c in cuts:
        row.append(f[at:at + c].rjust(32, b"\0"))
        at += c
    s = State(row)
    need(block_root(s, proof[6:38]) == ANCHOR and s.n("height") == 264, "trusted block")
    tree = proof[458:]
    top = tree[9:41]
    need(tree[0] == 2 and H("RegistrationRoot.v1", num(tree[1:9]), top) == s["registration"], "registration root")
    need(num(tree[41:45]) == len(key) and tree[45:45 + len(key)] == key, "record name")
    rest = tree[45 + len(key):]
    n = num(rest[1:5])
    need(rest[0] == 1 and rest[5 + n + 2:9 + n] == b"\1\0", "record present")
    value, rest = rest[5:5 + n], rest[5 + n:]
    depth = num(rest[:2])
    bitmap, sides = num(rest[4:36]), [rest[40 + 32 * i:72 + 32 * i] for i in range(num(rest[36:40]))]
    need(len(rest) == 40 + 32 * len(sides) and bitmap << depth & (1 << 256) - 1 == 0, "record path length")
    path = K(tag("StatePath.v1") + key)
    at, bits = H("StateLeaf.v1", path, K(value)), num(path)
    for level in reversed(range(depth)):
        side = sides.pop(0) if bitmap >> (255 - level) & 1 else ZERO
        at = H("StateNode.v1", side, at) if bits >> (255 - level) & 1 else H("StateNode.v1", at, side)
    need(at == top and not sides, "record path under 264")
    return s, value


# ------------------------------------------------------------------ history
EMPTY = H("BodySection.v1", 0, 0)


def history_leaf(context):
    return H("TxHistoryLeaf.v2", num(context[:8]), num(context[8:16]), K(context), EMPTY, 0)


def parent_at(state, height, proof):
    """The parent root that block `height` committed, opened under a later state."""
    need(proof[:2] == b"\1\1" and proof[130:162] == EMPTY and proof[162:166] == bytes(4), "history proof")
    context = proof[2:130]
    day, rule = (DAY - 1, 1) if height < FIRST else (DAY, 2)
    need(context[:32] == be(height, 8) + be(clock(height), 8) + be(height // EPOCH, 8) + be(day, 4) + be(rule, 4),
         f"history clock at {height}")
    need(len(proof) == 167 + 32 * proof[166], "history proof length")
    sides = [proof[167 + 32 * i:199 + 32 * i] for i in range(proof[166])]
    at, index, width = history_leaf(context), height - 1, state.n("height")
    while width > 1:
        if index ^ 1 < width:
            at = node(sides.pop(0), at) if index & 1 else node(at, sides.pop(0))
        index, width = index >> 1, (width + 1) >> 1
    need(not sides and H("TxHistory.v2", state.n("height"), at) == state["history"], f"history path to {height}")
    return context[32:64]


class History:
    """Append-only list of block contexts, kept as one peak per set bit of the height."""

    def __init__(self, height, peaks):
        self.height = height
        self.peaks = {i: p for i, p in zip([i for i in reversed(range(10)) if height >> i & 1], peaks, strict=True)}

    def root(self):
        top = None
        for i in sorted(self.peaks):
            top = self.peaks[i] if top is None else node(self.peaks[i], top)
        return H("TxHistory.v2", self.height, top)

    def append(self, context):
        leaf, i = history_leaf(context), 0
        while i in self.peaks:
            leaf, i = node(self.peaks.pop(i), leaf), i + 1
        self.peaks[i] = leaf
        self.height += 1
        return self.root()


# ------------------------------------------------------------------ duties
class Seats:
    """The published cumulative weights of all seats, in roster order."""

    def __init__(self, table):
        need(len(table) == 4 * SEATS, "weight table")
        self.commitment = K(table)
        self.ends = [num(table[4 * i:4 * i + 4]) for i in range(SEATS)]
        self.starts = [0] + self.ends[:-1]
        need(all(a < b for a, b in zip(self.starts, self.ends)), "positive weights")
        self.total = self.ends[-1]

    def weight(self, i):
        return self.ends[i] - self.starts[i]

    def proposer(self, slot, seed):
        rank = num(H("ChainProposer.v1", NETWORK, slot, seed)) % self.total
        return next(i for i, end in enumerate(self.ends) if rank < end)


def draw(epoch, seed):
    """The native committee shuffle. Each of the eight slots gets 512 seats."""
    command = H("ChainCommittees.v1", NETWORK, epoch, seed)
    order = list(range(SEATS))
    for m, i in enumerate(range(SEATS - 1, 0, -1)):
        if m % 4 == 0:
            block = H("ChainShuffle.v1", command, m // 4)
        j = num(block[8 * (m % 4):8 * (m % 4) + 8]) % (i + 1)
        order[i], order[j] = order[j], order[i]
    return command, [order[512 * i:512 * i + 512] for i in range(8)]


def bitmap(seats):
    out = bytearray(SEATS // 8)
    for i in seats:
        out[i // 8] |= 1 << i % 8
    return bytes(out)


# ------------------------------------------------------------------ finality
def step(ffg, epoch, earlier, target, total):
    """Process one completed epoch. All seats are active and nobody is in a first day here."""
    enough = lambda w: 3 * w > 2 * total
    old_prev, old_cur = ffg["previous"], ffg["current"]
    bits, current, final = ffg["bits"] << 1 & 15, old_cur, ffg["finalized"]
    if enough(ffg["previousWeight"]):
        bits, current = bits | 2, (epoch - 1, earlier)
    if enough(ffg["currentWeight"]):
        bits, current = bits | 1, (epoch, target)
    for point, age, mask in ((old_prev, 3, 14), (old_prev, 2, 6), (old_cur, 2, 7), (old_cur, 1, 3)):
        if point[0] + age == epoch and bits & mask == mask:
            final = point
    return dict(bits=bits, previous=old_cur, current=current, finalized=final,
                previousWeight=ffg["currentWeight"], currentWeight=0, oldest=max(ffg["oldest"], epoch))


def encode_ffg(f):
    points = b"".join(be(e, 8) + r for e, r in (f["previous"], f["current"], f["finalized"]))
    return (bytes.fromhex("0c1a0001") + be(f["bits"], 1) + points + be(f["previousWeight"], 8)
            + be(f["currentWeight"], 8) + be(f["oldest"], 8))


def decode_ffg(v):
    need(len(v) == 149 and v[:4] == bytes.fromhex("0c1a0001"), "finality record")
    point = lambda at: (num(v[at:at + 8]), v[at + 8:at + 40])
    return dict(bits=v[4], previous=point(5), current=point(45), finalized=point(85),
                previousWeight=num(v[125:133]), currentWeight=num(v[133:141]), oldest=num(v[141:]))


# ------------------------------------------------------------------ enrollment
CONFIG = H("NativeShsConfig.v1", NETWORK, ACTIVATION, ALL_RULES, FIRST, 1, 1)


def unary(v):
    return pair(tag("AzDutyNode.v1"), v)


def leaf(v):
    return pair(tag("AzDutyLeaf.v1"), v)


def enrollment(row, seats):
    """Roster 0x0c17 and grants 0x0c28 under block 264, then the 4,096 seat table."""
    roster_proof, grant_proof, prefix, groups = row
    s, r = anchored(bytes.fromhex("0c17") + be(DAY, 4), roster_proof)
    need(s["roster"] == OLD_ROSTER and s.n("nextHeight") == FIRST, "next roster")
    roster, stake_top, w = s["nextRoster"], r[36:68], num(r[76:84])
    need(r == bytes.fromhex("0c170001") + roster + stake_top + be(SEATS, 4) * 2 + be(w, 8) * 2 + bytes(9), "roster record")
    need(roster == H("ChainRosterRoot.v1", DAY, SEATS, stake_top, w, w, 0) and w == seats.total, "roster root")
    s2, g = anchored(bytes.fromhex("0c28") + be(DAY, 4), grant_proof)
    grant, heads = g[68:100], g[100:132]
    need(s2 == s and g == bytes.fromhex("0c280001") + CONFIG + roster + grant + heads + be(SEATS, 4)
         + be(FIRST, 8) + be(FIRST + SPAN, 8), "grant record")

    need(len(prefix) == 1184 and prefix[:32] == seats.commitment, "weight commitment")
    statements, before = [], 0
    for i, (stake, seat, grants, openings) in enumerate(groups):
        members = range(128 * i, 128 * i + 128)
        end = num(prefix[1056 + 4 * i:1060 + 4 * i])
        page = prefix[32 + 32 * i:64 + 32 * i]
        need(end == seats.ends[members[-1]], f"weight page {i} end")
        statements.append(H("AzSeatPage.v1", stake, seat, K(words(*members)), page, grants, openings, before, end))
        before = end
    statements.append(H("AzRegVector.v1", grant, K(b"".join(g[2] for g in groups))))
    statements.append(H("AzRegVector.v1", heads, K(b"".join(g[3] for g in groups))))

    stakes, tables = [(g[0], seats.ends[128 * i + 127] - seats.starts[128 * i]) for i, g in enumerate(groups)], [g[1] for g in groups]
    while len(stakes) > 1:
        stakes = [(H("MerkleSumNode.v1", a, x, b, y), x + y) for (a, x), (b, y) in zip(stakes[::2], stakes[1::2])]
        tables = [H("NativeShsSeatNode.v1", a, b) for a, b in zip(tables[::2], tables[1::2])]
    need(stakes[0] == (stake_top, w), "stake tree")
    ranges = H("NativeShsRanges.v1", *(FIRST, SPAN) * 3)
    table = H("NativeShsSeatTable.v1", 1, NETWORK, CONFIG, RULES, 1, DAY, OLD_ROSTER, roster, grant, heads,
              SEATS, w, w, 0, 0, ranges, tables[0])
    root = tag("AzDutyNode.v1")
    for i in range(0, 34, 8):
        child = tag("AzDutyNode.v1")
        for v in statements[i:i + 8]:
            child = pair(child, leaf(v))
        root = pair(root, child)
    context = dict(roster=roster, grant=grant, heads=heads, top=tables[0])
    pages = words(seats.commitment, K(prefix[32:1056]), w)
    return context, pages, table, unary(unary(root))


# ------------------------------------------------------------------ the window of nine blocks
def expand(wire):
    """Undo the packet compression: literals and copies of bytes already written."""
    need(wire[:4] == bytes.fromhex("52940500"), "packet version")
    total, at, out = num(wire[4:7]), 7, bytearray()
    while at < len(wire):
        lit, copy, src = num(wire[at:at + 2]), num(wire[at + 2:at + 4]), num(wire[at + 4:at + 7])
        out += wire[at + 7:at + 7 + lit]
        need(src + copy <= len(out), "copy source")
        out += out[src:src + copy]
        at += 7 + lit
    need(len(out) == total, "expanded size")
    return bytes(out)


def section(kind, item):
    return H("BodySectionLeaf.v1", kind, H("BodySection.v1", 1, H("BodyItem.v1", kind, item)))


LANES = K(b"".join([be(2, 4), be(1, 1), be(0, 8), be(0x9184e72a0000, 16), be(2, 1), be(0, 8), be(0x174876e8000, 16)]))


class Window:
    """Reads the nine blocks that finish the evidence for one checkpoint."""

    def __init__(self, packet, ctx, pages, seats, report=None):
        data = expand(packet)
        link, second, frames = strict((META, PRIOR, [FRAME]), data[4:])
        need(len(frames) == 9, "nine blocks")
        self.ctx, self.pages, self.seats, self.log = ctx, pages, seats, report if report is not None else {}
        self.open(link, second)
        for f in frames:
            self.block(f)
        self.finish()

    def prior(self, row, slot):
        s = State(row[0])
        on_schedule(s, slot, self.ctx["roster"])
        return s, block_root(s, row[1])

    def open(self, link, second):
        self.selected, self.root = self.prior(link[0], num(link[0][0][2]))
        self.e = e = self.selected.n("height")
        need(e in (288, 296, 304), "checkpoint height")
        parent, self.head = self.prior(link[1], e + 15)
        other, self.other = self.prior(second, 304 if e == 296 else 296)
        self.other_state = other
        paths, middle = link[3], link[2]
        old, pins = (self.selected, (paths[0], paths[1])) if e < 304 else (other, (paths[1][:391], paths[1][391:782]))
        need(parent_at(old, 265, pins[0]) == ANCHOR, "block 264 is an ancestor")
        before = parent_at(old, 288, pins[1])
        self.manifest = H("TrialManifest.v1", CONFIG, self.ctx["grant"], self.ctx["heads"], before, 1)
        self.extra = ZERO
        if e == 304:
            need(parent_at(self.selected, 297, paths[0]) == self.other, "296 is an ancestor")
            if len(paths[1]) > 782:
                self.extra = parent_at(self.selected, 289, paths[1][782:])
        need(parent_at(parent, e + 1, paths[2]) == self.root, "checkpoint is an ancestor")
        need(parent_at(parent, e + 9, paths[3]) == middle, "next boundary block is an ancestor")
        need(e == 304 or middle == self.other, "second state")
        self.target = middle

        reg, p, E = parent["registration"], link[4], e // EPOCH
        self.ffg = decode_ffg(entry(reg, 0x0c1a, None, p[0][:149], p[0][149:]))
        masks = {n: entry(reg, 0x0c19, n, v[:520], v[520:])[8:] for n, v in ((E, p[1]), (E + 1, p[2]))}
        mixes = {n: entry(reg, 0x0c11, n, v[:36], v[36:])[4:] for n, v in zip((E - 1, E, E + 1), p[3:6])}
        if e == 304:
            mixes[36] = entry(reg, 0x0c11, 36, p[6][:36], p[6][36:])[4:]
        # The committees of epoch n use the finished mix of epoch n - 2.
        self.mixes, self.mix, self.epochs = mixes, mixes[E + 1], {}
        for n in sorted({E + 1, E + 2} | ({38} if e == 304 else set())):
            self.epochs[n] = draw(n, mixes[n - 2])
        k = 7 if e == 304 else 6
        self.absent, sheets = p[k], {E + 1: p[k + 1], E + 2: p[-1]}
        if e == 304:
            sheets[38] = p[k + 2]
        self.sheets = sheets
        for n, sheet in sheets.items():
            need(len(sheet) == (452 if n == E + 2 else 352), "assignment sheet length")
            self.check_sheet(n, sheet)
        need(self.absent == bitmap(self.epochs[38][1][7]), "committee of slot 311, where one vote is missing")
        # Finality state in block e + 15: this checkpoint is justified, the one before it is final.
        f = self.ffg
        need(f["current"] == (E, self.root) and f["finalized"][0] == E - 1 and f["bits"] & 1
             and 3 * f["previousWeight"] > 2 * self.seats.total, "justified checkpoint")
        need(e != 304 or f["finalized"][1] == self.other, "previous final block")
        self.check_masks(masks, E)
        self.history = History(e + 15, link[5])
        need(self.history.root() == parent["history"], "history peaks")
        self.batches, self.count, self.boundaries, self.early, self.late = [], 0, [], [], []

    def check_sheet(self, n, sheet):
        """The packet only claims masks and weights. Here they are recomputed from the draw."""
        _, parts = self.epochs[n]
        for i, part in enumerate(parts):
            need(sheet[64 + 32 * i:96 + 32 * i] == K(bitmap(part)), f"committee of slot {8 * n + i}")
            need(num(sheet[320 + 4 * i:324 + 4 * i]) == sum(map(self.seats.weight, part)), f"weight of slot {8 * n + i}")
        self.log["committees"] = self.log.get("committees", 0) + 8

    def check_masks(self, masks, E):
        """Who voted: compare the participation records with the draws."""
        missing = [i for i in range(SEATS) if not masks[E][i // 8] >> i % 8 & 1]
        lost = sum(map(self.seats.weight, missing))
        need(self.ffg["previousWeight"] == self.seats.total - lost, "weight of the earlier epoch")
        open_now = [i for i in range(SEATS) if not masks[E + 1][i // 8] >> i % 8 & 1]
        last = self.epochs[E + 1][1][7]
        need(sorted(last) == open_now, "only the last committee is still open")
        need(self.ffg["currentWeight"] == self.seats.total - sum(map(self.seats.weight, last)), "weight of this epoch")
        self.log["missing"] = missing

    def voters(self, duty, f):
        """All drawn seats, except those whose weight the block's own finality record leaves out."""
        n, i = divmod(duty, EPOCH)
        part = self.epochs[n][1][i]
        full = sum(map(self.seats.weight, part))
        if duty != 311:
            return part, full
        silent = num(self.sheets[max(self.sheets)][352 + 90:352 + 92])
        need(silent in part, "the missing seat was drawn")
        return [s for s in part if s != silent], full - self.seats.weight(silent)

    def block(self, f):
        row, proposer, proposer_id, opening, proposal, nodes, route = f
        s, slot, duty = State(row), self.history.height + 1, self.history.height
        on_schedule(s, slot, self.ctx["roster"])
        epoch, boundary = slot // EPOCH, slot % EPOCH == 0
        first = self.e + 16
        proposer = num(proposer)
        seed = self.mixes[epoch - 2]
        need(proposer == self.seats.proposer(slot, seed), f"proposer of {slot}")
        interval = self.sheets[self.e // EPOCH + 2][352 + 10 * (slot - first):][:10]
        need(interval == be(proposer, 2) + be(self.seats.starts[proposer], 4) + be(self.seats.ends[proposer], 4), "proposer range")
        head_of_openings = opening
        for _ in range(epoch - 35):
            head_of_openings = K(head_of_openings)

        parent, source, target = self.head, self.ffg["current"], self.target
        mix = H("ChainRandaoMix.v1", self.mix, K(opening))
        context = (be(slot, 8) + be(clock(slot), 8) + be(epoch, 8) + be(DAY, 4) + be(2, 4) + parent + proposer_id + mix)
        voters, weight = self.voters(duty, f)
        item = (b"SHV2" + be(duty, 8) + parent + be(source[0], 8) + source[1] + be(duty // EPOCH, 8) + target
                + self.ctx["roster"] + be(len(voters), 2))
        mask = bitmap(voters)
        need(nodes[2] == K(item + mask), f"vote section of {slot}")
        body = H("BodyRoot.v1", 2, node(section(1, K(context)), section(3, nodes[2])))
        signatures = len(voters) + 1
        bind = H("TrialSidecarContext.v1", self.manifest, parent, slot, proposer, body)
        sidecar = H("NativeShsSidecar.v1", 1, bind, signatures, signatures * 2264,
                    H("NativeShsSignatures.v1", signatures, nodes[0]))
        # Section count, two section heads, one 128 byte context, one vote with its bitmap.
        length = 8 + 2 * 6 + (4 + len(context)) + (4 + len(item) + len(mask))
        fields = H("BlockHeaderFields.v1", NETWORK, 2, slot, slot, parent, proposer_id,
                   K(opening + sidecar + self.manifest), body, H("TxResults.v1", 0, 0), length, 1, LANES)
        head = block_root(s, fields)
        need(self.history.append(context) == s["history"], f"history of {slot}")

        if boundary:
            self.early.append(self.ffg["currentWeight"])
            earlier = self.root if slot == first else self.target_before
            self.ffg = step(self.ffg, epoch - 1, earlier, target, self.seats.total)
            need(self.ffg["finalized"] == (epoch - 2, earlier), f"finality at {slot}")
        same = (epoch, self.ffg["current"]) if duty // EPOCH == epoch else (epoch - 1, self.ffg["previous"])
        need(duty // EPOCH == same[0] and source == same[1], f"vote source at {slot}")
        self.ffg["currentWeight" if duty // EPOCH == epoch else "previousWeight"] += weight
        entry(s["registration"], 0x0c1a, None, encode_ffg(self.ffg), route)

        # The two messages that the keys had to sign, and the ordered item of the proof.
        network, top, grant = NETWORK, self.ctx["top"], self.ctx["grant"]
        proposal_digest = H("ChainProposal.v1", network, slot, head)
        randao = H("ChainRandao.v1", network, epoch)
        p = H("AzDutyProposer.v1", top, CONFIG, grant, slot, slot - FIRST, proposal_digest, randao, proposer,
              proposer_id, head_of_openings)
        vote = H("ChainVote.v1", network, duty, parent, source[0], source[1], duty // EPOCH, target, self.ctx["roster"])
        v = H("AzDutyVotes.v1", top, CONFIG, grant, duty, duty - FIRST, vote)
        selector = H("AzItem.v1", v, p, proposal, proposer, K(mask), nodes[0], signatures, nodes[1], K(item), nodes[2])
        self.batches.append(pair(nodes[1], leaf(selector)))
        self.count += signatures + 1

        if boundary:
            self.late.append(weight)
            self.boundaries.append(head)
            self.target_before, self.target = target, head
            if slot == first:
                self.mixes[epoch - 1] = self.mix          # epoch complete, the next draw may use it
        self.head, self.mix = head, mix
        self.log["blocks"] = self.log.get("blocks", 0) + 1

    def assignment(self, n):
        """Three statements about one epoch's draw. The first two words are opaque here."""
        sheet, command = self.sheets[n], self.epochs[n][0]
        draws, order = sheet[:32], sheet[32:64]
        at = pair(draws, leaf(H("AzShufflePerm.v1", command, draws, order)))
        at = pair(at, leaf(H("AzMaskIndex.v1", order, K(sheet[64:320]))))
        return pair(at, leaf(H("AzShuffleWeights.v1", order, self.pages[:32], K(sheet[320:352]))))

    def finish(self):
        E, NODE = self.e // EPOCH, tag("AzDutyNode.v1")
        rows = [self.sheets[E + 2][352 + 10 * i:362 + 10 * i] for i in range(10)]
        silent = num(rows[9][:2])
        need(self.log["missing"] == ([silent] if E == 38 else []), "participation record of the earlier epoch")
        need(rows[9] == be(silent, 2) + be(self.seats.starts[silent], 4) + be(self.seats.ends[silent], 4), "range of the missing seat")
        at = NODE
        for b in self.batches:
            at = pair(at, b)
        at = pair(NODE, at)
        at = pair(pair(at, self.assignment(E + 1)), self.assignment(E + 2))
        at = pair(at, leaf(H("AzIntervals.v1", self.pages[:32], self.pages[32:64], K(words(*map(num, rows))))))
        if 38 not in (E + 1, E + 2):
            at = pair(at, self.assignment(38))
        self.statement = pair(NODE, at)

    def track(self):
        """The 52 words that the contract returns for this window."""
        version = num(K(b"6529.Pilot.KeccakSparseGap.v1")[:4])
        pad = lambda v, n: list(v) + [0] * (n - len(v))
        out = [self.statement, 0, 0] + pad(self.boundaries + [self.extra], 4) + pad(self.early, 4) + pad(self.late, 4)
        for s, root, v in ((self.selected, self.root, version), (self.other_state, self.other, 0)):
            out += [NETWORK, root, s.hash, s["epoch"], s["height"], s["height"], s["time"], s["rule"], s["schedule"],
                    s["roster"], s["history"], v]
        return out + [0] * 12 + [self.manifest]


def public_inputs(joint):
    d = K(PROGRAM_IV + joint)
    return int.from_bytes(d[:16], "little"), int.from_bytes(d[16:], "little")


class Reader:
    """Follows the accepted checkpoints one after another."""

    def __init__(self, table):
        self.seats, self.registration = Seats(table), None

    def update(self, calldata):
        """Takes the first call of an update. Returns the 56-word claim and the two public inputs."""
        log = {}
        if self.registration is None:
            row, packets, _, _, _ = strict((INPUT, ["b"], ["w"], "b", "b"), calldata[4:])
            ctx, pages, table, node_root = enrollment(row, self.seats)
            registration, packet = unary(node_root), packets[0]
        else:
            packet = strict(("b", ("w",) * 4, "b", "b", "w", "b", "b"), calldata[4:])[3]
            ctx, pages, table, registration = self.ctx, self.pages, self.table, self.registration
        w = Window(packet, ctx, pages, self.seats, log)
        joint = unary(pair(registration, w.statement) if w.e < 304 else unary(w.statement))
        context = K(words(ctx["roster"], ctx["grant"], ctx["heads"], ctx["top"], K(pages)))
        result = w, words(joint, table, self.seats.commitment, context, *w.track()), public_inputs(joint)
        self.ctx, self.pages, self.table, self.registration, self.log = ctx, pages, table, registration, log
        return result
