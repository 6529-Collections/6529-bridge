"""Read historical fixtures from either pinned Validator revision."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
from subprocess import DEVNULL, check_output, run

import rlp

from . import verify
from .beacon import Anchor, finalize, raw, require, root
from .receipts import Log, receipt_log

# The original revision also pins the separate compatibility vectors in tools/compat.py.
REV = '6ebcf2443a1d10e8b84b20f5ec53c684c30c97b5'
PUBLIC_REV = 'bd0c6069bf03b4440a83034741d14a91654fd318'
HISTORICAL = Anchor(
    bytes.fromhex('06d868f6cb5f982d333bbc439caa92c88d8ff7be357bf07ac921d573a63201b3'),
    bytes.fromhex('4b363db94e286120d76eb905340fdd4e54bfe9f06bf33ff6cf5ad27f511bfe95'))
AS_OF_SLOT = 15432657
DEC_11_SLOT = 15843598  # 2026-12-11 00:00 UTC, rounded to the slot containing this time


def load(repository, crate, name, expected=None):
    git = ['git', '--no-lazy-fetch', '-C', str(repository.resolve())]
    # Both commits contain identical JSON blobs. Never use a moving branch or
    # silently substitute a different file if the selected revision lacks it.
    present = run([*git, 'cat-file', '-e', PUBLIC_REV + '^{commit}'], stderr=DEVNULL, check=False)
    revision = PUBLIC_REV if present.returncode == 0 else REV
    ref = f'{revision}:crates/{crate}/tests/fixtures/{name}.json'
    content = check_output([*git, 'show', ref])
    if expected:
        require(sha256(content).hexdigest() == expected, "fixture hash")
    return json.loads(content)


def read_beacon(repository):
    manifest = load(repository, 'lightclient', 'manifest')

    def beacon(name):
        doc = load(repository, 'lightclient', name, manifest['sha256'][name + '.json'])
        for envelope in doc if type(doc) is list else [doc]:
            require(envelope['version'] == 'fulu', "unexpected vector fork")
        return doc

    bootstrap = beacon('bootstrap')['data']
    updates = [obj['data'] for obj in beacon('updates')]
    updates.append(beacon('finality_update')['data'])
    block = load(repository, 'lightclient', 'execution_block',
                 manifest['sha256']['execution_block.json'])['result']
    return {'bootstrap': bootstrap, 'updates': updates,
            'block': {k: block[k] for k in ('number','hash','receiptsRoot')}}


def historical_finality(repository=None, write=False):
    # Just public headers, committee keys, signatures and branches. No transaction bodies.
    file = Path(__file__).with_name('beacon-26193566.json.gz')
    if repository:
        original = read_beacon(repository)
        if write:
            compact = json.dumps(original, separators=(',', ':')).encode()
            file.write_bytes(gzip.compress(compact, mtime=0))
    data = json.loads(gzip.decompress(file.read_bytes()))
    if repository:
        require(original == data, "bundled headers differ from validator vectors")
    bootstrap, updates, block = data['bootstrap'], data['updates'], data['block']
    final = finalize(bootstrap, updates, HISTORICAL, AS_OF_SLOT)
    require(final.slot == 15432576 and final.block_number == int(block['number'], 16) == 26193566
            and final.block_hash == root(block['hash'])
            and final.receipts_root == root(block['receiptsRoot']), "execution header mismatch")
    print(f'Historical light client passed at slot {final.slot}, block {final.block_number}, '
          f'hash 0x{final.block_hash.hex()}, receipts root 0x{final.receipts_root.hex()}')
    part = json.loads(Path(__file__).with_name('receipt-26193566.json').read_bytes())
    proof = dict(part, bootstrap=bootstrap, updates=updates, ancestors=[])
    encoded = json.dumps(proof).encode()
    log = verify(encoded, HISTORICAL, AS_OF_SLOT)
    event_hash = sha256(rlp.encode([log.emitter, list(log.topics), log.data])).hexdigest()
    require(event_hash == 'dd66bd57aaa95cb2da8100f7654a765f5f9589b0e5fff20934a6bbc13702d45f' and
            log.block_number == 26193566 and log.receipt_index == 405 and log.log_index == 5,
            "log digest or location mismatch")
    print(f'Finalized log verified through {len(part["nodes"])} trie nodes in the same block, '
          f'receipt {log.receipt_index}, log {log.log_index}.')
    try:
        verify(encoded, HISTORICAL, DEC_11_SLOT)
    except ValueError as exc:
        require(str(exc) == 'stale or future bootstrap', "expected stale bootstrap rejection")
    else:
        raise ValueError("old trust anchor accepted as current")
    print('Expired anchor rejected against the December 11 clock.')
    for i in [0, 1]:
        try:
            finalize(bootstrap, updates[:i] + updates[i + 1:], HISTORICAL, AS_OF_SLOT)
        except ValueError:
            continue
        raise ValueError("skipped committee accepted")
    print('Both skipped-committee checks passed.')


def parse_logs(receipt):
    return [Log(raw(log['address'], 20), tuple(root(t) for t in log['topics']),
                raw(log['data'], limit=65536)) for log in receipt['logs']]


def historical_receipts(repository):
    from trie import HexaryTrie
    # Independent of the light-client vector. These are different execution blocks.
    seen, total, checked, kinds = 0, 0, 0, set()
    for number in [26165479, 26165480, 26165481, 26165482, 26193563]:
        doc = load(repository, 'ethverify', f'block-{number}')
        trie = HexaryTrie({})
        for i, item in enumerate(doc['receipts']):
            require(int(item['transactionIndex'], 16) == i, "index mismatch")
            kind = int(item['type'], 16)
            kinds.add(kind)
            logs = [[log.emitter, list(log.topics), log.data] for log in parse_logs(item)]
            value = rlp.encode([int(item['status'], 16), int(item['cumulativeGasUsed'], 16),
                                raw(item['logsBloom'], 256), logs])
            trie[rlp.encode(i)] = (bytes([kind]) if kind else b'') + value
            total += 1
        expected = root(doc['header']['receiptsRoot'])
        require(trie.root_hash == expected, "historical receipt root mismatch")
        for i, item in enumerate(doc['receipts']):
            events = parse_logs(item)
            if not events:
                continue
            nodes = ['0x' + rlp.encode(node).hex() for node in trie.get_proof(rlp.encode(i))]
            for j, event in enumerate(events):
                require(receipt_log(expected, i, j, nodes) == event, "historical log mismatch")
                checked += 1
            seen += 1
    print(f'Independent receipt checks passed. Rebuilt five tries with {total} receipts across '
          f'envelopes {sorted(kinds)}, verified {checked} logs in {seen} log-bearing receipts.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('validator_repo', type=Path, nargs='?')
    parser.add_argument('--write', action='store_true', help='refresh the public beacon fixture from git')
    parser.add_argument('--finalized-only', action='store_true', help='skip extra trie vectors')
    args = parser.parse_args()
    if args.write and not args.validator_repo:
        parser.error("need the reference repository to refresh")
    historical_finality(args.validator_repo, args.write)
    if args.validator_repo and not args.finalized_only:
        historical_receipts(args.validator_repo)
