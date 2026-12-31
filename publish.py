"""Keeps the last 7 days of replay files in the release `replay`. Needs the gh program and GH_TOKEN. Run: python publish.py"""
import datetime, gzip, json, os, subprocess, sys, tempfile

import flights, replay

TAG, KEEP = 'replay', 7


def gh(*a, **k):
    return subprocess.run(('gh', *a), check=True, text=True, stdout=subprocess.PIPE, **k).stdout


def main():
    if subprocess.run(('gh', 'release', 'view', TAG), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        gh('release', 'create', TAG, '--title', 'Replay files', '--notes', 'The last 7 days of plane movement. Made from adsb.lol data, ODbL 1.0. See FORMAT.md.')
    have = {a['name'] for a in json.loads(gh('release', 'view', TAG, '--json', 'assets'))['assets']}
    today = datetime.datetime.now(datetime.timezone.utc).date()
    days = [today - datetime.timedelta(n) for n in range(1, KEEP + 1)]
    failed = False
    with tempfile.TemporaryDirectory() as folder:
        at = lambda d, kind: os.path.join(folder, f'{d}.{kind}.gz')
        def send(d, kind):
            gh('release', 'upload', TAG, at(d, kind), '--clobber'); have.add(f'{d}.{kind}.gz')
        def load(d, kind):
            if not os.path.exists(at(d, kind)):
                gh('release', 'download', TAG, '-p', f'{d}.{kind}.gz', '-D', folder)
            with gzip.open(at(d, kind)) as f:
                return f.read()
        for d in days:
            if f'{d}.bin.gz' in have and f'{d}.flights.gz' in have:
                continue
            try:
                replay.main(folder, d.strftime('%Y.%m.%d'))
                if os.path.exists(at(d, 'bin')) and os.path.exists(at(d, 'flights')):
                    send(d, 'bin'); send(d, 'flights')
            except Exception as e:      # one bad day does not stop the others
                print(f'{d}: {e!r}'); failed = True
        for d in days:
            p = d - datetime.timedelta(1)
            if f'{d}.night.gz' in have or not all(f'{x}.{k}.gz' in have for x in (d, p) for k in ('bin', 'flights')):
                continue
            try:
                data = flights.night(*(flights.read(load(x, 'flights')) for x in (p, d)), *(flights.places(load(x, 'bin')) for x in (p, d)))
                with open(at(d, 'night'), 'wb') as f:
                    f.write(gzip.compress(data, 9, mtime=0))
                send(d, 'night')
                print(f'{d}: {os.path.getsize(at(d, "night")) / 1e6:.2f} MB for the night')
            except Exception as e:
                print(f'{d} night: {e!r}'); failed = True
        # at most 7 days stay, and an old day goes away only when a newer one takes its place
        full = sorted((n[:10] for n in have if n.endswith('.bin.gz')), reverse=True)
        keep = full[:KEEP]
        info = {'version': 1, 'days': keep, 'flights': [d for d in keep if f'{d}.flights.gz' in have], 'nights': [d for d in keep if f'{d}.night.gz' in have]}
        with open(path := os.path.join(folder, 'days.json'), 'w') as f:
            json.dump(info, f)
        gh('release', 'upload', TAG, path, '--clobber')
        for n in sorted(have):
            if n.endswith('.gz') and n[:10] not in keep:
                gh('release', 'delete-asset', TAG, n, '--yes')
        print(info)
    sys.exit(failed)


if __name__ == '__main__':
    main()
