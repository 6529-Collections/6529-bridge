//! Review only this historical fixture. The trust anchor and the accepted BLS parent
//! are external. Only the native consensus program and public checks authorize an endpoint.
use super::{
    hash, hex,
    native::{Word, finality, from_hex, tag},
    word,
};
const PRINCIPAL: &str = "c08bd623d2be33093dad3e6b4c9a76ae507231fe4d9c50a3b42930cf3aae5d9c";
const APPROVED: [(usize, &str); 15] = [
    (
        1,
        "32d8d9bb8310c48d0598cb408da790c452a6195e7af21e431c5e86a4843b9462",
    ),
    (
        2,
        "b816f79dd1ae643bcd1c31617a5fadcfaddbb79c99eb041964cda7a6b29050a8",
    ),
    (
        3,
        "401bd7ec6b94957b049baccb968ee3d2e8b67507c6766fba4e69695cf6fd9660",
    ),
    (
        4,
        "bb620603f88caf9e45fb3d0d6afc3659e130555ee83be9db3a2052f1d1d39a30",
    ),
    (
        5,
        "41e6bc46e722ffad25af19556a35515193db1d56a68b7797d64c98edb313d5a0",
    ),
    (
        6,
        "516b69653c8e92b4b22bb072e6d74b7c8a1df914fc6c83f0547a9a5e4d8c8c00",
    ),
    (
        7,
        "5d10223c21f00f64b2ea35f333d3b6726968927b65904feabea18c51d4efd203",
    ),
    (
        8,
        "bf41e3f30404715cab489017f0061c36bd74eaa6b69010307bf0b93728cfb1b8",
    ),
    (
        9,
        "65af75b3cf856622643e2e21ba91728a6353f6acf60668224a4108ea9d279d1f",
    ),
    (
        10,
        "63004baf5d03ef37aaacbcaf714ed4547f8e9b2cb63afc2d997130f4b0719e43",
    ),
    (
        32,
        "eb0d56ac10d3f89d9e9270a53514be701dca32f2a3eef8604783a33c57ad0a47",
    ),
    (
        33,
        "3069d792b256c80487fab0be8ec5c702c15e6921b9ce935e8357e0dbb540ac96",
    ),
    (
        34,
        "bcc7a65ea5ba3b1338432f84a93839d0eb1442283164c1fe8bce40c4158e300f",
    ),
    (
        77,
        "ccaf5000b652cd2f08126769e42c72d1c397df6c62eabe22f2f7342ae05946b1",
    ),
    (
        78,
        "2dde5178431be74678ecd0c3bd3f8da4cc302578cfc6e082230cbe4a5cb841a0",
    ),
];

fn metric_path() -> Word {
    let mut key = Vec::from(hash(b"6529.StatePath.v1"));
    key.extend([7, 4, 1]);
    key.extend(from_hex(PRINCIPAL));
    key.push(2);
    key.extend([0; 32]);
    hash(&key)
}
pub(super) fn public(data: &[u8]) -> Result<(), String> {
    if data.len() != 119 * 32 {
        return Err("wrong public width".into());
    }
    let w = data.as_chunks::<32>().0;
    for (i, pin) in APPROVED {
        if w[i] != from_hex(pin) {
            return Err("wrong prior branch".into());
        }
    }
    if w[0] != hash(b"6529.Pilot.RotationFinality.v1")
        || w[23] != word(898)
        || w[24] != word(240)
        || w[25] == word(0)
        || w[26] == word(0)
        || w[8]
            != tag(
                b"6529.NativeShsConfig.v1",
                &[w[1], w[3], w[4], word(288), word(1), word(1)],
            )
    {
        return Err("different native duty domain".into());
    }
    for (base, parent) in [(13, 9), (16, 19)] {
        if w[base] == word(0)
            || w[base + 1] == word(0)
            || w[parent] == word(0)
            || tag(
                b"6529.TrialManifest.v1",
                &[w[8], w[base], w[base + 1], w[parent], word(1)],
            ) != w[base + 2]
        {
            return Err("different enrollment manifest".into());
        }
    }
    if w[20] != metric_path()
        || w[21..=22]
            .iter()
            .any(|x| x[..4] != [7, 4, 0, 1] || x[28..] != [0; 4])
    {
        return Err("different rating path or encoding".into());
    }
    finality(w)
}
fn one(w: &[Word], point: &[Word], day: usize) -> Result<String, String> {
    let slot = [552u64, 584][day - 1];
    let rule = day as u64 + 1;
    let epoch = slot / 8;
    let time = 20746 * 86400000 + slot * 300000;
    let (next, start) = if day == 1 {
        (w[12], word(576))
    } else {
        (word(0), word(0))
    };
    let state = tag(b"6529.State.v2", &point[1..]);
    let root = tag(b"6529.BlockRoot.v1", &[word(1), state, point[0]]);
    if root != w[epoch as usize - 1]
        || point[1] != w[1]
        || point[2] != word(rule)
        || point[3] != word(slot)
        || point[4] != word(time)
        || point[5] != word(epoch)
        || point[12] != w[10 + day]
        || point[13] != next
        || point[14] != start
        || point[17] != w[5 + day]
    {
        return Err("different selected endpoint".into());
    }
    let v = w[20 + day];
    let sum = i128::from_be_bytes(v[4..20].try_into().unwrap());
    let raters = u64::from_be_bytes(v[20..28].try_into().unwrap());
    Ok(format!(
        concat!(
            "{{\"height\":{},\"epoch\":{},\"observed_at\":{},\"time_ms\":{},\"rule\":{},",
            "\"block_root\":\"0x{}\",\"state_commitment\":\"0x{}\",\"app_root\":\"0x{}\",",
            "\"registration_root\":\"0x{}\",\"history\":\"0x{}\",\"nic\":\"{}\",\"raters\":{}}}"
        ),
        slot,
        epoch,
        slot + 16,
        time,
        rule,
        hex(&root),
        hex(&state),
        hex(&point[6]),
        hex(&point[7]),
        hex(&point[16]),
        sum,
        raters
    ))
}
pub(super) fn observations(data: &[u8], points: &[u8]) -> Result<String, String> {
    if points.len() != 1152 {
        return Err("wrong endpoint width".into());
    }
    let w = data.as_chunks::<32>().0;
    let p = points.as_chunks::<32>().0;
    // public() has already checked both weights against the epoch replay.
    let before = u64::from_be_bytes(w[30][24..].try_into().unwrap());
    let after = u64::from_be_bytes(w[31][24..].try_into().unwrap());
    let carried = after.checked_sub(before).ok_or("invalid carried weight")?;
    let first = one(w, &p[..18], 1)?;
    let second = one(w, &p[18..], 2)?;
    Ok(format!(
        concat!(
            "{{\"scope\":\"trial-03-offline\",\"network\":\"0x{}\",\"parent\":\"0x{}\",",
            "\"statement\":\"0x{}\",\"principal\":\"0x{}\",\"weight_before\":{},",
            "\"carried\":{},\"weight_after\":{},\"records\":[{},{}]}}"
        ),
        hex(&w[1]),
        hex(&w[9]),
        hex(&hash(data)),
        PRINCIPAL,
        before,
        carried,
        after,
        first,
        second
    ))
}
