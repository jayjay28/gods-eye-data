"""Remembers planes that fly out over the Atlantic, where no receiver hears them, so that Gods Eye can show an estimated position.

Each run asks adsb.lol for the planes near 8 coast points. A plane that flies like yesterday's crossings goes into ocean.json,
with the course and speed that the 5 most similar crossings had on their way over the sea. FORMAT.md says how to read the file.
Run: python ocean.py FOLDER. The folder can hold the ocean.json and guides.json of the last run. Data: adsb.lol, ODbL 1.0."""
import datetime, io, json, os, re, sys, tarfile, time, urllib.error, urllib.request

import numpy as np

import replay

# The points that caught the most crossings on 28 December 2026. Each request reaches 250 nautical miles.
COAST = [(52, -7), (42, -10), (48, -67), (48, -55), (38, -28), (30, -19), (56, -13), (62, -25)]
API = 'https://api.adsb.lol/v2/point/{}/{}/250'
LIKE, NEAR = 5, 3.5                # similar crossings to ask, and how different they may be (1 is 60 nautical miles or 8 degrees)
HIGH = 25000                       # feet: a crossing plane is above this
R = 3440.065                       # radius of the earth in nautical miles


def dist(a, b, c, d):
    a, b, c, d = map(np.radians, (a, b, c, d))
    return 2 * R * np.arcsin(np.sqrt(np.sin((c - a) / 2) ** 2 + np.cos(a) * np.cos(c) * np.sin((d - b) / 2) ** 2))


def bearing(a, b, c, d):
    a, b, c, d = map(np.radians, (a, b, c, d))
    return np.degrees(np.arctan2(np.sin(d - b) * np.cos(c), np.cos(a) * np.sin(c) - np.sin(a) * np.cos(c) * np.cos(d - b))) % 360


def turn(a):
    return (a + 180) % 360 - 180


def crossings(x):
    """Finds the flights that lost their signal over the Atlantic and came back. One row each: latitude, longitude and course
    at the last signal, then the turn, the speed factor and the distance to the next signal."""
    x = x[np.lexsort((x[:, 1], x[:, 0]))]
    i = np.flatnonzero((x[1:, 0] == x[:-1, 0]) & (np.diff(x[:, 1]) > 2700))
    p, q = x[i], x[i + 1]
    hours = (q[:, 1] - p[:, 1]) / 3600
    far = dist(p[:, 2], p[:, 3], q[:, 2], q[:, 3])
    lat, lon = (p[:, 2] + q[:, 2]) / 2, (p[:, 3] + q[:, 3]) / 2
    ok = (p[:, 4] >= HIGH) & (q[:, 4] >= 10000) & (far > 400) & (far / hours > 250) & (far / hours < 680)
    ok &= (lat > 25) & (lat < 66) & (lon > -60) & (lon < -10)
    # the course comes from the place about 10 minutes before
    j = np.searchsorted(x[:, 0] * 1e6 + (x[:, 1] - x[:, 1].min()), p[:, 0] * 1e6 + (p[:, 1] - x[:, 1].min()) - 600)
    b = x[np.minimum(j, i)]
    dt = (p[:, 1] - b[:, 1]) / 3600
    ok &= (b[:, 0] == p[:, 0]) & (dt > .05)
    p, q, b, dt, far, hours = p[ok], q[ok], b[ok], dt[ok], far[ok], hours[ok]
    course = bearing(b[:, 2], b[:, 3], p[:, 2], p[:, 3])
    speed = np.clip(dist(b[:, 2], b[:, 3], p[:, 2], p[:, 3]) / dt, 250, 650)
    return np.c_[p[:, 2], p[:, 3], course, turn(bearing(p[:, 2], p[:, 3], q[:, 2], q[:, 3]) - course), far / hours / speed, far]


def thin(raw):
    """One half-hour file of the archive, only the Atlantic and one place in 30 seconds for each plane."""
    x = replay.read(raw)[0]
    x = x[(x[:, 2] > 15) & (x[:, 2] < 75) & (x[:, 3] > -100) & (x[:, 3] < 20)]
    return x[np.unique(np.c_[x[:, 0], x[:, 1] // 30], axis=0, return_index=True)[1]]


def learn(day):
    """Reads the archive of a day like 2026.12.29."""
    for kind in ('prod', 'staging'):
        try:
            stream = replay.Joined(replay.ARCHIVE.format(y=day[:4], d=day, kind=kind))
            break
        except urllib.error.HTTPError as e:
            if e.code != 404 or kind == 'staging':
                raise
    out = []
    with tarfile.open(fileobj=io.BufferedReader(stream, 1 << 20), mode='r|') as t:
        for m in t:
            if re.search(r'heatmap/[^/]+\.ttf$', m.name):
                out.append(thin(t.extractfile(m).read()))
                if len(out) == 48:
                    break
    if len(out) < 40:
        raise OSError(f'Only {len(out)} of 48 half hours in the archive.')
    return crossings(np.concatenate(out))


def guess(guides, lat, lon, course, speed):
    """Asks the most similar crossings. Returns course and speed over the sea and the flight time in seconds, or nothing."""
    far = dist(lat, lon, guides[:, 0], guides[:, 1]) / 60 + abs(turn(guides[:, 2] - course)) / 8
    k = np.argpartition(far, LIKE)[:LIKE]
    if np.median(far[k]) > NEAR:
        return None
    turned, factor, way = np.median(guides[k, 3:6], axis=0)
    speed = min(max(speed, 250), 650) * factor
    return round(float((course + turned) % 360), 1), round(float(speed)), int(way * 1.1 / speed * 3600 + 900)


def ask(lat, lon):
    head = {'User-Agent': 'GodsEye/1.0'}
    if os.environ.get('ADSB_LOL_KEY'):
        head['x-api-key'] = os.environ['ADSB_LOL_KEY']
    with urllib.request.urlopen(urllib.request.Request(API.format(lat, lon), headers=head), timeout=30) as r:
        return json.load(r).get('ac') or []


def update(planes, seen, guides, now):
    """planes: {address: row} from the last run. seen: the aircraft of this run."""
    planes = {h: r for h, r in planes.items() if r[9] > now}
    for a in seen:
        h, alt = a.get('hex', '~'), a.get('alt_baro')
        old = a.get('seen_pos', 99)
        if h[0] == '~' or a.get('lat') is None or old > 90:
            continue
        planes.pop(h, None)              # it has a signal again
        military = a.get('dbFlags', 0) & 1 or replay.US[0] <= int(h, 16) <= replay.US[1]
        if military or not isinstance(alt, (int, float)) or alt < HIGH or a.get('track') is None or not a.get('gs'):
            continue
        g = guess(guides, a['lat'], a['lon'], a['track'], a['gs'])
        if g:
            t = int(now - old)
            planes[h] = [h, (a.get('flight') or '').strip(), a.get('t') or '', round(a['lat'], 3), round(a['lon'], 3), int(alt), g[0], g[1], t, t + g[2]]
    return planes


def main(folder):
    def old(name, other):
        try:
            with open(os.path.join(folder, name)) as f:
                return json.load(f)
        except FileNotFoundError:
            return other

    def save(name, d):
        with open(os.path.join(folder, name), 'w') as f:
            json.dump(d, f, separators=(',', ':'))

    now = time.time()
    # the archive of a day comes out at about 03:30 UTC of the next day
    day = (datetime.datetime.fromtimestamp(now - 4.5 * 3600, datetime.timezone.utc) - datetime.timedelta(1)).strftime('%Y.%m.%d')
    guides = old('guides.json', {'day': '', 'rows': []})
    if guides['day'] != day:
        try:
            rows = learn(day)
            if len(rows) < 300:
                raise ValueError(f'only {len(rows)} crossings')
            guides = {'day': day, 'rows': np.round(rows, 3).tolist()}
            save('guides.json', guides)
        except Exception as e:           # the crossings of an older day still help
            print(f'No new crossings from {day}: {e!r}')
    if not guides['rows']:
        sys.exit('No crossings to learn from.')
    seen, failed = [], []
    for n, (lat, lon) in enumerate(COAST):
        time.sleep(2 if n else 0)
        try:
            seen += ask(lat, lon)
        except Exception as e:
            failed.append(f'{lat},{lon}: {e!r}')
    print('planes near the coasts:', len(seen), '| no answer:', failed or 'none')
    if len(failed) == len(COAST):
        sys.exit('adsb.lol did not answer.')
    now = time.time()
    planes = update({r[0]: r for r in old('ocean.json', {'planes': []})['planes']}, seen, np.array(guides['rows']), now)
    save('ocean.json', {'version': 1, 'made': int(now), 'guides': guides['day'], 'source': 'adsb.lol, ODbL 1.0', 'planes': list(planes.values())})
    print('crossings of', guides['day'], len(guides['rows']), '| planes in the file:', len(planes))


if __name__ == '__main__':
    main(sys.argv[1])
