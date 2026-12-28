//! Verify the fixed Trial 03 execution and then decode its historical records.
use keccak256::hash;
mod native;
mod read;

const PROGRAM: &str = "9dc50f4b8d2fdb66c0284fcba4faf06737f7696d86802b67eed3c0fc6bea9716";
const STATEMENT: &str = "24690cd1aca7b2caafe17db658223d9a2170ccd1fe0dc6a545e4d73cbe002916";
const PUBLIC: &[u8; 3808] = include_bytes!("../public.bin");
const ENDPOINTS: &[u8; 1152] = include_bytes!("../endpoints.abi");
const PROOF: &[u8; 203264] = include_bytes!("../proof.bin");

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn word(value: u64) -> [u8; 32] {
    let mut b = [0; 32];
    b[24..].copy_from_slice(&value.to_be_bytes());
    b
}

fn main() -> Result<(), String> {
    let source = include_str!("../guest.dsl");
    let program: isa::Program = zkdsl_compiler::compile(&zkdsl_compiler::parse(source)?).into();
    let code = program.bytecode();
    if code.len() != 8_388_608 || hex(&code.fiat_shamir_iv()) != PROGRAM {
        return Err("wrong program".into());
    }
    let statement = hash(PUBLIC);
    if hex(&statement) != STATEMENT {
        return Err("wrong public statement".into());
    }
    read::public(PUBLIC)?;
    let checked = verifier::verify_execution(code, &statement, PROOF)
        .map_err(|e| format!("execution proof refused {e:?}"))?;
    if checked.log_inv_rate != 4
        || checked.table_rows != [858002, 854185, 428981, 81725, 57888, 313364]
    {
        return Err("wrong proof profile".into());
    }
    let result = read::observations(PUBLIC, ENDPOINTS)?;
    println!("{result}");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn changed_proof_or_public_input() {
        let source = include_str!("../guest.dsl");
        let program: isa::Program =
            zkdsl_compiler::compile(&zkdsl_compiler::parse(source).unwrap()).into();
        let code = program.bytecode();
        let pi = hash(PUBLIC);
        verifier::verify_execution(code, &pi, PROOF).expect("archived proof");
        let mut changed = PROOF.to_vec();
        *changed.last_mut().unwrap() ^= 1;
        assert!(verifier::verify_execution(code, &pi, &changed).is_err());
        let mut input = *PUBLIC;
        input[21 * 32 + 19] ^= 1; // Direct NIC sum at the first endpoint.
        assert!(verifier::verify_execution(code, &hash(&input), PROOF).is_err());
    }

    #[test]
    fn changed_consensus_or_endpoint() {
        read::public(PUBLIC).unwrap();
        for i in [2, 8, 15, 18, 20, 27, 28, 29, 30, 31] {
            let mut changed = *PUBLIC;
            changed[32 * i + 31] ^= 1;
            assert!(read::public(&changed).is_err(), "word {i}");
        }
        for i in [0, 6, 18, 24] {
            let mut changed = *ENDPOINTS;
            changed[32 * i] ^= 1;
            assert!(read::observations(PUBLIC, &changed).is_err(), "word {i}");
        }
    }
}
