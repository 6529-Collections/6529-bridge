"""Derive ordinary roster cache from the pinned in-memory WindowLink input."""
from research.window.derive import change


def derive(files):
    def read(name):
        return files["test/r19/compact/" + name + ".sol"].decode()

    result = {}

    def emit(name, text):
        result["test/r19/compact/" + name + ".sol"] = text.encode()

    r = files["test/r19/native/NativeRoster.sol"].decode()
    r = r[:r.index('    // Participation follows')] + r[r.index('    function pick('):r.index('    /// Native draw and backup.')] + '}\n'
    r = r.replace('library NativeRoster', 'library CacheRoster')
    r = change(r, '        uint64 f;', '        uint64 f;\n        uint32 day;')
    r = change(r, '        bytes32 announcedBy;\n','')
    r = change(r, '        mapping(bytes32 => bytes) keys;', '        bytes32[4][MAX_KEYS] keys;')
    r = change(r, '    /// Open the supplied root once,', '''    error BadRoster();

    /// A prior day's slot is valid only for that exact authenticated day.
    function get(
        Day[2] storage rosters,
        mapping(uint32 => bytes32) storage authorized,
        uint32 day
    ) internal view returns (Day storage d) {
        d = rosters[day % 2];
        if (d.day != day || d.root == 0 || d.root != authorized[day]) revert BadRoster();
    }

    /// CheckpointBls.key returns exactly four ABI words. Keep those
    /// validated bytes unchanged. No per-key length slot is necessary.
    function pointAt(Day storage d, uint256 i) internal view returns (bytes memory) {
        if (i >= d.ids.length) revert WrongRoster();
        return abi.encode(d.keys[i]);
    }

    /// The live ID array is strictly sorted and the key array has the
    /// same indices. There is no ID mapping to retain retired keys.
    function key(Day storage d, bytes32 id) internal view returns (bytes memory) {
        for (uint256 i; i < d.ids.length; ++i) if (d.ids[i] == id) return pointAt(d, i);
        revert WrongProposer();
    }

    /// Open the supplied root once,''')
    r = change(r, 'd.ids.length != 0 || (d.root != 0 && d.root != trustedRoot)', 'd.day >= day')
    r = change(r, '        bytes32[] memory hashes', '''        uint64 x;
        uint64 f;
        bytes32[] memory hashes''')
    r = change(r, 'if (e.active) d.x += e.weight;', 'if (e.active) x += e.weight;')
    r = change(r, 'if (e.first) d.f += e.weight;', 'if (e.first) f += e.weight;')
    r = r[:r.index('            d.weights.push')] + '''            bytes memory point = CheckpointBls.key(e.pubkey, e.uncompressed);
            d.keys[i] = abi.decode(point, (bytes32[4]));
            if (i < d.ids.length) {
                d.weights[i] = e.weight;
                d.accounts[i] = e.account;
                d.active[i] = e.active;
                d.first[i] = e.first;
                d.ids[i] = e.keyId;
            } else {
                d.weights.push(e.weight);
                d.accounts.push(e.account);
                d.active.push(e.active);
                d.first.push(e.first);
                d.ids.push(e.keyId);
            }
        }
        while (d.ids.length > n) {
            d.weights.pop();
            d.accounts.pop();
            d.active.pop();
            d.first.pop();
            d.ids.pop();
            delete d.keys[d.ids.length];
        }
        d.x = x;
        d.f = f;

''' + r[r.index('        // LT-sum'):]
    r = change(r, '        d.root = trustedRoot;', '        d.day = day;\n        d.root = trustedRoot;')
    emit('CacheRoster', r)

    s = read('WindowState').replace('WindowState','CacheState').replace('NativeRoster as R','CacheRoster as R').replace('../native/NativeRoster.sol','./CacheRoster.sol')
    s = s.replace('mapping(uint32 => R.Day) storage rosters,','R.Day[2] storage rosters,\n        mapping(uint32 => bytes32) storage authorized,')
    s = change(s, 'rosters[uint32(20746 + (t - 7 + i) / epochsPerDay)]', 'R.get(rosters, authorized, uint32(20746 + (t - 7 + i) / epochsPerDay))')
    s = change(s, 'rosters[uint32(20746 + (epoch - 7) / epochsPerDay)]', 'R.get(rosters, authorized, uint32(20746 + (epoch - 7) / epochsPerDay))')
    emit('CacheState', s)

    l = read('WindowLink').replace('Window','Cache').replace('NativeRoster','CacheRoster').replace('../native/CacheRoster.sol','./CacheRoster.sol')
    l = change(l, 'mapping(uint32 => CacheRoster.Day) internal rosters;', 'CacheRoster.Day[2] internal rosters;')
    l = change(l, '        d = rosters[day];', '        d = rosters[day % 2];')
    l = change(l, '        if (d.root == 0) d.install(day, trusted, supplied);', '''        if (d.day != day) {
            if (d.day > day) revert BadRoster();
            d.install(day, trusted, supplied);
        }''')
    l = change(l, 'CacheState.update(rosters, _epochsPerDay()', 'CacheState.update(rosters, authorized, _epochsPerDay()')
    l = change(l, 'd.keys[d.ids[indices[j]]]', 'd.pointAt(indices[j])')
    l = change(l, 'actors.keys[id]', 'actors.key(id)')
    l = change(l, 'actors = rosters[_day(next)];', 'actors = CacheRoster.get(rosters, authorized, _day(next));')
    l = change(l, '            rosters,\n            _epochsPerDay(),', '            rosters,\n            authorized,\n            _epochsPerDay(),')
    l = change(l, 'mapping(uint32 => CacheRoster.Day) storage rosters,', 'CacheRoster.Day[2] storage rosters,\n        mapping(uint32 => bytes32) storage authorized,')
    l = change(l, 'CacheState.window(d, epoch, rosters, epochsPerDay, packed)', 'CacheState.window(d, epoch, rosters, authorized, epochsPerDay, packed)')
    emit('CacheLink', l)
    emit('CacheClock', read('WindowClock').replace('Window','Cache'))

    return result
