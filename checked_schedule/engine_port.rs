//! Exercise the actual local read command via the driver's API inbox.
use super::*;
use chain_node::read::ports::finalized_record_command;
use std::sync::mpsc;

#[test]
fn via_port() {
    run(|driver, expected| {
        let (tx, rx) = mpsc::channel();
        let command = finalized_record_command::<DiskStore>(Box::new(move |value| tx.send(value).unwrap()));
        let pushed = driver.inboxes().api.push(Peer::Own, command);
        assert!(matches!(pushed, Pushed::Queued));
        drain(driver);
        assert_eq!(rx.try_recv().unwrap().as_deref(), expected);
    });
}
