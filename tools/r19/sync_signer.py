"""Disposable offline signer for synthetic synchronized duties.

A journal records reservations, never a seed. Process loss means permanent
retirement. Python cannot guarantee memory erasure or protect cloned process
images. A real deployment needs non-clonable key custody and an independent
monotonic witness before signing. This lab provides neither.
"""

from hashlib import sha256
from importlib.metadata import version
import os
from pathlib import Path
from threading import Lock
from types import ModuleType


# ethereum/lean-xmss 85ea0cc29991a8fd3a25fc9ccba0f1282253f468, evm/xmss.py (LF).
_DIGEST = "a15f404e7cd59669d419e44dfdbd8934d34dccebfae18ca51377dd28792dcb5a"
NATIVE_VERSION = "0.26.0"


class _Reference(ModuleType):
    def __init__(self, path):
        source = Path(path).read_bytes()
        if sha256(source).hexdigest() != _DIGEST:
            raise ValueError("unexpected leanXMSS reference bytes")
        super().__init__("pinned_lean_xmss")
        # Execute only the checked buffer. No second read or bytecode cache.
        exec(compile(source, "evm/xmss.py", "exec"), self.__dict__)


def reference(path):
    return _Reference(path)


class LeanReference:
    """Optional leanVM binding, installed separately from a verified wheel."""

    def __init__(self):
        if version("py-lean-pq") != NATIVE_VERSION:
            raise ValueError(f"expected py-lean-pq=={NATIVE_VERSION}")
        import py_lean_pq

        self.binding = py_lean_pq
        self.accepted = 0

    def keygen_range(self, seed, first, last):
        if first != 0 or not 0 <= last < 64 or (last + 1) & last:
            raise ValueError("invalid pruned interval")
        key = self.binding.XmssSecretKey.from_seed_pruned(seed, last.bit_length())
        if key.leaf_indices != (first, last) or len(key.public_key) != 40:
            raise ValueError("unexpected native key format")
        return key.public_key, key

    @staticmethod
    def sign(key, leaf, message):
        return key.sign(message, leaf)

    def verify(self, key, message, signature):
        try:
            result = self.binding.xmss_verify(key, message, signature)
        except self.binding.LeanPqError:
            return False
        if result is not None:
            raise RuntimeError("unexpected native verification result")
        self.accepted += 1
        return True


class TrialSigner:
    """Use one fresh directory per pruned key, from 0 to 2**b-1 inclusive."""

    def __init__(self, xmss, first, last, workdir):
        if not isinstance(xmss, (_Reference, LeanReference)):
            raise ValueError("supply the pinned reference")
        if (type(first) is not int or type(last) is not int or first != 0
                or not 0 <= last < 64 or (last + 1) & last):
            raise ValueError("invalid trial leaf range")
        self._pid = os.getpid()
        self._lock = Lock()
        self._xmss = xmss
        self._next, self._last = first, last
        directory = Path(workdir).resolve()
        directory.mkdir(parents=True, exist_ok=True)
        self._journal = directory / "reservations.txt"
        self._secret = None
        # Exclusive creation prevents reusing a previous signer's directory.
        with self._journal.open("xb") as f:
            self._public, key = xmss.keygen_range(os.urandom(32), first, last)
            fingerprint = sha256(self._public).hexdigest()
            self._expected = f"trial-v1 {fingerprint} {first} {last}\n".encode("ascii")
            f.write(self._expected)
            f.flush()
            os.fsync(f.fileno())
        self._secret = key

    @property
    def public_key(self):
        return self._public

    def __reduce_ex__(self, protocol):
        raise TypeError("a trial signer cannot be copied or serialized")

    def _check(self):
        with self._journal.open("rb") as f:
            if f.read(len(self._expected) + 1) != self._expected:
                raise RuntimeError("reservation journal mismatch")

    def _append(self, row):
        self._check()
        with self._journal.open("ab") as f:
            f.write(row)
            f.flush()
            os.fsync(f.fileno())
        self._expected += row
        self._check()

    def sign(self, leaf: int, message: bytes) -> bytes:
        if os.getpid() != self._pid:
            raise RuntimeError("cannot use inherited signer")
        with self._lock:
            if self._secret is None:
                raise RuntimeError("trial signer retired")
            if type(leaf) is not int or not self._next <= leaf <= self._last:
                raise ValueError("stale or out-of-range leaf")
            if type(message) is not bytes or len(message) != 40:
                raise ValueError("expected 40 message bytes")

            # Burn every skipped leaf as well. Retire the key on any ambiguous
            # outcome, including failed I/O, interrupted signing or failed verification.
            try:
                self._next = leaf + 1
                self._append(f"reserve {leaf}\n".encode("ascii"))
                sig = self._xmss.sign(self._secret, leaf, message)
                if (type(sig) is not bytes or len(sig) != 2264
                        or sig[:4] != leaf.to_bytes(4, "big")
                        or not self._xmss.verify(self._public, message, sig)):
                    raise RuntimeError("invalid trial signature")
                self._check()
                if leaf == self._last:
                    self._secret = None
                    self._append(b"retired\n")
                return sig
            except BaseException:
                self._secret = None
                raise

    def close(self):
        if os.getpid() != self._pid:
            raise RuntimeError("cannot retire inherited signer")
        with self._lock:
            if self._secret is not None:
                self._secret = None
                self._append(b"retired\n")
