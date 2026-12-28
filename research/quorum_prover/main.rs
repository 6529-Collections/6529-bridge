// SPDX-License-Identifier: MIT OR Apache-2.0
// Application driver for the upstream Goldilocks prover and reference wire exporter.
mod air;
mod constraints;
mod stark;
mod tape;

use std::{env, fs, path::Path};

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    let log_rows = args[0].parse::<usize>().expect("log rows");
    assert!(matches!(log_rows, 6 | 10));
    let dir = Path::new(&args[1]);
    fs::create_dir_all(dir).unwrap();
    constraints::write(dir.join("constraints.json").to_str().unwrap());
    let (run, proof) = stark::run_goldilocks3(log_rows, 21, 7);
    let kinds: String = run.tape.iter().map(|(k, _)| *k).collect();
    let data: Vec<_> = run.tape.iter().map(|(_, h)| format!("0x{h}")).collect();
    let tape =
        serde_json::json!({"kinds": kinds, "data": data, "public_values": run.public_values});
    fs::write(dir.join("tape.json"), tape.to_string()).unwrap();
    fs::write(dir.join("proof.json"), proof.to_string()).unwrap();
    fs::write(dir.join("run.json"), serde_json::to_vec(&run).unwrap()).unwrap();
    if !run.verified {
        std::process::exit(2);
    }
}
