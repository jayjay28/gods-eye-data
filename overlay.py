"""Makes overlay.json for the live map of Gods Eye: where planes had poor GPS on the newest complete UTC day.
Run: python overlay.py OUT.json [YYYY.MM.DD]. Data: adsb.lol daily archive (ODbL 1.0)."""
import collections, gzip, io, json, math, os, sys, tarfile, time, urllib.error, urllib.request

import h3

ARCHIVE = 'https://github.com/adsblol/globe_history_{y}/releases/download/v{d}-planes-readsb-{kind}-0/v{d}-planes-readsb-{kind}-0.tar.'
HERE = os.path.dirname(os.path.abspath(__file__))
# name, and box: south, north, west, east
REGIONS = [('Moscow', 54, 59, 33.9, 42), ('Baltic Sea', 53, 61, 16, 35), ('Black Sea and Turkey', 39.5, 49, 24, 37), ('Caucasus', 39.5, 44, 37, 52),
           ('Myanmar and Thailand', 13, 19, 95, 101), ('Strait of Hormuz', 23, 28, 54, 59), ('Israel and Lebanon', 29, 37, 32, 38),
           ('India and Pakistan border', 29, 36, 71, 77), ('Korea', 36.5, 40, 123, 130)]


class Joined(io.RawIOBase):
    """Reads the two parts of the archive as one stream."""

    def __init__(self, base):
        self.urls = [base + 'aa', base + 'ab']
        self.next_part()

    def next_part(self):
        self.part = urllib.request.urlopen(urllib.request.Request(self.urls.pop(0), headers={'User-Agent': 'GodsEye/1.0'}), timeout=60)

    def readable(self):
        return True

    def readinto(self, b):
        n = self.part.readinto(b)
        if n == 0 and self.part.length:
            raise OSError('The download stopped early.')
        if n == 0 and self.urls:
            self.next_part()
            n = self.part.readinto(b)
        return n


class Day:
    """Takes the aircraft of one day one by one, and keeps only small totals."""

    def __init__(self):
        self.cells, self.n = collections.defaultdict(lambda: [set(), set()]), 0   # cell: aircraft with good GPS, with poor GPS

    def add(self, h, trace):
        self.n += 1
        if h[0] == '~':
            return
        per, good, total = collections.defaultdict(lambda: [0, 0]), 0, 0
        for p in trace:
            x = p[8] if len(p) > 8 else None
            if not x or 'nac_p' not in x or x.get('version', 2) < 1 or p[3] == 'ground' or p[1] is None:
                continue
            poor = x['nac_p'] < 8
            total += 1
            good += not poor
            per[h3.latlng_to_cell(p[1], p[2], 3)][poor] += 1
        if good < .2 * total or good < 5:
            return   # equipment that always reports poor accuracy says nothing about jamming
        for c, (g, b) in per.items():
            self.cells[c][b > g * .5 and b >= 2 or b >= 8].add(self.n)

    def result(self, d, airports):
        """Cells where 10% or more of the aircraft had poor GPS. The formula is the one of GPSJam: (poor - 1) / all."""
        out = []
        for c, (g, b) in self.cells.items():
            p = 100 * (len(b) - 1) / (len(g) + len(b))
            if p < 10 or len(b) < 4:
                continue
            y, x = h3.cell_to_latlng(c)
            out.append({'p': round(p), 'poor': len(b), 'all': len(g) + len(b), 'place': place(y, x, airports), 'at': [round(y, 2), round(x, 2)],
                        'ring': [[round(a, 2), round(o, 2)] for a, o in h3.cell_to_boundary(c)]})
        out.sort(key=lambda j: (-j['p'], j['at']))
        return {'version': 2, 'recorded': d.replace('.', '-'), 'aircraft': self.n, 'jam': out}


def place(y, x, airports):
    for name, s, n, w, e in REGIONS:
        if s <= y <= n and w <= x <= e:
            return name
    return min(airports, key=lambda a: (a[0] - y) ** 2 + (((a[1] - x + 540) % 360 - 180) * math.cos(y * math.pi / 180)) ** 2)[3]


def main(path, d=None):
    d = d or time.strftime('%Y.%m.%d', time.gmtime(time.time() - 86400))
    if os.path.exists(path):
        with open(path) as f:
            if json.load(f)['recorded'] >= d.replace('.', '-'):
                return print(f'{d}: already done')
    with open(os.path.join(HERE, 'airports.json'), encoding='utf-8') as f:
        airports = json.load(f)
    for kind in ('prod', 'staging'):
        try:
            stream = Joined(ARCHIVE.format(y=d[:4], d=d, kind=kind))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue
            raise
        t, day = time.time(), Day()
        with tarfile.open(fileobj=io.BufferedReader(stream, 1 << 20), mode='r|', bufsize=1 << 20) as tar:
            for m in tar:
                if 'trace_full_' in m.name:
                    b = tar.extractfile(m).read()
                    a = json.loads(gzip.decompress(b) if b[:2] == b'\x1f\x8b' else b)
                    day.add(m.name.rsplit('trace_full_', 1)[-1][:-5], a['trace'])
        data = day.result(d, airports)
        print(f'{d} {kind}: {day.n} aircraft, {len(data["jam"])} areas, {time.time() - t:.0f} s')
        if day.n < 20000 or not data['jam']:
            continue
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        with open(path + '.new', 'w') as f:
            json.dump(data, f, separators=(',', ':'), ensure_ascii=False)
        os.replace(path + '.new', path)   # a stopped run never leaves half a file
        return
    print(f'{d}: the archive is not there yet')


if __name__ == '__main__':
    main(*sys.argv[1:])
