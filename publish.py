"""Keeps the last 7 days of replay files in the release `replay`. Needs the gh program and GH_TOKEN. Run: python publish.py"""
import datetime, json, os, subprocess, sys, tempfile

import replay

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
        for d in days:
            name = f'{d}.bin.gz'
            if name in have:
                continue
            try:
                replay.main(folder, d.strftime('%Y.%m.%d'))
            except Exception as e:      # one bad day does not stop the others
                print(f'{d}: {e!r}'); failed = True
            if os.path.exists(path := os.path.join(folder, name)):
                gh('release', 'upload', TAG, path); have.add(name); os.remove(path)
        # at most 7 files stay, and an old day goes away only when a newer one takes its place
        files = sorted((n for n in have if n.endswith('.bin.gz')), reverse=True)
        with open(path := os.path.join(folder, 'days.json'), 'w') as f:
            json.dump({'version': 1, 'days': [n[:10] for n in files[:KEEP]]}, f)
        gh('release', 'upload', TAG, path, '--clobber')
        for n in files[KEEP:]:
            gh('release', 'delete-asset', TAG, n, '--yes')
        print('days:', ', '.join(n[:10] for n in files[:KEEP]))
    sys.exit(failed)


if __name__ == '__main__':
    main()
