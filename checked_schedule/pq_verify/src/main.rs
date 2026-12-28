//! Offline interoperability check for pure SLH-DSA with an empty context.
//! The caller must separately authenticate keys, messages and voting weight.

use serde::Deserialize;
use serde_json::value::RawValue;
use slh_dsa::{ParameterSet, Sha2_128s, Shake128s, Signature, VerifyingKey};
use std::{env, fs::File, io::Read};

const MAX_FILE: u64 = 2 * 1024 * 1024;
const MAX_RECORDS: usize = 64;
const ACCOUNT_SUITE: &str = "SLH-DSA-SHAKE-128s";

#[derive(Clone, Copy)]
enum Profile {
    Bridge,
    Account,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Record<'a> {
    key: &'a str,
    message: &'a str,
    signature: &'a str,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct AccountRecord<'a> {
    suite: &'a str,
    key: &'a str,
    message: &'a str,
    signature: &'a str,
}

fn decode<const N: usize>(s: &str) -> Result<[u8; N], &'static str> {
    if s.len() != 2 * N || s.bytes().any(|b| b.is_ascii_uppercase()) {
        return Err("expected fixed-width lowercase hex");
    }
    let mut bytes = [0; N];
    hex::decode_to_slice(s, &mut bytes).map_err(|_| "invalid hex")?;
    Ok(bytes)
}

fn check<P: ParameterSet>(r: Record<'_>) -> Result<(), &'static str> {
    let key = decode::<32>(r.key)?;
    let message = decode::<32>(r.message)?;
    let signature = decode::<7856>(r.signature)?;
    let pk = VerifyingKey::<P>::try_from(key.as_slice()).map_err(|_| "invalid key")?;
    let sig =
        Signature::<P>::try_from(signature.as_slice()).map_err(|_| "invalid signature encoding")?;
    pk.try_verify_with_context(&message, &[], &sig)
        .map_err(|_| "signature verification failed")
}

fn verify_profile(input: &[u8], profile: Profile) -> Result<usize, &'static str> {
    let rows: Vec<&RawValue> = serde_json::from_slice(input).map_err(|_| "expected JSON array")?;
    if !(1..=MAX_RECORDS).contains(&rows.len()) {
        return Err("expected 1 to 64 records");
    }
    for row in &rows {
        // A derived struct alone also accepts a positional array.
        if !row.get().starts_with('{') {
            return Err("expected record object");
        }
        // The caller selects one profile for the whole batch. Never infer it
        // from byte lengths or try a different scheme after a failed check.
        match profile {
            Profile::Bridge => {
                let r = serde_json::from_str(row.get()).map_err(|_| "invalid record")?;
                check::<Sha2_128s>(r)?;
            }
            Profile::Account => {
                let r: AccountRecord =
                    serde_json::from_str(row.get()).map_err(|_| "invalid account record")?;
                if r.suite != ACCOUNT_SUITE {
                    return Err("wrong account suite");
                }
                check::<Shake128s>(Record {
                    key: r.key,
                    message: r.message,
                    signature: r.signature,
                })?;
            }
        }
    }
    Ok(rows.len())
}

fn main() -> Result<(), &'static str> {
    let mut args = env::args_os().skip(1);
    let (profile, path, suite) = match (args.next(), args.next(), args.next()) {
        (Some(path), None, None) if path != "--account-shake-128s" => {
            (Profile::Bridge, path, "SLH-DSA-SHA2-128s")
        }
        (Some(flag), Some(path), None) if flag == "--account-shake-128s" => {
            (Profile::Account, path, ACCOUNT_SUITE)
        }
        _ => return Err("usage: pq-verify [--account-shake-128s] FILE.json"),
    };
    let mut input = Vec::new();
    File::open(path)
        .and_then(|f| f.take(MAX_FILE + 1).read_to_end(&mut input))
        .map_err(|_| "cannot read input")?;
    if input.len() as u64 > MAX_FILE {
        return Err("input exceeds 2 MiB");
    }
    println!(
        "Verified {} {suite} signatures",
        verify_profile(&input, profile)?
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{Value, json};

    fn verify(input: &[u8]) -> Result<usize, &'static str> {
        verify_profile(input, Profile::Bridge)
    }

    #[test]
    fn account_requires_explicit_tag_and_rejects_relabelled_sha2() {
        let mut row = openssl_record();
        let account =
            |r: &Value| verify_profile(json!([r]).to_string().as_bytes(), Profile::Account);
        assert_eq!(account(&row), Err("invalid account record"));
        row["suite"] = json!("SLH-DSA-SHA2-128s");
        assert_eq!(account(&row), Err("wrong account suite"));
        row["suite"] = json!(ACCOUNT_SUITE);
        assert_eq!(account(&row), Err("signature verification failed"));
        assert!(verify(json!([row]).to_string().as_bytes()).is_err());
    }

    fn openssl_record() -> Value {
        // Use the same fixture as Solidity's testOpenSSLKnownAnswer.
        let (key, sig) = include_bytes!("../../../fixtures/sig.bin").split_at(32);
        json!({"key": hex::encode(key), "message": "00".repeat(32), "signature": hex::encode(sig)})
    }

    #[test]
    fn verifies_openssl_fixture_and_checks_every_record() {
        let good = openssl_record();
        assert_eq!(verify(json!([good]).to_string().as_bytes()), Ok(1));
        for field in ["message", "key", "signature"] {
            let mut changed = good.clone();
            let mut data = hex::decode(good[field].as_str().unwrap()).unwrap();
            data[0] ^= 1;
            changed[field] = json!(hex::encode(data));
            assert_eq!(
                verify(json!([good, changed]).to_string().as_bytes()),
                Err("signature verification failed")
            );
        }
    }

    #[test]
    fn requires_exact_hex_and_record_shape() {
        let good = openssl_record();
        for field in ["key", "message", "signature"] {
            let s = good[field].as_str().unwrap();
            for value in [
                s[2..].to_owned(),
                format!("{s}00"),
                format!("AA{}", &s[2..]),
            ] {
                let mut bad = good.clone();
                bad[field] = json!(value);
                assert!(verify(json!([bad]).to_string().as_bytes()).is_err());
            }
        }
        let mut extra = good.clone();
        extra["suite"] = json!("other");
        assert!(verify(json!([extra]).to_string().as_bytes()).is_err());
        let positional = json!([[good["key"], good["message"], good["signature"]]]);
        assert!(verify(positional.to_string().as_bytes()).is_err());
    }

    #[test]
    fn rejects_empty_oversized_or_invalid_batches() {
        assert!(verify(b"[]").is_err());
        assert!(verify(b"{}").is_err());
        assert!(verify(b"[{}] trailing").is_err());
        assert!(verify(json!(vec![0; MAX_RECORDS + 1]).to_string().as_bytes()).is_err());
    }
}
