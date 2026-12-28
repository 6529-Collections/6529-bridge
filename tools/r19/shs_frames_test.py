"""Trial 01 encoding and receipt checks. All RPC responses below are in-memory examples."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import h
from . import native_relay as wire
from . import shs_cost as cost
from . import shs_fixture as fixture
from . import shs_frames as frames
from . import shs_prefix as prefix
from .daily_cost import hx
from .shs_frontier import PREFIX, PREFIX_SHA


def state_bytes(state):
    return encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), state])


def row(frame):
    """Recover the export fields consumed by frame() from a committed proof."""
    state, proposer, opening, proposal, randao, index, vote, proof = frame
    fields, packed = proof[6:38], proof[38:458]
    commitment = keccak(state_bytes(state))
    return dict(
        slot=state[2], proposer_index=proposer, opening=hx(opening),
        proposal=dict(signature=hx(proposal)), randao=dict(signature=hx(randao)),
        votes=[dict(index=index, slot=state[2] - 1, duty=dict(signature=hx(vote)))] if vote else [],
        root=hx(h("BlockRoot.v1", 1, commitment, fields)), header_fields_hash=hx(fields),
        proofs=dict(state_fields=hx(packed), state_commitment=hx(commitment),
                    finality=dict(member=True, key="0x0c1a", state_proof=hx(proof)),
                    nic=dict(member=True, key=hx(frames.NIC))),
    )


def manifest(data):
    """Use independent trial pins and the public enrollment, without the original JSON file."""
    (network, activation, schedule, cutover, version, suite), (day, root, grants), heads = decode(
        fixture.OPENINGS, data
    )
    rows = []
    for i, ((key, first, count, roles), head) in enumerate(zip(grants, heads, strict=True)):
        vote, proposal, randao = map(hx, roles)
        rows.append(dict(index=i, key_id=hx(key), first_slot=first, slot_count=count, vote=vote,
                         proposal=proposal, randao=randao, opening_head=hx(head)))
    return dict(
        format="native-shs-subset-v1", synthetic=True, wire_version=1, trial_id=1, parent=hx(prefix.HEAD),
        config=dict(network=hx(network), activation=hx(activation), schedule_root=hx(schedule),
                    cutover_slot=cutover, domain_version=version, suite_id=suite,
                    pin="0xf531f09d04e4d6dd15c6c9171a669a416c42fecbe6b8fc5352cc06b2b415e53b"),
        grant=dict(day=day, roster_root=hx(root), rows=rows, pin=hx(cost.GRANT)),
        openings=dict(first_epoch=36, epochs=8,
                      pin="0x77fb1a25af16ff5b3fab5ae3a57d60dcff0d545ea0b78c17dda9b889af79b10b"),
        manifest_pin="0x6a4c2b8ab847b747fa6c665e96674d6e50bd755d90589bb91d34b02889849cbc",
    )


class FrameTest(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prefix = cost.fixed(PREFIX, PREFIX_SHA)
        cls.initial, _, cls.incoming, cls.blocks = decode(prefix.LAYOUT, cls.prefix)
        cls.day = cost.fixed(PREFIX.with_name("trial-01.abi"),
                             "b79dc735292f9de642279df17b40f6c09da9f0c40028232ad908d918f91d8ab8")
        suffix = cost.fixed(PREFIX.with_name("suffix-01.abi"),
                            "bc0ad9dabad3245bfc006f857675b1043c48089df955cc426dbc565104bc019c")
        cls.prior, cls.peaks, cls.batch, cls.claim = decode(frames.BUNDLE, suffix)

    def test_rebuild_exact_enrollment(self):
        value = manifest(self.day)
        self.assertEqual(fixture.keys(value), self.day)
        self.assertEqual([r["key_id"] for r in value["grant"]["rows"]], [hx(e[3]) for e in self.incoming])
        self.assertEqual(value["grant"]["roster_root"], hx(self.blocks[263][1][12]))
        self.assertEqual(self.blocks[263][1][13], value["config"]["cutover_slot"])

    def test_enrollment_contract(self):
        for field, change, error in (
            ("config", dict(cutover_slot=289), "clock or scheme"),
            ("grant", dict(day=20746), "key set"),
            ("openings", dict(epochs=9), "opening window"),
            ("openings", dict(pin=hx(bytes(32))), "opening head"),
        ):
            with self.subTest(field=field, change=change), self.assertRaisesRegex(ValueError, error):
                value = manifest(self.day)
                value[field].update(change)
                fixture.keys(value)
        value = manifest(self.day)
        first = value["grant"]["rows"][0]
        first["vote"] = first["proposal"]
        with self.assertRaisesRegex(ValueError, "key set"):
            fixture.keys(value)

    def test_four_bls_openings_end_before_cutover(self):
        self.assertEqual(wire.pin(self.initial), prefix.ANCHOR)
        self.assertEqual(len(self.blocks), 287)
        self.assertEqual([state[2] for state, _ in self.prior], [264, 272, 280, 287])
        for state, fields in self.prior:
            root = h("BlockRoot.v1", 1, keccak(state_bytes(state)), fields)
            self.assertEqual(frames.prior(self.blocks, state[2], hx(root)), (state, fields))
        self.assertEqual(root, prefix.HEAD)
        with self.assertRaisesRegex(ValueError, "different BLS target"):
            frames.prior(self.blocks, 280, hx(prefix.HEAD))

    def test_prefix_requires_full_release_root_before_replay(self):
        # The first activated root is valid at slot 287 but is not the full release.
        profile = dict(scheduleRoot=hx(self.initial[4][0]))
        with (patch.object(prefix, "load", return_value=profile),
              patch.object(wire, "start", return_value=self.initial),
              patch.object(prefix, "chain") as chain):
            with self.assertRaisesRegex(ValueError, "wrong release"):
                prefix.prefix(PREFIX.parent, Path("."))
            chain.assert_not_called()

    def test_original_bls_control_is_separate(self):
        data = PREFIX.with_name("bls-control.abi").read_bytes()
        (block, state, randao, proposal, (public,), txs), item = decode([wire.FRAME, "bytes"], data)
        self.assertEqual(txs, ())
        late = dict(slot=287, head=hx(prefix.HEAD), uncompressed=hx(public), encoded=hx(item))
        control = dict(slot=288, parent=hx(prefix.HEAD), raw=hx(block), state=hx(state_bytes(state)),
                       randaoUncompressed=hx(randao), proposalUncompressed=hx(proposal), votes=[late], txs=[])
        with patch.object(prefix, "load", return_value=control) as load:
            self.assertEqual(prefix.contrast(PREFIX.parent), data)
            load.assert_called_once_with(PREFIX.with_name("288.json"))
            late["slot"] = 288
            with self.assertRaisesRegex(ValueError, "different control block"):
                prefix.contrast(PREFIX.parent)

    def test_save_preserves_existing_evidence(self):
        path = Mock(spec=Path)
        path.exists.return_value = True
        path.read_bytes.return_value = self.day
        prefix.save(path, self.day)
        with self.assertRaisesRegex(ValueError, "different existing prefix"):
            prefix.save(path, self.prefix)
        path.open.assert_not_called()

    def test_pack_all_frames_including_absent_vote(self):
        self.assertEqual([b[0][2] for b in self.batch], list(range(288, 329)))
        self.assertEqual(sum(bool(b[6]) for b in self.batch), 29)
        self.assertEqual(self.batch[312 - 288][5:7], (0, b""))
        for frame in self.batch:
            with self.subTest(slot=frame[0][2]):
                self.assertEqual(frames.frame(row(frame)), frame)
        self.assertEqual(self.claim[6:458], self.batch[296 - 288][-1][6:458])

    def test_packing_requires_the_trial_clock_and_claim(self):
        item = row(self.batch[2])
        item["votes"][0]["slot"] -= 1
        with self.assertRaisesRegex(ValueError, "unsupported voting window"):
            frames.frame(item)
        for field, change, error in (
            ("finality", dict(member=False), "missing finality"),
            ("nic", dict(key=hx(bytes(len(frames.NIC)))), "different NIC subject"),
        ):
            item = row(self.batch[2])
            item["proofs"][field].update(change)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, error):
                frames.frame(item)
        item = row(self.batch[2])
        item["proofs"]["state_commitment"] = hx(bytes(32))
        with self.assertRaisesRegex(ValueError, "wrong state commitment"):
            frames.frame(item)

    def test_cost_input_must_be_the_original_export(self):
        with patch.object(cost, "chain") as chain:
            with self.assertRaisesRegex(ValueError, "different frozen input"):
                cost.replay(Path("."), PREFIX.with_name("suffix-01.abi"))
            chain.assert_not_called()

    def test_install_uses_the_accepted_old_day_before_opening_new_keys(self):
        plan = bytes.fromhex("52856b412c0ffbe05b3e819b13d842032a3aff582df6000f681e9c1bcf0a7f48")
        pin = bytes.fromhex("8868e690c525a3440bb5af304d647a123b8c36469fd841ceb0ac5a2752fed93f")
        lab = Mock(addresses={"BlsWindow": "old", "TrialDuties": "keys", "ShsRelay": "relay"})
        # The fixture starts with finalized height 264. Only this field is read at install.
        lab.call.side_effect = [prefix.HEAD, self.blocks[263][1][12], plan, pin,
                                bytes(5 * 32) + (264).to_bytes(32, "big") + bytes(6 * 32)]
        actual, batch, claim, weights = cost.install(lab)
        self.assertEqual((actual, batch, claim), (pin, self.batch, self.claim))
        self.assertEqual((sum(weights), sum(weights) - weights[3]), (113464, 96749))
        calls = lab.push.call_args_list
        self.assertEqual(calls[0].args, ("BlsWindow", "constructor", prefix.ANCHOR, self.initial, cost.GRANT))
        self.assertEqual(calls[1].args[:3], ("BlsWindow", "openRoster", 20746))
        for i, start in enumerate(range(0, 287, 12)):
            self.assertEqual(calls[i+2].args, ("BlsWindow", "relay", self.blocks[start:start+12]))
            self.assertEqual(calls[i+2].kwargs, dict(seat=1 + i % 2))
        self.assertEqual(calls[26].args, ("BlsWindow", "openRoster", 20747, self.incoming))
        _, day, heads = decode(fixture.OPENINGS, self.day)
        *binding, init, registration = calls[27].args
        self.assertEqual(binding, ["TrialDuties", "constructor", "old", fixture.MANIFEST, day, heads])
        self.assertEqual(keccak(init).hex(), "8f05c61bdba488aaf6f4ba20e9956463425bf0d4bd4f3947b3fcde1daea00089")
        self.assertEqual(registration, b"")  # Trial 01 uses the original grant pin.
        self.assertEqual(calls[28].args, ("ShsRelay", "constructor", "keys", pin, self.prior, self.peaks))
        self.assertEqual(calls[29].args, ("StateFacts", "constructor", "relay", pin))

    def test_only_fresh_local_chain(self):
        for answers in [["0x1"], ["0x7a69", "0x1"]]:
            rpc = Mock(side_effect=answers)
            with self.assertRaisesRegex(ValueError, "expected new local chain"):
                cost.Lab(rpc, None)

    def delivery(self, data, seat, preview, second="0x12"):
        users = [hx(bytes([i]) * 20) for i in range(1, 4)]
        address, txid, block = hx(bytes([4]) * 20), hx(bytes([5]) * 32), hx(bytes([6]) * 32)
        receipt = dict(transactionHash=txid, blockHash=block, blockNumber="0x1", gasUsed="0xabcd",
                       to=address, status="0x1", contractAddress=None, logs=[], **{"from": users[seat]})
        rpc = Mock(side_effect=["0x7a69", "0x0", users, "0x7a69", "0x12", second, txid, receipt,
                                dict(hash=block, transactions=[txid])])
        lab = cost.Lab(rpc, None)
        lab.addresses["ShsRelay"] = address
        lab.artifacts["ShsRelay"] = dict(abi=[dict(type="function", name="advance", inputs=[dict(type="bytes")])])
        with patch.object(cost, "perf_counter", side_effect=[0, 1, 3]):
            answer, logs = lab.push("ShsRelay", "advance", data, seat=seat, preview=preview)
        self.assertEqual((answer, logs), (b"\x12", []))
        primary, other, sent = [call.args for call in rpc.call_args_list[4:7]]
        self.assertEqual(primary[0], "eth_call")
        self.assertEqual(other, ("eth_call", {**primary[1], "from": users[preview]}, "latest"))
        self.assertEqual(sent, ("eth_sendTransaction", primary[1]))
        self.assertNotIn("value", sent[1])
        record, = lab.receipts
        self.assertEqual((record["seat"], record["preview"], record["sender"]), (seat, preview, users[seat]))
        self.assertEqual(record["gas"], 0xabcd)
        self.assertEqual((record["simulationMs"], record["inclusionMs"]), (1000, 2000))
        return record["size"], record["nonzero"]

    def test_alternate_sender_previews_all_five_batches(self):
        sizes = []
        start = 0
        for i, stop in enumerate((9, 17, 25, 33, 41)):
            data = encode([frames.FRAME + "[]"], [self.batch[start:stop]])
            sizes.append(self.delivery(data, 2 - i % 2, 1 + i % 2))
            start = stop
        self.assertEqual(sizes, [(70212, 61195), (63940, 55881), (61668, 53628), (63940, 55895), (64164, 56152)])

    def test_preview_requires_two_senders_and_one_result(self):
        data = encode([frames.FRAME + "[]"], [self.batch[:9]])
        with self.assertRaisesRegex(ValueError, "different submitter"):
            self.delivery(data, 2, 2)
        with self.assertRaisesRegex(ValueError, "relay-dependent result"):
            self.delivery(data, 2, 1, second="0x13")

    def test_ordered_finality_vote_observation_and_advance(self):
        def word(i):
            return i.to_bytes(32, "big")

        def point(epoch):
            return dict(epoch=epoch, root=hx(word(epoch)))

        after = dict(bits=15, previous_justified=point(36), justified=point(37), finalized=point(36),
                     previous_weight=113464, current_weight=0, oldest_epoch=37)
        block = dict(slot=304, before=dict(finalized=point(35)), after=after, root=hx(word(101)),
                     mix=hx(word(102)), history=hx(word(103)), votes=[dict(slot=303, index=5, target=point(37))])
        self.assertEqual(cost.finality(block), (15, (36, word(36)), (37, word(37)), (36, word(36)), 113464, 0, 37))
        end = (word(0), word(36), word(104), 36, 288, 288, 99)
        lab = Mock(addresses={"ShsRelay": "local"}, receipts=[dict(tx="tx", block="block")])
        logs = []
        for kind, a, b, data in (
            ("Realized(uint64,uint64,bytes32)", 304, 36, word(36)),
            ("FirstVote(uint64,uint32,uint64,bytes32)", 303, 5, word(22681) + word(37)),
            ("Observed(uint64,bytes32,bytes32,bytes32)", 304, 101, word(102) + word(103)),
            ("Advanced(bytes32,uint64,bytes32,uint64)", 36, 288, word(104) + word(99)),
        ):
            logs.append(dict(address="local", removed=False, logIndex=hex(len(logs)), transactionHash="tx",
                             blockHash="block", topics=[hx(keccak(kind.encode())), hx(word(a)), hx(word(b))],
                             data=hx(data)))
        weights = [entry[-1] for entry in self.incoming]
        cost.checked_events(lab, logs, [block], weights, end)
        self.assertEqual(lab.receipts[-1]["events"], [dict(topics=x["topics"], data=x["data"]) for x in logs])
        with self.assertRaisesRegex(ValueError, "different event count"):
            cost.checked_events(lab, logs[:-1], [block], weights, end)
        weights[5] += 1
        with self.assertRaisesRegex(ValueError, "different log data"):
            cost.checked_events(lab, logs, [block], weights, end)
