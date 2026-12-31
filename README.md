# GPS trouble map data

Once a day this job makes `v2/overlay.json`: the areas where 10% or more of the planes reported poor GPS on the last complete UTC day. Poor GPS is a sign of jamming, not proof. Not for navigation.

Data: [adsb.lol](https://www.adsb.lol) daily archive, Open Database License (ODbL) 1.0. `overlay.json` is a derived database under the same license. Airport names: OurAirports, public domain.

## Replay

The same daily job keeps the last 7 days of plane movement in the release `replay`: `YYYY-MM-DD.bin.gz` for each day, and `days.json` with the list of days. `replay.py` makes one day, `publish.py` keeps the release up to date, and `FORMAT.md` says how to read a file. These files are derived databases under ODbL 1.0 too.
