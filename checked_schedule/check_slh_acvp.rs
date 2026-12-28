//! Offline RustCrypto companion to check_slh_acvp.py, which pins the NIST inputs.

use slh_dsa::{Shake128s, Signature, VerifyingKey};
use std::{env, fs, path::PathBuf};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let root = PathBuf::from(env::args_os().nth(1).ok_or("missing ACVP directory")?);
    for (case, message_len, context_len) in [(337, 6408, 141), (345, 6810, 136)] {
        let folder = root.join(case.to_string());
        let key = fs::read(folder.join("pk"))?;
        let signature = fs::read(folder.join("signature"))?;
        let message = fs::read(folder.join("message"))?;
        let context = fs::read(folder.join("context"))?;
        if message.len() != message_len || context.len() != context_len {
            return Err("unexpected ACVP message or context length".into());
        }
        let pk = VerifyingKey::<Shake128s>::try_from(key.as_slice())
            .map_err(|_| "invalid ACVP public key")?;
        let sig = Signature::<Shake128s>::try_from(signature.as_slice())
            .map_err(|_| "invalid ACVP signature")?;
        pk.try_verify_with_context(&message, &context, &sig)
            .map_err(|_| "verification failed")?;
        println!("RustCrypto verified SLH-DSA-SHAKE-128s group 25 case {case}");
    }
    Ok(())
}
