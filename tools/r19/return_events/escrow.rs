//! Test ETH, independent of the network currency in the gateway example.
use super::{attest, capture, escrow_records, head_of, input_head, profile, restart, Reading, World};
use chain_exec::{
    bridge,
    eth::lines,
    handlers::{self, Cx},
    typed, Signer,
};
use chain_state::{keys, StateProof};
use chain_tx::{
    asset_ops,
    bridge::{asset_of, line_id},
    bridge_ops::{check_burn, BridgeBurn},
    eth_lines::item_for,
    hash::{address_word, hex, keccak256, unhex, unhex32},
    ops::{BalanceTransfer, Op, RECIPIENT_ADDRESS},
};

const DEPOSITOR: [u8; 20] = [0x11; 20];
const RECIPIENT: [u8; 20] = [0x22; 20];

fn start() -> World {
    let mut w = World::new();
    (w.s, w.r) = escrow_records::admitted_with_rules([0; 20]);
    let fixture: serde_json::Value = serde_json::from_str(include_str!("records.json")).unwrap();
    let row = &fixture["admission"];
    let proof = StateProof::decode(&unhex(row["lineProof"].as_str().unwrap()).unwrap()).unwrap();
    proof
        .verify(&unhex32(row["blockRoot"].as_str().unwrap()).unwrap())
        .unwrap();
    assert_eq!(proof.proof.state_key, keys::bridge_line(&line_id(2)));
    assert_eq!(
        (proof.fields.app_state_root, proof.fields.registration_root),
        w.s.roots()
    );

    // The fixed admission snapshot supplies no Ethereum header hashes.
    // Start delivery there with a synthetic head and an empty item list.
    let input = typed::EthInput {
        head: head_of(98, w.head().timestamp),
        ..Default::default()
    };
    typed::put(&mut w.s, &keys::eth_input(), &input).unwrap();
    lines::open(&mut w.s, &w.r).unwrap();
    profile(&mut w);
    w.now = 1_800_002_000_000;
    w
}

fn check(w: &World, depositor: u128, recipient: u128, held: u128, burned: u128) {
    let id = line_id(2);
    let asset = asset_of(&id);
    let balance = |a| w.balance(keys::HolderKind::Address, &address_word(&a), &asset);
    assert_eq!(balance(DEPOSITOR), depositor);
    assert_eq!(balance(RECIPIENT), recipient);
    assert_eq!(bridge::lock_of(&w.s, &id, &w.bline(2)).unwrap(), held);
    let info = typed::get::<typed::Asset, _>(&w.s, &keys::asset(&asset)).unwrap();
    assert_eq!((info.issued, info.burned), (100, burned));
    assert_eq!(depositor + recipient + held + burned, 100);
    assert!(bridge::equations(&w.s).unwrap().is_empty());
}

fn withdraw(w: &mut World) {
    let transfer = BalanceTransfer {
        asset_id: asset_of(&line_id(2)),
        amount: 40,
        recipient_kind: RECIPIENT_ADDRESS,
        recipient: address_word(&RECIPIENT),
        memo: [0; 32],
    };
    w.tx(0, &keccak256(b"test ETH transfer"), |s, cx| {
        let cx = Cx {
            signer: &Signer::PreIdentity { address: DEPOSITOR },
            ..*cx
        };
        asset_ops::check_transfer_asset(&transfer.asset_id, cx.header, &cx.params.rules).unwrap();
        asset_ops::check_transfer_recipient_kind(&transfer.asset_id, transfer.recipient_kind, &cx.params.rules)
            .unwrap();
        handlers::run(s, &cx, &Op::BalanceTransfer(transfer))
    })
    .unwrap();
    check(w, 60, 40, 0, 0);
    let burn = BridgeBurn {
        line_id: line_id(2),
        amount: 15,
        recipient: address_word(&RECIPIENT),
    };
    check_burn(&burn).unwrap();
    w.tx(0, &keccak256(b"test ETH withdrawal"), |s, cx| {
        let cx = Cx {
            signer: &Signer::PreIdentity { address: RECIPIENT },
            ..*cx
        };
        handlers::run(s, &cx, &Op::BridgeBurn(burn))
    })
    .unwrap();
    check(w, 60, 25, 15, 0);
}

pub(super) fn roundtrip() {
    let mut w = start();
    let mut logs = capture(include_str!("escrow.json"));
    assert_eq!(logs.len(), 5);
    let deposits = attest(
        &mut w,
        31,
        Reading {
            head: input_head("escrow", 100, 1_800_001_212),
            logs: Some(logs.drain(..3).collect()),
        },
    );
    let item = item_for(100, &deposits, 0, 2048).unwrap();
    assert_eq!(
        w.apply(&item).unwrap().handled,
        [(4, "cap"), (4, "minimum"), (4, "credited")]
    );
    restart(&mut w, 201);
    assert!(w.apply(&item).is_err());
    check(&w, 100, 0, 0, 0);
    withdraw(&mut w);
    let entry = typed::get::<typed::OutboxEntry, _>(&w.s, &keys::outbox_entry(0)).unwrap();
    assert_eq!(&logs[0].data[64..96], &entry.entry_id);
    assert_eq!(entry.not_before, w.now / 1000);
    assert_eq!(entry.expires_at, 1_800_606_800);
    let root = hex(&chain_tx::outbox::root_of(&w.outbox));
    println!("withdrawal root {root}");
    assert_eq!(
        root,
        "0x344c68ca7318bdfd18c58020a8e6bcedafb4d06df3b1a9eb6ff96b1c2d266d8f"
    );

    // Alternate history with complete coverage and no payment. The hold
    // returns to the withdrawing holder, never to the original depositor.
    let mut expired = super::gateway::world::copy_of(&w);
    expired.now = entry.expires_at * 1000 + u64::from(w.r.eth_min_age_ms) + 60_000;
    assert!(expired.refund(1).is_err());
    let mut head = head_of(102, entry.expires_at);
    head.hash = [0xdd; 32];
    head.receipts_root = [0xee; 32];
    attest(
        &mut expired,
        51,
        Reading {
            head,
            logs: Some(vec![]),
        },
    );
    expired.refund(1).unwrap();
    assert!(expired.refund(1).is_err());
    check(&expired, 60, 40, 0, 0);

    // Ethereum has paid before expiry. Native delivery resumes late.
    w.now = (entry.expires_at + 1) * 1000;
    assert!(w.refund(1).is_err());
    let returns = attest(
        &mut w,
        41,
        Reading {
            head: input_head("escrow", 102, 1_800_002_012),
            logs: Some(logs),
        },
    );
    // The escrow also emitted Payment, which has no validator handler.
    assert_eq!(returns.len(), 1);
    restart(&mut w, 202);
    check(&w, 60, 25, 15, 0);
    assert!(w.refund(1).is_err());
    let item = item_for(102, &returns, 0, 2048).unwrap();
    assert_eq!(w.apply(&item).unwrap().handled, [(1, "executed")]);
    restart(&mut w, 203);
    assert!(w.apply(&item).is_err());
    assert!(w.refund(1).is_err());
    assert_eq!(w.bline(2).executed, 15);
    check(&w, 60, 25, 0, 15);
    println!(
        "deposited 100, paid 15, outstanding 85, input root {}",
        hex(&w.input_root())
    );
}
