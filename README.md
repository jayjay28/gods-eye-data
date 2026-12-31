# GPS trouble map data

Once a day this job makes `v2/overlay.json`: the areas where 10% or more of the planes reported poor GPS on the last complete UTC day. Poor GPS is a sign of jamming, not proof. Not for navigation.

Data: [adsb.lol](https://www.adsb.lol) daily archive, Open Database License (ODbL) 1.0. `overlay.json` is a derived database under the same license. Airport names: OurAirports, public domain. Plane registrations and types: [Mictronics aircraft database](https://github.com/Mictronics/aircraft-database), Open Data Commons Attribution License (ODC-By), through [tar1090-db](https://github.com/wiedehopf/tar1090-db).

## Replay

The same daily job keeps the last 7 days of plane movement in the release `replay`: `YYYY-MM-DD.bin.gz` for the places of each day, `.flights.gz` for its flights with their airports, `.night.gz` for the flights that crossed the midnight before it, and `days.json` with the list of days. `replay.py` makes one day, `publish.py` keeps the release up to date, and `FORMAT.md` says how to read a file. These files are derived databases under ODbL 1.0 too.

## Planes over the Atlantic

No receiver hears the planes in the middle of the Atlantic. Every 30 minutes `ocean.py` looks at 8 coast points and writes `ocean.json` in the release `ocean`: the planes that fly out over the sea, with a course and a speed taken from similar crossings of the day before. The app uses them to draw an **estimated** position, not a real one. In a test on 28 and 29 December 2026, 95% of the planes shown were really over the sea, the usual error was about 155 km, 1 in 10 was more than 515 km off, and about half of all crossings were shown. The files are derived databases under ODbL 1.0.
