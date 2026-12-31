"""Finds each flight of a day: which signals belong together, where it took off and where it landed.
It makes YYYY-MM-DD.flights.gz, which belongs to YYYY-MM-DD.bin.gz of the same day. FORMAT.md says how to read it."""
import csv, io, json, math, re, urllib.request

import numpy as np

AIRPORTS = 'https://raw.githubusercontent.com/davidmegginson/ourairports-data/main/airports.csv'
REACH = {'large_airport': 6, 'medium_airport': 4, 'small_airport': 2.5}      # km from the middle of the airport to its runways
HOLE, SHORT, STOP = 120, 600, 120        # seconds: a hole in the signals, a hole that never ends a flight, the shortest stop on the ground
DAY = 86400
NONE = 65535
AIRLINE = re.compile(r'[A-Z]{3}\d')


def edges(x):
    """Of the signals of one half hour (address, time, lat, lon, feet, on the ground), keeps those where something starts or ends."""
    x = x[np.lexsort((x[:, 1], x[:, 0]))]
    new = np.r_[True, (np.diff(x[:, 0]) != 0) | (np.diff(x[:, 5]) != 0) | (np.diff(x[:, 1]) > HOLE)]
    return np.c_[x, ~new][new | np.r_[new[1:], True]]      # the last column: no hole before this signal


def km(a, b):
    p = math.pi / 180
    return 111.2 * math.hypot(a[0] - b[0], ((a[1] - b[1] + 540) % 360 - 180) * math.cos((a[0] + b[0]) / 2 * p))


class Airports:
    def __init__(self, text):
        self.rows = []
        for r in csv.DictReader(io.StringIO(text)):
            if r['type'] in REACH:
                self.rows.append((float(r['latitude_deg']), float(r['longitude_deg']), REACH[r['type']], float(r['elevation_ft'] or 0),
                                  r['iata_code'] or r['icao_code'] or r['gps_code'] or r['local_code'] or r['ident'], r['name'], r['municipality'], r['iso_country'],
                                  r['scheduled_service'] == 'yes'))
        self.box = {}
        for i, r in enumerate(self.rows):
            self.box.setdefault((math.floor(r[0] * 2), math.floor(r[1] * 2)), []).append(i)

    def near(self, la, lo, feet=None, airline=False):
        """The airport of a signal on the ground, or of a low signal in the air near it. Nothing when it is not clear.
        An airline flight uses an airport with airline traffic, where there is one."""
        y, x = math.floor(la * 2), math.floor(lo * 2)
        all = [i for a in (-1, 0, 1) for b in (-1, 0, 1) for i in self.box.get((y + a, (x + b + 360) % 720 - 360), ())]
        for group in ([i for i in all if self.rows[i][8]], all) if airline else (all,):
            best, score = -1, 1 if feet is None else 3.5
            for i in group:
                r = self.rows[i]
                s = km((la, lo), r) / r[2]
                if s < score and (feet is None or feet - r[3] < 3500):
                    best, score = i, s
            if best >= 0:
                break
        return best


def find(rows, names, airports, first=0, end=DAY):
    """All flights as [address, first time, last time, airport of take-off, airport of landing, flags, first place, last place, callsign].
    Flags: 1 took off here for sure, 2 landed here for sure, 4 was in the air before this day, 8 was still in the air after it.
    first and end: the times between which the signals were recorded."""
    rows = rows[np.lexsort((rows[:, 1], rows[:, 0]))]        # names: address -> [first time, last time, callsign]
    cut = np.flatnonzero(np.diff(rows[:, 0])) + 1
    out = []
    for g in np.split(rows, cut):
        h, g = int(g[0, 0]), g[:, 1:].tolist()        # time, lat, lon, feet, ground
        # an address that several planes use at the same time has no clear flights
        if h < 0x4000 or sum(km(p[1:3], q[1:3]) > 50 + .45 * (q[0] - p[0]) for p, q in zip(g, g[1:])) > 1:
            continue
        said = names.get(h, [])
        # the callsign that was heard for the longest time from shortly before the flight to its end
        name = lambda a, b: max(((min(y, b) - max(x, a - SHORT), n) for x, y, n in said if x <= b and y >= a - SHORT), default=(0, ''))[1]
        cur, ground = None, None                      # the flight now: [first, last, take-off or None]. ground: first and last signal of this stop
        done = []
        for p in g:
            if p[4]:
                ground = [ground[0], p] if ground else [p, p]
                continue
            if cur and ground:
                # a short touch of the runway does not end a flight, and one wrong signal does not
                if ground[1][0] - ground[0][0] < STOP and p[0] - cur[1][0] < 2 * STOP:
                    ground = None
                else:
                    done.append((*cur, ground[0])); cur = None
            if cur and p[0] - cur[1][0] > SHORT and not p[5]:
                q = cur[1]; dt = p[0] - q[0]; v = km(q[1:3], p[1:3]) / dt * 3600
                a, b = name(cur[0][0], q[0]), next((n for x, y, n in said if y >= p[0] - 60), '')
                if not (min(q[3], p[3]) > 8000 and 350 < v < 1200 and dt < 12 * 3600 and (a == b or not a or not b)):
                    done.append((*cur, None)); cur = None
            if cur:
                cur[1] = p
            else:
                cur = [p, p, ground[1] if ground and p[0] - ground[1][0] < SHORT else None]
            ground = None
        if cur:
            done.append((*cur, ground[0] if ground and ground[0][0] - cur[1][0] < SHORT else None))
        for a, b, up, down in done:
            flags, sign = 0, name(a[0], b[0])
            line = bool(AIRLINE.match(sign))
            if up:
                i = airports.near(up[1], up[2], None, line); flags |= 1; a = up
            else:
                i = airports.near(a[1], a[2], a[3], line)
            if down and down[0] - b[0] < SHORT:
                j = airports.near(down[1], down[2], None, line); flags |= 2; b = down
            else:
                j = airports.near(b[1], b[2], b[3], line)
            if b[0] - a[0] < 120:
                continue
            if not flags & 1 and a[0] < first + SHORT:
                flags |= 4; i = -1 if a[3] > 3000 else i
            if not flags & 2 and b[0] > end - SHORT:
                flags |= 8; j = -1 if b[3] > 3000 else j
            out.append([h, a[0], b[0], i, j, flags, a[1:3], b[1:3], sign])
    return out


def match(flights, address, start):
    """The flight of each run, from the address of the run and its first time."""
    f = np.array([(x[0], x[1]) for x in flights])
    key = f[:, 0] * 2 ** 20 + f[:, 1] + 1000           # the flights are in this order
    i = np.searchsorted(key, address * 2.0 ** 20 + start + 1000 + 300, 'right') - 1
    i = np.maximum(i, 0)
    last = np.array([x[2] for x in flights])
    ok = (f[i, 0] == address) & (start <= last[i] + 300)
    return np.where(ok, i, 2 ** 32 - 1).astype('<u4')


def types(rows):
    return {int(r[0], 16): (r[1], r[2]) for r in rows if len(r) > 2 and len(r[0]) == 6}


def pack(day, flights, civil, mil, planes, airports, points, license='Made from adsb.lol data, ODbL 1.0'):
    """The file. civil and mil: the flight of each run. points: how many runs and places the other file has."""
    used = sorted({i for f in flights for i in f[3:5] if i >= 0})
    at = {a: n for n, a in enumerate(used)}
    kinds = {}
    col = lambda t, v: np.array(v, t).tobytes()
    text = lambda v, n: b''.join(s.encode('ascii', 'replace')[:n].ljust(n) for s in v)
    n = len(flights)
    parts = [col('<u4', [f[0] for f in flights]), col('<i4', [round(f[1]) for f in flights]), col('<i4', [round(f[2]) for f in flights])]
    parts += [col('<i4', [round(f[k][j] * 1e4) for f in flights]) for k in (6, 7) for j in (0, 1)]
    parts += [civil.tobytes(), mil.tobytes()]
    parts += [col('<u2', [at.get(f[k], NONE) for f in flights]) for k in (3, 4)]
    parts += [col('<u2', [kinds.setdefault(planes.get(f[0], ('', ''))[1], len(kinds)) for f in flights]), col('u1', [f[5] for f in flights])]
    parts += [text([f[8] for f in flights], 8), text([planes.get(f[0], ('', ''))[0] for f in flights], 8)]
    head = {'version': 1, 'day': day.replace('.', '-'), 'license': license + '. Airports: OurAirports, public domain',
            'flights': n, **points, 'types': list(kinds),
            'airports': [[round(r[0], 4), round(r[1], 4), r[4], r[5], r[6], r[7]] for r in (airports.rows[i] for i in used)]}
    j = json.dumps(head, separators=(',', ':'), ensure_ascii=False).encode()
    j += b' ' * (-(len(j) + 8) % 4)
    return b''.join([b'GEF1', len(j).to_bytes(4, 'little'), j, *parts])


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'GodsEye/1.0'}), timeout=60).read()


def table(b, columns):
    """Reads a file of this project: the head, and the columns that `columns(head)` names as (name, type, length)."""
    n = int.from_bytes(b[4:8], 'little')
    head, o, out = json.loads(b[8:8 + n]), 8 + n, {}
    for name, t, m in columns(head):
        out[name] = np.frombuffer(b, t, m, o)
        o += out[name].nbytes
    return head, out


def read(b):
    """A flights file."""
    def columns(h):
        n = h['flights']
        yield from ((k, t, n) for k, t in [('hex', '<u4'), ('t0', '<i4'), ('t1', '<i4'), ('la0', '<i4'), ('lo0', '<i4'), ('la1', '<i4'), ('lo1', '<i4')])
        yield 'civil', '<u4', h['civil']['runs']
        yield 'mil', '<u4', h['military']['runs']
        yield from ((k, t, n) for k, t in [('from', '<u2'), ('to', '<u2'), ('type', '<u2'), ('flags', 'u1'), ('name', 'S8'), ('reg', 'S8')])
    return table(b, columns)


def places(b):
    """The places of a day file as two blocks. Each has run, time, lat, lon and feet for each place."""
    def columns(h):
        for k in ('civil', 'military'):
            r, p = h[k]['runs'], h[k]['points']
            size = 12 * r + 5 * p + (2 * r if k == 'military' else 0)
            yield from ((k + c, t, r) for c, t in [('la', '<i4'), ('lo', '<i4'), ('slot', '<u2'), ('count', '<u2')])
            if k == 'military':
                yield k + 'id', '<u2', r
            yield from ((k + c, t, p) for c, t in [('dla', '<i2'), ('dlo', '<i2'), ('alt', 'u1')])
            yield k + 'fill', 'u1', -size % 4
    head, c = table(b, columns)
    out = []
    for k in ('civil', 'military'):
        n = c[k + 'count'].astype(int); first = np.r_[0, np.cumsum(n)[:-1]]; run = np.repeat(np.arange(len(n)), n)
        add = lambda d, a: (lambda s: (a[run] + s - s[first][run]) * head[k]['unit'])(np.cumsum(d.astype(int)))
        out.append((run, (c[k + 'slot'][run].astype(int) + np.arange(len(run)) - first[run]) * head[k]['step'],
                    add(c[k + 'dla'], c[k + 'la']), add(c[k + 'dlo'], c[k + 'lo']), c[k + 'alt'].astype(int) * head[k]['high']))
    return out


def night(old, new, old_places, new_places):
    """The flights that were in the air at the midnight between two days, with the part of their path on the other day.
    old and new: read() of the two days. Times are seconds from this midnight."""
    (ho, o), (hn, n) = old, new
    late = {int(o['hex'][i]): int(i) for i in np.flatnonzero(o['flags'] & 8)}
    pairs = []
    for i in np.flatnonzero(n['flags'] & 4).tolist():
        j = late.get(int(n['hex'][i]))
        if j is None:
            continue
        a, b = (o['la1'][j] / 1e4, o['lo1'][j] / 1e4), (n['la0'][i] / 1e4, n['lo0'][i] / 1e4)
        if km(a, b) < 5 + .4 * (n['t0'][i] + DAY - o['t1'][j]):
            pairs.append((j, i))

    def paths(p, f, wanted, shift):
        out = {w: [] for w in wanted}
        for block, runs in zip(p, (f['civil'], f['mil'])):
            fl = runs[block[0]]
            m = np.isin(fl, wanted)
            for w, t, la, lo, al in zip(fl[m].tolist(), *(x[m] for x in block[1:])):
                out[w].append((int(t) + shift, round(la * 100), round(((lo + 180) % 360 - 180) * 100), round(al / 100)))
        return out
    before, after = paths(old_places, o, [p[0] for p in pairs], -DAY), paths(new_places, n, [p[1] for p in pairs], 0)

    def end(h, f, i, k, shift):
        a = f['from' if k else 'to'][i]
        k = '0' if k else '1'
        return [int(f['t' + k][i]) + shift, round(f['la' + k][i] / 100), round(f['lo' + k][i] / 100), int(f['flags'][i]), None if a == NONE else h['airports'][a]]
    rows = []
    for j, i in pairs:
        flat = lambda l: [v for q in sorted(l) for v in q]
        rows.append([j, i, end(ho, o, j, 1, -DAY), flat(before[j]), end(hn, n, i, 0, 0), flat(after[i])])
    return json.dumps({'version': 1, 'midnight': hn['day'], 'license': hn['license'], 'flights': rows}, separators=(',', ':'), ensure_ascii=False).encode()
