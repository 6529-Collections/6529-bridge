//! Offline deterministic re-creation of a single archived synthetic history.
#![allow(dead_code, unexpected_cfgs)]
use chain_tx::hash::B32;
use std::path::Path;
mod bootstrap;
mod compact;
mod devnet_chain;
mod evidence;
mod generate;
mod native_history;
mod network;

fn main() -> bootstrap::Result<()> {
    let args = std::env::args_os().skip(1).collect::<Vec<_>>();
    let [flag, root, selection, reference] = args.as_slice() else {
        return Err("expected --synthetic-long6529a NEW_DIR SNAPSHOT PACKED_CE".into());
    };
    if flag != "--synthetic-long6529a" {
        return Err("synthetic fixture flag required".into());
    }
    generate::run(
        Path::new(root),
        selection.to_str().ok_or("snapshot name")?,
        Path::new(reference),
    )
}
