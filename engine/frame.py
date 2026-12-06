"""Immutable-input public observation projections; no game code is executed.

The first 16 table directories precede their data. Extension tables have an
inline directory immediately before each table (they are NOT in the prefix).
"""
from __future__ import annotations

import copy
import struct

BASE_WIDTHS = (32, 25, 8, 16, 10, 10, 9, 7, 5, 3, 6, 2, 14, 6, 6, 7)
MAX_BYTES = 4 * 1024 * 1024


def fnv(data: bytes) -> int:
    value = 2166136261
    for byte in data:
        value = ((value ^ byte) * 16777619) & 0xFFFFFFFF
    return value if value < 0x80000000 else value - 0x100000000


def packed(values) -> bytes:
    return struct.pack('<' + 'i' * len(values), *values)


class Frame:
    def __init__(self, raw: bytes):
        if not 640 <= len(raw) <= MAX_BYTES or len(raw) % 4:
            raise ValueError('invalid frame size')
        words = list(struct.unpack('<' + 'i' * (len(raw) // 4), raw))
        self.header = words[:16]
        self.glob = words[16:80]
        if words[0] != 0x424F5053 or words[1] != 1 or words[2] != 1 or words[7] != len(raw) or words[9] != 64:
            raise ValueError('unsupported observation header')
        if not 16 <= words[8] <= 32:
            raise ValueError('unsupported observation extensions')
        if words[10] & 7:
            raise ValueError('terminal, overflow, or elided observation')
        self.tables: dict[int, list[list[int]]] = {}
        self.widths: dict[int, int] = {}
        end = 640
        for i in range(16):
            tid, nr, nc, off, checksum = words[80 + 5*i:85 + 5*i]
            if tid != i or nc != BASE_WIDTHS[i] or nr < 0 or off != end:
                raise ValueError('invalid or elided base table')
            end = self._read(raw, tid, nr, nc, off, checksum)
        for _ in range(words[8] - 16):
            if end + 20 > len(raw):
                raise ValueError('missing extension table')
            tid, nr, nc, off, checksum = struct.unpack_from('<5i', raw, end)
            if tid in self.tables or not 16 <= tid <= 31 or off != end + 20:
                raise ValueError('invalid extension directory')
            end = self._read(raw, tid, nr, nc, off, checksum)
        if end != len(raw) or len(self.tables[15]) != words[12]:
            raise ValueError('frame length or action count mismatch')

    def _read(self, raw, tid, nr, nc, off, checksum):
        if nr < 0 or nc <= 0 or nc > 128 or nr > 100000:
            raise ValueError('invalid table dimensions')
        end = off + nr * nc * 4
        if end > len(raw):
            raise ValueError('table exceeds frame')
        data = raw[off:end]
        if fnv(data) != checksum:
            raise ValueError('table checksum mismatch')
        values = struct.unpack('<' + 'i' * (nr*nc), data)
        self.tables[tid] = [list(values[i*nc:(i+1)*nc]) for i in range(nr)]
        self.widths[tid] = nc
        return end

    def clone(self):
        return copy.deepcopy(self)

    def encode(self):
        head = self.header[:]
        head[12] = len(self.tables[15])
        chunks, directory = [], []
        end = 640
        for tid in range(16):
            data = packed([v for row in self.tables[tid] for v in row])
            directory.extend((tid, len(self.tables[tid]), self.widths[tid], end, fnv(data)))
            chunks.append(data)
            end += len(data)
        for tid in sorted(t for t in self.tables if t >= 16):
            data = packed([v for row in self.tables[tid] for v in row])
            chunks.append(packed([tid, len(self.tables[tid]), self.widths[tid], end+20, fnv(data)]))
            chunks.append(data)
            end += 20 + len(data)
        head[7], head[8] = end, len(self.tables)
        result = packed(head + self.glob + directory) + b''.join(chunks)
        if len(result) > MAX_BYTES:
            raise ValueError('projected frame too large')
        return result

    @property
    def seat(self):
        seat = self.glob[5]
        if seat < 0 or seat >= len(self.tables[0]):
            raise ValueError('no acting player')
        return seat

    def variables(self, table, row):
        return [v for v in self.tables[2] if v[0] == table and v[1] == row]

    def import_item(self, other, table, row):
        """Copy a public offer into an independent projection, fixing owners."""
        new=len(self.tables[table])
        item=other.tables[table][row][:]
        if table==1: item[0]=8
        else: item[1]=2
        self.tables[table].append(item)
        for v in other.variables(table,row):
            v=v[:];v[1]=new;self.tables[2].append(v)
        for tid in (20,24):
            if tid not in self.tables: continue
            for r in other.tables.get(tid,[]):
                owner=(r[0],r[1]) if tid==20 else (1,r[0])
                if owner==(table,row):
                    r=r[:];r[1 if tid==20 else 0]=new;self.tables[tid].append(r)
        return new

    def card_key(self, row):
        c = self.tables[1][row]
        # No UI state, position, count, or reference offsets in a card identity.
        identity = c[4:18]
        identity[3] &= ~10  # transient energy/star upgrade highlighting
        values = []
        for v in self.variables(1, row):
            value = v[2:]
            value[-1] &= ~1  # transient JustUpgraded highlighting
            values.append(tuple(value))
        # Row-bound public properties are part of card identity too. Otherwise
        # two cards with different metadata/Mad Science variants can merge
        # before an exact encoded-state inference cache ever sees them.
        extra=(tuple(tuple(r[2:]) for r in self.tables.get(20,[]) if r[:2]==[1,row]),
               tuple(tuple(r[1:]) for r in self.tables.get(24,[]) if r[0]==row))
        return (tuple(identity), tuple(values), extra)


class Projection:
    """Keep a list of source entities, then rebuild ALL row references/slices.

    Baseline and alternatives use the same post-room MAP context. This compares
    inventory effects, not the value of closing a menu or changing screen kind.
    """
    def __init__(self, source: Frame):
        self.source = source
        if source.glob[19]:
            raise ValueError('combat is outside this version')
        self.cards = [(i, c[3]) for i, c in enumerate(source.tables[1]) if c[0] == 6]
        self.relics = [i for i, r in enumerate(source.tables[6]) if r[1] == 1]
        self.relic_counters = {}
        self.relic_states = {}
        self.relic_vars = {}
        self.potions = [i for i, r in enumerate(source.tables[7]) if r[1] == 1]
        self.hp = source.tables[0][source.seat][5]
        self.gold = source.tables[0][source.seat][8]
        self.max_hp = source.tables[0][source.seat][6]
        self.potion_slots = source.tables[0][source.seat][9]
        self.route = None

    def add_card(self, index):
        c = self.source.tables[1][index]
        if c[4] <= 1 or c[1] != self.source.seat:
            raise ValueError('未知或非本座位的卡牌')
        self.cards.append((index, 1))

    def remove_card(self, index):
        key = self.source.card_key(index)
        link = self.source.tables[1][index][22]
        linked = 0 <= link < len(self.source.tables[1]) and self.source.tables[1][link][0] == 6
        for n, (old, count) in enumerate(self.cards):
            if self.source.tables[1][old][1] == self.source.seat and (old == link if linked else self.source.card_key(old) == key):
                if count == 1:
                    self.cards.pop(n)
                else:
                    self.cards[n] = (old, count-1)
                return
        raise ValueError('不能唯一匹配牌组中的目标牌')

    def build(self):
        src = self.source
        out = src.clone()
        # Menus have to disappear in BOTH baseline and alternatives.
        out.glob[0], out.glob[1] = 1, 0
        out.header[10] &= ~(64 | 128)
        out.glob[24:43] = [0] * 19
        out.glob[52:60] = [0] * 8
        out.glob[60:62] = [0, 0]
        maps: dict[int, list[int]] = {t: list(range(len(src.tables[t]))) for t in src.tables}
        # Mad Science records are per-instance aggregates. Keeping different
        # extension properties separate does not make mixed aggregate counts
        # reconstructible; retain the original fail-closed boundary.
        if src.tables.get(24):
            base_groups={}
            for old,count in self.cards:
                base_groups.setdefault((src.tables[1][old][1],src.card_key(old)[:2]),[]).append((old,count))
            for contributors in base_groups.values():
                owners={i for i,_ in contributors}
                if any(r[0] in owners and any(r[1:]) for r in src.tables[24]) and (
                    len(contributors)>1 or any(count!=src.tables[1][old][3] for old,count in contributors)):
                    raise ValueError('特殊卡牌的实例数量变化尚不能可靠重建')
        grouped = {}
        for old, count in self.cards:
            key = (src.tables[1][old][1], src.card_key(old))
            if key in grouped:
                grouped[key][1] += count
            else:
                grouped[key] = [old, count]
        cards = sorted(grouped.values(), key=lambda x: (src.tables[1][x[0]][1], src.card_key(x[0])))
        for old, count in cards:
            # A multiset may hide different Mad Science instance variants. Do
            # not reuse an old per-variant count after merging/removing copies.
            contributors = [i for i, _ in self.cards if
                src.tables[1][i][1] == src.tables[1][old][1] and src.card_key(i) == src.card_key(old)]
            if (count != src.tables[1][old][3] or len(contributors) > 1) and any(
                r[0] in contributors and any(r[1:]) for r in src.tables.get(24, [])
            ):
                raise ValueError('特殊卡牌的实例数量变化尚不能可靠重建')
        maps[1] = [i for i, _ in cards]
        out.tables[1] = []
        for old, count in cards:
            c = src.tables[1][old][:]
            c[0], c[2], c[3] = 6, -1, count
            c[7] &= ~10
            c[18], c[19], c[22], c[23], c[24] = 0, 0, -1, -1, 0
            out.tables[1].append(c)
        for tid, indices in ((6, self.relics), (7, self.potions)):
            maps[tid] = indices[:]
            out.tables[tid] = [src.tables[tid][i][:] for i in indices]
            occupied = {}
            for row, old in zip(out.tables[tid], indices):
                if tid==6 and old in self.relic_counters: row[4]=self.relic_counters[old]
                if tid==6 and old in self.relic_states: row[5:7]=self.relic_states[old]
                seat = row[0]
                used = occupied.setdefault(seat, set())
                if src.tables[tid][old][1] != 1:
                    row[2] = next(i for i in range(100) if i not in used)
                used.add(row[2])
                row[1] = 1
        for tid in (12, 13, 14):
            maps[tid], out.tables[tid] = [], []
        reverse = {}
        for tid, indices in maps.items():
            for new, old in enumerate(indices):
                reverse.setdefault((tid, old), []).append(new)
        variables = []
        for v in src.tables[2]:
            for new in reverse.get((v[0], v[1]), []):
                row = v[:]
                row[1] = new
                if v[0] == 1:
                    row[7] &= ~1
                if v[0]==6 and (v[1],v[3]) in self.relic_vars:
                    row[4:7]=[self.relic_vars[(v[1],v[3])]]*3
                variables.append(row)
        variables.sort(key=lambda v: (v[0], v[1], v[2], v[3]))
        out.tables[2] = variables
        for tid, offcol in ((1,20), (4,7), (6,7), (7,5)):
            for i, row in enumerate(out.tables[tid]):
                inds = [n for n, v in enumerate(variables) if v[0] == tid and v[1] == i]
                row[offcol], row[offcol+1] = (inds[0], len(inds)) if inds else (-1, 0)
        # Static row-bound metadata follows the copied entity, including previews.
        for tid in (20, 24):
            if tid not in out.tables:
                continue
            rows = []
            for r in src.tables[tid]:
                owner = (r[0], r[1]) if tid == 20 else (1, r[0])
                for new in reverse.get(owner, []):
                    c = r[:]
                    c[1 if tid == 20 else 0] = new
                    rows.append(c)
            out.tables[tid] = rows
        if 26 in out.tables:
            out.tables[26] = []  # no stale parent reward/shop menu
        for tid in (16, 17, 18, 27, 28, 29, 30, 31):
            if tid in out.tables:
                out.tables[tid] = []  # combat-only derived data
        seat = src.seat
        for i, row in enumerate(out.tables[0]):
            row[18] = sum(c[3] for c in out.tables[1] if c[1] == i)
        player = out.tables[0][seat]
        if self.gold < 0 or self.hp <= 0 or self.max_hp <= 0:
            raise ValueError('不可负担或致死的选择')
        player[5], player[6], player[8] = min(self.hp, self.max_hp), self.max_hp, self.gold
        player[9] = self.potion_slots
        creature = player[2]
        if 0 <= creature < len(out.tables[3]):
            out.tables[3][creature][4:6] = player[5:7]
        reachable = [i for i, n in enumerate(out.tables[10]) if n[3] == 1]
        # Before the map is populated / at an act boundary there may be no
        # travelable node yet. A matched PROCEED context still lets us compare
        # the known deck/inventory effects without inventing a destination.
        if self.route is not None:
            if self.route not in reachable:
                raise ValueError('路线已不可达')
            # Commit to a route without pretending its unrevealed room was won.
            current = {i for i, n in enumerate(out.tables[10]) if n[3] == 3}
            out.tables[11] = [e for e in out.tables[11] if e[0] not in current or e[1] == self.route]
            for i in reachable:
                out.tables[10][i][3] = 1 if i == self.route else 0
            reachable = [self.route]
        if 19 in out.tables:
            # Route summaries are per reachable node and describe its descendants;
            # pruning the incoming edge leaves the selected node's summary exact.
            out.tables[19] = [r for r in out.tables[19] if r[0] in reachable]
        out.tables[15] = [[6, seat, 10, i, -1, 0, 0] for i in reachable] or [[13,seat,-1,-1,-1,0,0]]
        return out
