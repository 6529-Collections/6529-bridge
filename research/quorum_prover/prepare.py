"""Create a minimal application from hash-checked upstream sources."""

from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
REV = "95c6543fc3f200bcfdf3631935617ece4a768398"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sources(source):
    files = {}
    for line in (HERE / "upstream.sha256").read_text().splitlines():
        expected, name = line.split()
        data = (source / name).read_bytes()
        check(
            sha256(data).hexdigest() == expected,
            f"different upstream {name}, expected {REV}",
        )
        files[name] = data.decode()
    return files


def dependencies(files):
    # Keep every remaining version, checksum and feature from upstream.
    unused = {
        "p3-koala-bear",
        "p3-poseidon2",
        "p3-poseidon2-air",
        "p3-security",
        "p3-util",
    }
    manifest = "prover/Cargo.toml"
    files[manifest] = "".join(
        line
        for line in files[manifest].splitlines(True)
        if line.partition(" =")[0] not in unused
    )
    lock = "prover/Cargo.lock"
    head, *entries = files[lock].split("[[package]]\n")
    kept = [head]
    for entry in entries:
        name = entry.split('"')[1]
        if name in {"p3-koala-bear", "p3-monty-31", "p3-poseidon2-air"}:
            continue
        if name == "p3sv-prover":
            for dep in unused:
                entry = entry.replace(f' "{dep}",\n', "")
        kept.append(entry)
    files[lock] = "[[package]]\n".join(kept)


def adapt(files):
    # Select only Goldilocks and wire the existing run_config macro to our trace.
    key = "prover/src/stark.rs"
    s = files[key]
    s = (
        s[: s.index("/// What the prover")]
        + s[s.index("pub const LOG_FINAL") : s.index("/// Fibonacci value")]
        + s[
            s.index("macro_rules! run_config") : s.index(
                "            let (proof, verified, prove_ms, verify_ms, pis)"
            )
        ]
        + """            let (trace, pis) = crate::air::trace(n);
            let (proof, verified, prove_ms, verify_ms) = prove_and_verify!(ApplicationAir {}, trace, pis);
"""
        + s[
            s.index("            if let Err(e)") : s.index(
                "run_config!(\n    run_koalabear8"
            )
        ]
    )
    for old, new in [
        ("FibonacciAir, generate_trace_rows", "ApplicationAir"),
        ("            mode: Mode,\n            statement: Statement,\n", ""),
        ("SerializingChallenger32, ", ""),
        ("use p3_field::PrimeCharacteristicRing;\n", ""),
        ("BinomialExtensionField, ", ""),
        ("use p3_koala_bear::KoalaBear;\n", ""),
        (
            "The two configurations under test: hiding FRI over Goldilocks^3 and KoalaBear^8",
            "Hiding FRI over Goldilocks^3",
        ),
    ]:
        check(s.count(old) == 1, "unexpected prover source")
        s = s.replace(old, new)
    files[key] = s

    key = "prover/src/constraints.rs"
    s = files[key]
    files[key] = (
        s[: s.index("use p3_koala_bear")]
        + """use crate::air::ApplicationAir;

pub fn write(out: &str) {
    std::fs::write(out, program::<Goldilocks, _>(&ApplicationAir {})).expect("write constraints");
}
"""
        + s[s.index("fn program") :]
    )
    # Replace only the example-specific NatSpec in the generator.
    key = "scripts/p3wire.py"
    s = files[key]
    files[key] = (
        s[: s.index("    air_doc = {")]
        + '    air_doc = ("the application AIR (prover/src/air.rs)", '
        '"the canonical public values output by the application trace function")\n'
        + s[s.index('    instance = (f"{f.name}') :]
    )
    for name in ["air.rs", "main.rs"]:
        files["prover/src/" + name] = (HERE / name).read_text(encoding="utf8")


def prepare(source, app):
    files = sources(source)
    dependencies(files)
    adapt(files)
    app.mkdir()
    for name, content in files.items():
        target = app / name
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(content.encode())
    (app / "sol/src/generated").mkdir()
