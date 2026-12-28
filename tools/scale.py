"""Regenerate 392 independent public test keys and signatures for a cost measurement."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from eth_hash.auto import keccak
from .dummy import FIX, key, sign

N = 392
LABEL = keccak(b"6529.measurement.only.equal.weights.slh-sha2-128s.v1")


def main():
    with ThreadPoolExecutor(12) as pool:
        keys = list(pool.map(key, range(1000, 1000+N)))
        pubs = [k[0] for k in keys]
        if len(set(pubs)) != N:
            raise RuntimeError("duplicate fixture key")
        roster = b"".join(pubs)
        digest = keccak(LABEL + keccak(roster))
        print("Equal-weight synthetic roster", keccak(roster).hex(), flush=True)
        print("Measurement digest", digest.hex(), flush=True)
        signatures = b"".join(pool.map(lambda pair: sign(pair[1], digest), keys))
    blob = roster + signatures
    print("Fixture bytes", len(blob), "sha256", sha256(blob).hexdigest(), flush=True)
    (FIX / "scale.bin").write_bytes(blob)


if __name__ == "__main__":
    main()
