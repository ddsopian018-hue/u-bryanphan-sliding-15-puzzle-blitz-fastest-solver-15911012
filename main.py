#!/usr/bin/env python3
"""Exact 15-puzzle solver: A* guided by additive pattern databases.

The 15 tiles are split into three disjoint groups of five.  For each group
a precomputed table (tables.txt, base64 of an LZMA stream, built offline by
gen_tables.py) gives, for every placement of the group's tiles plus the
blank, the fewest moves of group tiles that bring the group home, where
sliding a non-group tile costs 0.  Every real move slides a tile of exactly
one group, so the sum of the three table readings never overestimates the
true remaining moves: it is an admissible heuristic, and A* with it returns
the exact minimum.  The partition was chosen by hill-climbing the heuristic
deficit over practice and random-walk boards.

Table index: the rank of the six distinct cells (five group tiles in group
order, then the blank) among all injective assignments, i.e. the sequential
Lehmer code.  During search only the moved tile's group needs a fresh rank;
the other groups keep their tile cells, so their index shifts only by the
blank's Lehmer digit change, computed from the group's occupancy mask.
"""
import base64
import heapq
import lzma
import os

GROUPS = ((1, 2, 3, 4, 7), (5, 6, 9, 10, 13), (8, 11, 12, 14, 15))
TABLE_LEN = 5765760  # 16P6 placements of 5 tiles + blank
GOAL = sum((i + 1) << (4 * i) for i in range(15))

_HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_HERE, "tables.txt"), "rb") as _fh:
    _raw = lzma.decompress(base64.b64decode(_fh.read()))
TABLES = (_raw[:TABLE_LEN], _raw[TABLE_LEN:2 * TABLE_LEN],
          _raw[2 * TABLE_LEN:3 * TABLE_LEN])

POP = [i.bit_count() for i in range(65536)]
LOW = [(1 << i) - 1 for i in range(16)]

# HM[q & 0xFFF]: high part = Lehmer prefix ((c0*15 + c1)*14 + c2) for the
# first three tile cells (nibbles a0, a1, a2 of q), low 16 bits = their
# occupancy mask.
HM = [0] * 4096
for _a0 in range(16):
    for _a1 in range(16):
        if _a1 == _a0:
            continue
        _c1 = _a1 - (_a0 < _a1)
        for _a2 in range(16):
            if _a2 == _a0 or _a2 == _a1:
                continue
            _c2 = _a2 - (_a0 < _a2) - (_a1 < _a2)
            HM[_a0 | (_a1 << 4) | (_a2 << 8)] = (
                (((_a0 * 15 + _c1) * 14 + _c2) << 16)
                | (1 << _a0) | (1 << _a1) | (1 << _a2))

NEIGH = []
for _cell in range(16):
    _r, _c = divmod(_cell, 4)
    _ns = []
    if _r > 0:
        _ns.append(_cell - 4)
    if _r < 3:
        _ns.append(_cell + 4)
    if _c > 0:
        _ns.append(_cell - 1)
    if _c < 3:
        _ns.append(_cell + 1)
    NEIGH.append(tuple((n, 4 * n) for n in _ns))

# tile -> (group index, nibble shift of the tile inside its group packing)
GS = [(0, 0)] * 16
for _gi, _g in enumerate(GROUPS):
    for _si, _t in enumerate(_g):
        GS[_t] = (_gi, 4 * _si)

# PAIR[blank*16 + nxt]: (interval mask, nxt-blank, sign) for the blank's
# Lehmer-digit change in a group whose tiles do not move.
PAIR = [None] * 256
for _a in range(16):
    for _b in range(16):
        if _b > _a:
            PAIR[_a * 16 + _b] = (((1 << _b) - 1) ^ ((1 << _a) - 1), _b - _a, -1)
        elif _b < _a:
            PAIR[_a * 16 + _b] = (((1 << _a) - 1) ^ ((1 << _b) - 1), _b - _a, 1)
        else:
            PAIR[_a * 16 + _b] = (0, 0, 1)


def solve(board):
    """Exact minimum number of single-tile slides to solve one board."""
    pos = [0] * 16
    for cell, t in enumerate(board):
        pos[t] = cell
    blank = pos[0]
    pk = []
    mask = []
    idx = []
    h0 = 0
    for gi, g in enumerate(GROUPS):
        p = blank << 20
        m = 0
        for si, t in enumerate(g):
            p |= pos[t] << (4 * si)
            m |= 1 << pos[t]
        hm = HM[p & 0xFFF]
        mm = hm & 0xFFFF
        a3 = (p >> 12) & 15
        a4 = (p >> 16) & 15
        c3 = a3 - POP[mm & LOW[a3]]
        mm |= 1 << a3
        c4 = a4 - POP[mm & LOW[a4]]
        mm |= 1 << a4
        c5 = blank - POP[mm & LOW[blank]]
        ix = (((hm >> 16) * 13 + c3) * 12 + c4) * 11 + c5
        pk.append(p)
        mask.append(m)
        idx.append(ix)
        h0 += TABLES[gi][ix]
    bint = 0
    for cell, t in enumerate(board):
        bint |= t << (4 * cell)
    # Heap entry: (f, -g, board, blank, packed0..2, mask0..2, index0..2).
    # packed = tile cells in nibbles 0..4, blank cell in nibble 5.
    # Ties on f prefer the deeper node (larger g), which reaches the goal
    # sooner; the heuristic is admissible, so the first time the goal is
    # popped its g is the exact minimum.
    heap = [(h0, 0, bint, blank, pk[0], pk[1], pk[2],
             mask[0], mask[1], mask[2], idx[0], idx[1], idx[2])]
    best = {bint: 0}
    best_get = best.get
    push = heapq.heappush
    pop = heapq.heappop
    r0, r1, r2 = TABLES
    neigh = NEIGH
    gs = GS
    pair = PAIR
    hm_tab = HM
    popc = POP
    low = LOW
    while heap:
        _f, negg, b, blank, p0, p1, p2, m0, m1, m2, i0, i1, i2 = pop(heap)
        g = -negg
        if best_get(b, 999) < g:
            continue
        if b == GOAL:
            return g
        ng = g + 1
        shb = 4 * blank
        for nxt, shn in neigh[blank]:
            t = (b >> shn) & 15
            gi, sh = gs[t]
            nb = b ^ (t << shb) ^ (t << shn)
            if best_get(nb, 999) <= ng:
                continue
            im, dbase, sgn = pair[blank * 16 + nxt]
            if gi == 0:
                q0 = (p0 & ~(15 << sh) & 0xFFFFF) | (blank << sh) | (nxt << 20)
                hm = hm_tab[q0 & 0xFFF]
                mm = hm & 0xFFFF
                a3 = (q0 >> 12) & 15
                a4 = (q0 >> 16) & 15
                c3 = a3 - popc[mm & low[a3]]
                mm |= 1 << a3
                c4 = a4 - popc[mm & low[a4]]
                mm |= 1 << a4
                c5 = nxt - popc[mm & low[nxt]]
                j0 = (((hm >> 16) * 13 + c3) * 12 + c4) * 11 + c5
                q1 = (p1 & 0xFFFFF) | (nxt << 20)
                q2 = (p2 & 0xFFFFF) | (nxt << 20)
                j1 = i1 + dbase + sgn * popc[m1 & im]
                j2 = i2 + dbase + sgn * popc[m2 & im]
                nh = r0[j0] + r1[j1] + r2[j2]
                nm0 = m0 ^ (1 << nxt) ^ (1 << blank)
                nm1 = m1
                nm2 = m2
            elif gi == 1:
                q1 = (p1 & ~(15 << sh) & 0xFFFFF) | (blank << sh) | (nxt << 20)
                hm = hm_tab[q1 & 0xFFF]
                mm = hm & 0xFFFF
                a3 = (q1 >> 12) & 15
                a4 = (q1 >> 16) & 15
                c3 = a3 - popc[mm & low[a3]]
                mm |= 1 << a3
                c4 = a4 - popc[mm & low[a4]]
                mm |= 1 << a4
                c5 = nxt - popc[mm & low[nxt]]
                j1 = (((hm >> 16) * 13 + c3) * 12 + c4) * 11 + c5
                q0 = (p0 & 0xFFFFF) | (nxt << 20)
                q2 = (p2 & 0xFFFFF) | (nxt << 20)
                j0 = i0 + dbase + sgn * popc[m0 & im]
                j2 = i2 + dbase + sgn * popc[m2 & im]
                nh = r0[j0] + r1[j1] + r2[j2]
                nm0 = m0
                nm1 = m1 ^ (1 << nxt) ^ (1 << blank)
                nm2 = m2
            else:
                q2 = (p2 & ~(15 << sh) & 0xFFFFF) | (blank << sh) | (nxt << 20)
                hm = hm_tab[q2 & 0xFFF]
                mm = hm & 0xFFFF
                a3 = (q2 >> 12) & 15
                a4 = (q2 >> 16) & 15
                c3 = a3 - popc[mm & low[a3]]
                mm |= 1 << a3
                c4 = a4 - popc[mm & low[a4]]
                mm |= 1 << a4
                c5 = nxt - popc[mm & low[nxt]]
                j2 = (((hm >> 16) * 13 + c3) * 12 + c4) * 11 + c5
                q0 = (p0 & 0xFFFFF) | (nxt << 20)
                q1 = (p1 & 0xFFFFF) | (nxt << 20)
                j0 = i0 + dbase + sgn * popc[m0 & im]
                j1 = i1 + dbase + sgn * popc[m1 & im]
                nh = r0[j0] + r1[j1] + r2[j2]
                nm0 = m0
                nm1 = m1
                nm2 = m2 ^ (1 << nxt) ^ (1 << blank)
            best[nb] = ng
            push(heap, (ng + nh, -ng, nb, nxt, q0, q1, q2,
                        nm0, nm1, nm2, j0, j1, j2))


def main():
    indir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    name = [n for n in os.listdir(indir) if n.endswith(".in")][0]
    with open(os.path.join(indir, name)) as fh:
        ints = [int(x) for x in fh.read().split()]
    answers = [str(solve(ints[i:i + 16])) for i in range(0, len(ints), 16)]
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, name[:-3] + ".out"), "w") as fh:
        fh.write("\n".join(answers) + "\n")


if __name__ == "__main__":
    main()
