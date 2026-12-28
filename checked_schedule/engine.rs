//! An offline driver and disk replay of the six-validator test history.
//! Only the clock, initial daily inputs and transport are supplied here.
mod driver_common;

use chain_block::{
    anchor,
    testing::{tdh_lists_of, validator, N0, NID},
};
use chain_exec::{daily::TdhDailyApply, tdh::HeldLists};
use chain_node::{
    bls::KeysBls,
    driver::{
        inbox::{Caps, Peer, Pushed, Received},
        run::Pass,
        snapshot::Run,
        Core, Ports, ScheduleClock,
    },
    engine::{
        daily::{GivenDays, OwnDay},
        Engine,
    },
    store::{disk::DiskStore, Store},
};
use chain_tx::{
    consensus::{self, AuthKey, Authorization, GenesisAccount, RosterFile},
    hash::{hex, unhex, ZERO32},
    schedule::{decode_schedule_file, encode_schedule_file, schedule_root, Schedule},
};
use driver_common::SetTime;
use keys::bls::SecretKey;
use serde_json::Value;
use std::{
    env, fs,
    path::{Path, PathBuf},
    sync::Arc,
};

type Driver = Core<Engine<DiskStore, Peer>>;

fn genesis(sched: &Schedule) -> anchor::Anchor {
    let domain = consensus::registry_domain();
    let mut accounts = Vec::new();
    for i in 0..6u8 {
        let w = validator(i);
        let sk = SecretKey::from_ikm(&[i + 1; 32]).unwrap();
        let key = AuthKey {
            pubkey: sk.public_key().to_bytes(),
            share: 1,
            pop: sk.sign_chain_pop(&NID, &keys::Address(w.address())).to_bytes(),
        };
        let mut auth = Authorization {
            wallet: w.address(),
            principal: ZERO32,
            auth_version: 1,
            ref_block_number: 0,
            ref_block_hash: ZERO32,
            machine_group: ZERO32,
            keys: vec![key],
            limited_key: None,
            wallet_signature: [0; 65],
        };
        auth.wallet_signature = w.sign(&auth.digest(&NID, &domain));
        accounts.push(GenesisAccount { auth, weight: 100 + 10 * u64::from(i) });
    }
    accounts.sort_by_key(|a| a.auth.wallet);
    let roster = RosterFile { version: consensus::ROSTER_AUTHORIZATIONS, tdh_day: N0 - 1, accounts }.encode().unwrap();
    let schedule = encode_schedule_file(&sched.entries()[..1]).unwrap();
    let files = anchor::GenesisFiles { reservations: None, roster: &roster, schedule: &schedule };
    let mut a = anchor::build(&NID, &domain, &files, &KeysBls::new()).unwrap();
    let ids = chain_tx::identities::IdentitiesFile::default().encode();
    a.start.imports = chain_exec::import::verify_files(sched, &[("identities", &ids)]).unwrap();
    assert!(a.start.imports.unfiled().is_empty());
    assert_eq!(hex(&a.root), "0xe285936cd6cd17795b9a9798153363d914ee439ee4f6f2bb4c68d729d45d43e5");
    a
}

// The same four synthetic inputs as the block producers. Compute the roots
// here so the engine can compare them with the carried daily items.
fn days() -> GivenDays {
    let mut given = GivenDays::new();
    let wallets = (0..6).map(|i| validator(i).address()).collect::<Vec<_>>();
    for day in N0..N0 + 4 {
        let lists = tdh_lists_of(&wallets, 90_000);
        let d = HeldLists::new().insert_lists(day, lists.clone()).unwrap();
        let item = TdhDailyApply {
            cycle_day: day,
            wallet_root: d.wallet_root,
            wallet_count: d.wallet_count,
            changes_root: d.changes_root,
            pairs_root: d.pairs_root,
            actors_root: d.actors_root,
            total_tdh: 540_000,
            ..Default::default()
        };
        given.give(day, OwnDay { item, lists });
    }
    given
}

fn drain(driver: &mut Driver) {
    for _ in 0..32 {
        let p = driver.pass();
        let s = p.snapshot;
        assert_eq!(s.run, Run::Running);
        assert!(s.refusals.is_empty(), "{:?}", s.refusals);
        if !p.again {
            return;
        }
    }
    panic!("driver did not finish its work");
}

fn open(path: &Path, anchor: &anchor::Anchor, schedule: &Schedule, time: &Arc<SetTime>) -> Driver {
    let disk = DiskStore::open(path).unwrap();
    let (engine, opened) =
        Engine::open(disk, anchor, schedule.clone(), Arc::new(KeysBls::new()), Arc::new(days()), Peer::Own).unwrap();
    assert!(opened.left.is_empty() && opened.refused.is_empty());
    let clock = ScheduleClock::new(Arc::new(schedule.clone())).unwrap();
    let mut driver =
        Core::new(engine, anchor.root, opened.into(), clock, time.clone(), Ports::default(), Caps::default());
    drain(&mut driver);
    driver
}

type Consumer = fn(&mut Driver, Option<&[u8]>);

fn read(driver: &mut Driver, row: &Value, consumer: Consumer) -> Vec<u8> {
    let engine = driver.chain();
    let r = engine.finalized_record().unwrap().unwrap();
    assert_eq!(row["finalizedRoot"], hex(&r.root));
    assert_eq!(row["finalizedEpoch"], r.epoch);
    assert_eq!(r.header.slot + 8, row["slot"].as_u64().unwrap());
    assert_eq!(r.header.height + 8, row["height"].as_u64().unwrap());
    assert_eq!(r.root, engine.store().finalized().unwrap().root);
    assert_eq!(r.commitment.app_state_root, engine.store().finalized_state().roots().0);
    let bytes = r.encode();
    consumer(driver, Some(&bytes));
    bytes
}

#[test]
fn replay() {
    run(|_, _| {});
}

fn run(consumer: Consumer) {
    let input = PathBuf::from(env::var_os("STREAM_DIR").unwrap());
    let output = PathBuf::from(env::var_os("RECORD_DIR").unwrap());
    let store = PathBuf::from(env::var_os("ENGINE_STORE").unwrap());
    let load = |name: &str| serde_json::from_slice::<Value>(&fs::read(input.join(name)).unwrap()).unwrap();
    let header = load("header.json");
    let entries = decode_schedule_file(&unhex(header["scheduleFile"].as_str().unwrap()).unwrap()).unwrap();
    assert_eq!(hex(&schedule_root(&entries)), "0xd80d275e45245feee8f7241ed23fcc789f1d1a8c9e2bffb54df50e2357627436");
    let schedule = Schedule::rule19_devnet(entries, NID);
    let anchor = genesis(&schedule);
    let time = SetTime::at(schedule.slot_start_ms(0).unwrap(), true);
    let mut driver = open(&store, &anchor, &schedule, &time);
    assert!(driver.chain().finalized_record().unwrap().is_none());
    consumer(&mut driver, None);

    let prelude = header["prelude"].as_array().unwrap();
    assert_eq!(prelude.len(), 7);
    for slot in 1..=478 {
        let ms = schedule.slot_start_ms(slot).unwrap();
        time.set(ms + 1);
        drain(&mut driver);
        // Fork choice can advance at the tick. The old head cannot yet
        // supply the newly finalized checkpoint's realized finality.
        if matches!(slot, 444 | 468 | 478) {
            assert!(driver.chain().finalized_record().unwrap().is_none(), "early export at slot {slot}");
            consumer(&mut driver, None);
        }
        let row = if slot < 432 {
            let Some(row) = prelude.iter().find(|row| row["slot"] == slot) else { continue };
            row.clone()
        } else {
            load(&format!("{slot}.json"))
        };
        let bytes = unhex(row["raw"].as_str().unwrap()).unwrap();
        let received = Received { bytes, received_ms: ms + 1, ticket: None };
        let pushed = driver.inboxes().blocks.push(Peer::Net("test".into()), received);
        assert!(matches!(pushed, Pushed::Queued));
        drain(&mut driver);
        let head = driver.chain().tree().head();
        assert_eq!(hex(&head), row["root"], "head at slot {slot}");
        assert_eq!(driver.choice().unwrap().head(), Some(head));
        if matches!(slot, 444 | 468 | 478) {
            let record = read(&mut driver, &row, consumer);
            drop(driver);
            driver = open(&store, &anchor, &schedule, &time);
            assert_eq!(driver.chain().tree().head(), head);
            assert_eq!(read(&mut driver, &row, consumer), record);
            let height = slot - 432;
            fs::write(output.join(format!("{height}.bin")), record).unwrap();
            println!("slot {slot} finalized height {height}, identical after reopening the store");
        }
    }
    assert_eq!(
        hex(&driver.chain().tree().head()),
        "0x5fad4abc4ae7c17d57a66b323c7a8bca0a38d5f4f7369b6eca289a175bdda1bc"
    );
}
