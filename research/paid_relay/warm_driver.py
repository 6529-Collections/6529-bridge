"""Produce the two-input driver from the archived single-input Rust driver."""
import argparse
from pathlib import Path
import sys

from research.indexed.compile_lab import check, digest, verified


SOURCE = "159cce13f897491c06fa6d8e2fdf7b22d2bd39041861b6b3d4bd56ad8c16e421"
RESULT = "115293e125da031b27a64d5538a5729c2bc372986d51d2babe3bf0f74fa3a02a"
SETUP = """
    let boot=Instant::now();
    let (circuit,stats)=compile_verify_s2_circuit();
    let shared_layout=S3Layout::build();
    let shared_cfg=s3_config_jb122_256x();
    let fixed=build_s3_fixed_poly(&shared_layout,&circuit);
    let vk=build_fixed_vk(&fixed,&shared_cfg);
    assert_eq!(hex(&vk.root),"0x5e8e3dc104e061c9945918ef7a0edebed7519d96cebf292aa2bc2004a217f9f6");
    println!("Ready {:.6}s",boot.elapsed().as_secs_f64());
    let args=env::args().collect::<Vec<_>>();
    assert_eq!(args.len(),3);
    for kind in ["first","routine"] {
        let out=Path::new(&args[1]).join(kind);
        fs::create_dir(&out).unwrap();
        let a=vec![args[0].clone(),String::from("s3"),String::from("selector"),
           format!("{}/s8{}-s1",args[2],kind),format!("{}/s8{}-open/opening",args[2],kind),
           out.to_str().unwrap().to_owned(),format!("{}/room8{}-stage2",args[2],kind)];
"""


def render(path):
    source = verified(path, SOURCE).decode().replace("\r\n", "\n")
    main = source.index("    let now=Instant::now();", source.index("fn main(){"))
    circuit = source.index("    let (circuit,stats)=compile_verify_s2_circuit();")
    witness = source.index("    let perm=keccak_trace_to_perm_states")
    tables = source.rindex("    let layout=S3Layout::build();")
    prove = source.index('    writer("s3.root",&vk.root);', tables)
    job = source[main:circuit].replace("    let a=env::args().collect::<Vec<_>>();", "")
    tail = source[prove:].replace("&cfg", "&shared_cfg").replace("&layout", "&shared_layout")
    driver = (source[:main] + SETUP + job + source[witness:tables] + tail + "\n}\n").encode()
    check(digest(driver) == RESULT, "different warm driver")
    return driver


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--check", type=Path)
    args = parser.parse_args()
    driver = render(args.source)
    if args.check:
        check(args.check.read_bytes() == driver, "compiled driver differs")
    else:
        sys.stdout.buffer.write(driver)
