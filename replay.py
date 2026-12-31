"""Makes the replay file of Gods Eye for one UTC day: where all planes were, from the adsb.lol daily archive (ODbL 1.0).
Run: python replay.py OUT_DIR [YYYY.MM.DD]. It writes OUT_DIR/YYYY-MM-DD.bin.gz. FORMAT.md says how to read it."""
import csv, gzip, io, json, os, sys, tarfile, time, urllib.error, urllib.request

import numpy as np

import flights

ARCHIVE = 'https://github.com/adsblol/globe_history_{y}/releases/download/v{d}-planes-readsb-{kind}-0/v{d}-planes-readsb-{kind}-0.tar.'
TYPES = 'https://raw.githubusercontent.com/wiedehopf/tar1090-db/csv/aircraft.csv.gz'
MAGIC, INFO = 0xe7f7c9d, 1 << 30
US = (0xadf7c8, 0xafffff)          # the address block of the US military: the same rule as in the app
FAST = 0.62                        # km a second: a faster step is a position error


class Joined(io.RawIOBase):
    """Reads the parts of the archive as one stream."""

    def __init__(self, base):
        self.urls = [base + 'aa', base + 'ab']
        self.open()

    def open(self):
        u = self.urls.pop(0)
        self.part = open(u, 'rb') if u[0] == '/' else urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'GodsEye/1.0'}), timeout=60)

    def readable(self):
        return True

    def readinto(self, b):
        n = self.part.readinto(b)
        if n == 0 and getattr(self.part, 'length', 0):
            raise OSError('The download stopped early.')
        if n == 0 and self.urls:
            self.open()
            n = self.part.readinto(b)
        return n


def signals(raw):
    """One half-hour file as columns: address, time, latitude, longitude, height in feet, 1 on the ground. Also the callsigns [address, time, name]."""
    b = gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw
    a = np.frombuffer(b[:len(b) // 16 * 16], '<i4').reshape(-1, 4)
    head = np.flatnonzero(a[:, 0] == MAGIC)
    u = a.view('<u4')
    t = u[head, 2] / 1000 + u[head, 1] * 4294967.296
    at = np.repeat(t, np.diff(np.r_[head, len(a)]))
    a = a[head[0]:]
    ok = (a[:, 0] != MAGIC) & (a[:, 0] & 0x1000000 == 0)
    info = ok & (a[:, 1] >= INFO)
    names = []
    for h, t, s in zip((a[info, 0] & 0xffffff).tolist(), at[info].tolist(), [x.tobytes() for x in a[info, 2:]]):
        s = s.split(b'\0')[0].decode('ascii', 'replace').strip()
        if s and s.replace('-', '').isalnum():
            names.append((h, t, s))
    ok &= a[:, 1] < INFO
    a, at = a[ok], at[ok]
    alt = a[:, 3].astype('<i4').view('<i2').reshape(-1, 2)[:, 0].astype(np.int32)      # -123 is the ground
    return np.c_[(a[:, 0] & 0xffffff).astype(float), at, a[:, 1] / 1e6, a[:, 2] / 1e6, np.maximum(alt, 0) * 25., alt == -123], names


def read(raw):
    """The signals in the air only, in 5 columns, and the last callsign of each address."""
    x, names = signals(raw)
    return x[x[:, 5] == 0, :5], {h: s for h, t, s in names}


def grid(x, start, step, gap):
    """The place of each plane at each full step, on a straight line between two signals not more than gap seconds apart."""
    x = x[np.lexsort((x[:, 1], x[:, 0]))]
    a, b = x[:-1], x[1:]
    dt = b[:, 1] - a[:, 1]
    dlo = (b[:, 3] - a[:, 3] + 540) % 360 - 180
    km = 111.2 * np.hypot(b[:, 2] - a[:, 2], dlo * np.cos(np.radians(a[:, 2])))
    ok = (a[:, 0] == b[:, 0]) & (dt > 0) & (dt <= gap) & ((km < 3) | (km < FAST * dt))
    a, b, dt, dlo = a[ok], b[ok], dt[ok], dlo[ok]
    k0 = np.ceil((a[:, 1] - start) / step).astype(int)
    out = []
    for n in range(int(gap // step) + 1):
        k = k0 + n
        f = (k * step + start - a[:, 1]) / dt
        m = f <= 1
        f = f[m]
        out.append(np.c_[a[m, 0], k[m], a[m, 2] + (b[m, 2] - a[m, 2]) * f, a[m, 3] + dlo[m] * f, a[m, 4] + (b[m, 4] - a[m, 4]) * f])
    return np.concatenate(out)


def runs(p, slots, step, unit, high):
    """Joins the places of one plane to runs without a hole. Returns the columns for the file, and the address of each run."""
    p = p[(p[:, 1] >= 0) & (p[:, 1] < slots)]
    p = p[np.lexsort((p[:, 1], p[:, 0]))]
    p = p[np.r_[True, (np.diff(p[:, 0]) != 0) | (np.diff(p[:, 1]) != 0)][:len(p)]]
    dlo = (np.diff(p[:, 3]) + 540) % 360 - 180
    km = 111.2 * np.hypot(np.diff(p[:, 2]), dlo * np.cos(np.radians(p[:-1, 2])))
    first = np.r_[True, (np.diff(p[:, 0]) != 0) | (np.diff(p[:, 1]) != 1) | (km > FAST * step)][:len(p)]
    n = np.diff(np.r_[np.flatnonzero(first), len(p)])
    keep = np.repeat(n > 1, n)        # one place alone is no movement
    p, first, n = p[keep], first[keep], n[n > 1]
    la, lo = np.round(p[:, 2] / unit).astype(int), np.round(((p[:, 3] + 180) % 360 - 180) / unit).astype(int)
    turn = round(360 / unit)
    al = np.clip(np.round(p[:, 4] / high), 0, 255).astype(int)
    i = np.flatnonzero(first)
    d = lambda v: np.where(first, 0, np.r_[0, np.diff(v)])
    dl = (d(lo) + turn + turn // 2) % turn - turn // 2
    cols = [p[i, 1].astype('<u2'), n.astype('<u2'), la[i].astype('<i4'), lo[i].astype('<i4'), d(la).astype('<i2'), dl.astype('<i2'), al.astype('u1')]
    return cols, p[i, 0].astype(int), len(p)


def aircraft():
    b = gzip.decompress(flights.get(TYPES)).decode('utf-8', 'replace')
    return flights.types(csv.reader(b.splitlines(), delimiter=';', quoting=csv.QUOTE_NONE))


def make(stream, day, planes, airports):
    """The two files of the day: the places of all planes, and their flights."""
    start = int(np.datetime64(day.replace('.', '-'), 's').astype(int))
    files, civil, mil, names, ends, said = {}, [], [], {}, [], {}
    with tarfile.open(fileobj=io.BufferedReader(stream, 1 << 20), mode='r|', bufsize=1 << 20) as tar:
        for m in tar:
            if '/heatmap/' in m.name and m.isfile():
                files[os.path.basename(m.name)[:2]] = tar.extractfile(m).read()
                if len(files) == 48:
                    break
    if len(files) < 48:
        return print(f'{day}: only {len(files)} of 48 files')
    last = np.empty((0, 5))
    for f in sorted(files):
        x, s = signals(files.pop(f))
        for h, t, n in s:
            if US[0] <= h <= US[1]:
                names[h] = n
            l = said.setdefault(h, [])
            if l and l[-1][2] == n:
                l[-1][1] = t - start
            else:
                l.append([t - start, t - start, n])
        e = flights.edges(x)
        e[:, 1] -= start
        ends.append(e)
        x = x[x[:, 5] == 0, :5]
        both = np.r_[last, x]
        us = (both[:, 0] >= US[0]) & (both[:, 0] <= US[1])
        civil.append(grid(both[~us], start, 300, 420))
        mil.append(grid(both[us], start, 60, 420))
        # the last signal of each plane goes with the next half hour
        e = both[np.lexsort((both[:, 1], both[:, 0]))]
        last = e[np.r_[np.diff(e[:, 0]) != 0, True]]
        last = last[last[:, 1] > x[:, 1].max() - 420]
    trips = flights.find(np.concatenate(ends), said, airports)
    return pack(day, start, np.concatenate(civil), np.concatenate(mil), names, trips, planes, airports)


def pack(day, start, civil, mil, names, trips, planes, airports, license='Made from adsb.lol data, ODbL 1.0'):
    """The two files from the places on the grid and the flights."""
    known = {h: p for h, p in planes.items() if h >> 16 in (0xad, 0xae, 0xaf)}
    c, h, n = runs(civil, 288, 300, .01, 500)
    towers = [k for k, v in known.items() if v[1] == 'TWR']
    m, hm, nm = runs(mil[~np.isin(mil[:, 0], towers)], 1440, 60, .001, 250)
    ids = np.unique(hm)
    # how many different planes each box of 2 degrees had on this day: a box with very few has few receivers, or no traffic
    q = np.r_[civil, mil]
    cell = np.clip((90 - q[:, 2]) // 2, 0, 89).astype(int) * 180 + ((q[:, 3] + 180) % 360 // 2).astype(int) % 180
    k = np.unique(q[:, 0].astype(np.int64) * 16200 + cell) % 16200
    cover = np.minimum(np.bincount(k, minlength=16200), 255).astype('u1')
    head = {'version': 1, 'day': day.replace('.', '-'), 'start': start, 'license': license,
            'civil': {'step': 300, 'unit': .01, 'high': 500, 'runs': len(h), 'points': n, 'planes': len(np.unique(h))},
            'military': {'step': 60, 'unit': .001, 'high': 250, 'runs': len(hm), 'points': nm,
                         'planes': [['%06x' % i, *known.get(i, ('', '')), names.get(i, '')] for i in ids.tolist()]}}
    j = json.dumps(head, separators=(',', ':')).encode()
    j += b' ' * (-(len(j) + 8) % 4)
    # the 4-byte columns come first, so that each column starts at a multiple of its size
    order = [2, 3, 0, 1, 4, 5, 6]
    out = [b'GER1', len(j).to_bytes(4, 'little'), j]
    for cols, extra in ((c, []), (m, [np.searchsorted(ids, hm).astype('<u2')])):
        part = b''.join([cols[i].tobytes() for i in order[:4]] + [e.tobytes() for e in extra] + [cols[i].tobytes() for i in order[4:]])
        out.append(part + b'\0' * (-len(part) % 4))
    out.append(cover.tobytes())
    print(f'{day}: {head["civil"]["planes"]} civil planes, {len(ids)} US military, {n} and {nm} places')
    fc, fm = flights.match(trips, h, c[0] * 300.), flights.match(trips, hm, m[0] * 60.)
    print(f'{day}: {len(trips)} flights, {np.mean([f[3] >= 0 and f[4] >= 0 for f in trips]):.0%} with both airports')
    points = {'civil': {'runs': len(h), 'points': n}, 'military': {'runs': len(hm), 'points': nm}}
    return b''.join(out), flights.pack(day, trips, fc, fm, planes, airports, points, license)


def main(folder, day=None):
    day = day or time.strftime('%Y.%m.%d', time.gmtime(time.time() - 86400))
    path = os.path.join(folder, day.replace('.', '-'))
    paths = [path + '.bin.gz', path + '.flights.gz']
    if all(map(os.path.exists, paths)):
        return print(f'{day}: already done')
    for kind in ('prod', 'staging'):
        base = os.environ.get('LOCAL') or ARCHIVE.format(y=day[:4], d=day, kind=kind)
        try:
            stream = Joined(base)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue
            raise
        data = make(stream, day, aircraft(), flights.Airports(flights.get(flights.AIRPORTS).decode()))
        if data:
            os.makedirs(folder, exist_ok=True)
            for p, d in zip(paths, data):
                with open(p + '.new', 'wb') as f:
                    f.write(gzip.compress(d, 9, mtime=0))
                os.replace(p + '.new', p)
                print(f'{p}: {os.path.getsize(p) / 1e6:.2f} MB')
            return
    print(f'{day}: the archive is not there yet')


if __name__ == '__main__':
    main(*sys.argv[1:])
