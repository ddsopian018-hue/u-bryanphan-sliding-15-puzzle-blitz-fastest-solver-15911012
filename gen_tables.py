#!/usr/bin/env python3
"""Build the additive pattern-database tables shipped in tables.txt.

The 15 tiles are split into three disjoint groups of five:
(1,2,3,4,7), (5,6,9,10,13), (8,11,12,14,15) -- a partition found by
hill-climbing the summed heuristic deficit over practice and random-walk
boards (it beat the natural row/column/block partitions by about 2x in
search nodes).

For one group the abstract state is the cells of its 5 tiles plus the
blank, packed as six nibbles (tile i in bits 4*i, blank in bits 20..23).
Retrograde 0-1 BFS from the goal pattern: sliding a group tile into the
blank costs 1, sliding any other tile (the blank moving through it) costs
0.  The table therefore holds, for every placement, the fewest moves of
group tiles that bring the group home; summed over the three disjoint
groups it is an admissible heuristic, because each real move slides a
tile of exactly one group.

Each table is then written in rank order -- placements sorted
lexicographically by (tile cells in group order, blank cell), which is
the sequential Lehmer-code index main.py computes -- the three tables are
concatenated, LZMA-compressed and base64-encoded into tables.txt.

Run once, offline:  python3 gen_tables.py
"""
import base64
import itertools
import lzma
import os
from collections import deque

GROUPS = [(1, 2, 3, 4, 7), (5, 6, 9, 10, 13), (8, 11, 12, 14, 15)]

NEIGHBORS = []
for cell in range(16):
    r, c = divmod(cell, 4)
    ns = []
    if r > 0:
        ns.append(cell - 4)
    if r < 3:
        ns.append(cell + 4)
    if c > 0:
        ns.append(cell - 1)
    if c < 3:
        ns.append(cell + 1)
    NEIGHBORS.append(tuple(ns))


def build(group):
    """Dense table over packed states (1<<24 bytes, 255 = impossible)."""
    dist = bytearray(b"\xff" * (1 << 24))
    start = 15 << 20
    for i, tile in enumerate(group):
        start |= (tile - 1) << (4 * i)
    dist[start] = 0
    queue = deque([start])
    neigh = NEIGHBORS
    while queue:
        state = queue.popleft()
        d = dist[state]
        blank = state >> 20
        base = state & 0xFFFFF
        for nxt in neigh[blank]:
            hit = -1
            s = base
            for i in range(5):
                if (s & 15) == nxt:
                    hit = i
                    break
                s >>= 4
            if hit >= 0:
                ns = (base & ~(15 << (4 * hit))) | (blank << (4 * hit)) | (nxt << 20)
                if d + 1 < dist[ns]:
                    dist[ns] = d + 1
                    queue.append(ns)
            else:
                ns = base | (nxt << 20)
                if d < dist[ns]:
                    dist[ns] = d
                    queue.appendleft(ns)
    return dist


def rank_order(dense):
    """Valid entries in lexicographic (tile cells, blank) order."""
    out = bytearray()
    append = out.append
    for cells in itertools.permutations(range(16), 6):
        packed = (cells[0] | (cells[1] << 4) | (cells[2] << 8)
                  | (cells[3] << 12) | (cells[4] << 16) | (cells[5] << 20))
        append(dense[packed])
    return bytes(out)


def main():
    tables = []
    for group in GROUPS:
        table = rank_order(build(group))
        assert len(table) == 5765760 and max(table) < 255
        tables.append(table)
        print(group, "states", len(table), "max", max(table))
    # Preset 6 decompresses measurably faster than 9/extreme at run time,
    # and the base64 text still fits the 1 MiB repository cap.
    blob = lzma.compress(b"".join(tables), preset=6)
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "tables.txt"), "wb") as fh:
        fh.write(base64.b64encode(blob))
        fh.write(b"\n")
    print("tables.txt", len(base64.b64encode(blob)) + 1, "bytes")


if __name__ == "__main__":
    main()
