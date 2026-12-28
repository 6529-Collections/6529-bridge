    PairPermit public immutable permit;
    event Reused(uint32 indexed day, bytes32 indexed root, bytes32 indexed pairs, uint32 origin);
    error AlreadyInstalled();
    error NeedNewList();

    /// Read a key from its first validated table. References are always
    /// flattened to an installation. Weights and eligibility are daily.
    function _source(R20Roster.Day storage d) private view returns (R20Roster.Day storage) {
        uint32 origin = d.borrowedDay;
        if (origin == 0) return d;
        return rosters[origin];
    }

    function identities(uint32 day) external view returns (bytes32 rosterRoot,bytes32 identitiesHash,uint32 count) {
        R20Roster.Day storage d = rosters[day];
        if (d.root == 0 || d.root != authorized[day] || d.pairs == 0) revert NeedNewList();
        return (d.root,d.pairs,uint32(d.weights.length));
    }

    function table(uint32 day) external view returns (bytes32,bytes32,uint32,uint64,uint64,uint64) {
        R20Roster.Day storage d = rosters[day];
        return (d.root,d.pairs,d.borrowedDay,d.w,d.x,d.f);
    }

    /// A validated optional shortcut. Neither a submission nor its omission
    /// can change which next root is authorized by the native state.
    function reuse(bytes calldata plan, bytes calldata roster, bytes calldata rows) external {
        PairPermit.Result memory a = permit.verify(plan,roster,rows);
        R20Roster.Day storage d = rosters[a.day];
        if (d.root != 0 || d.ids.length != 0) revert AlreadyInstalled();
        R20Roster.Day storage p = rosters[a.day-1];
        if (p.root == 0 || p.root != authorized[a.day-1] || p.pairs != a.pairs
            || p.weights.length * 9 != rows.length) revert NeedNewList();
        d.root = a.root;
        d.pairs = a.pairs;
        d.borrowedDay = p.borrowedDay == 0 ? a.day-1 : p.borrowedDay;
        d.w = a.w;
        d.x = a.x;
        d.f = a.f;
        d.accountOrder = p.accountOrder;
        for (uint256 off; off < rows.length; off += 9) {
            d.weights.push(uint64(bytes8(rows[off:])));
            d.first.push(uint8(rows[off + 8]) == 1);
            d.active.push(uint8(rows[off + 8]) == 2);
        }
        emit Reused(a.day,a.root,a.pairs,d.borrowedDay);
    }
