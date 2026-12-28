"""Join the vote exporter and compact openings on one checked native import."""

from hashlib import sha256

from checked_schedule import run_native_evidence as evidence
from checked_schedule import run_native_history as history
from tools.r19 import compact_input

REVISION = "756669ad3bce2bfc89af45da0f9fca295fac6674"
SOURCE = "c899c025041218f8104b7f90d0f5ea4d8090f26ed3bea8a1098757396074947b"


def once(src, needle, new):
    if src.count(needle) != 1:
        raise ValueError(needle)
    return src.replace(needle, new)


def add_capture(client):
    package, name, initial = evidence.install_reader(client)
    folder = client / "crates" / name / "src"
    opening = compact_input.SOURCE.read_text().split("fn main() ->", 1)[0]
    opening = once(opening, "mod native_history;", "use crate::native_history;")
    opening = once(opening, "use serde_json::{json, Value};", "use serde_json::json;")
    opening = once(
        opening,
        "use std::{collections::BTreeMap, env, fs, path::PathBuf};",
        "use std::collections::BTreeMap;",
    )
    main = (folder / "main.rs").read_text()
    main = once(main, "mod native_history;", "mod native_history;\nmod compact_input;")
    main = once(
        main,
        "let mut export = Export::new(&g)?;",
        """let mut export = Export::new(&g)?;
        let mut proof_rows = std::collections::BTreeMap::new();
        let mut last = 0;
        let proofs = output.with_file_name("openings");
        if proofs.exists() { return Err("occupied proof destination".into()); }""",
    )
    main = once(
        main,
        "export.push(&g, driver, held, block)",
        """export.push(&g, driver, held, block)?;
            compact_input::capture(&g, driver, held, last, &mut proof_rows)?;
            last = block.header.slot / 8;
            Ok(())""",
    )
    main = once(
        main,
        "export.save(output)?;",
        """export.save(output)?;
        fs::create_dir(&proofs)?;
        for (file, bytes) in proof_rows { fs::write(proofs.join(file), bytes)?; }""",
    )
    h = sha256(bytes.fromhex(initial))
    for n, x in (("main.rs", main), ("compact_input.rs", opening)):
        v = x.encode()
        (folder / n).write_bytes(v)
        h.update(len(v).to_bytes(8, "big") + v)
    if h.hexdigest() != SOURCE:
        raise ValueError("Reader source differs from the measured build")
    return package, name, SOURCE


def reader(validator, work):
    exe, source = history.build_pinned(validator, work, add_capture, REVISION)
    if source != SOURCE:
        raise ValueError("Unexpected native reader")
    return exe
