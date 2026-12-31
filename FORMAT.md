# Replay file, version 1

`YYYY-MM-DD.bin.gz` is one UTC day, packed with gzip. All numbers are little-endian. Made from [adsb.lol](https://www.adsb.lol) data, Open Database License (ODbL) 1.0. The file has the same license.

1. 4 bytes: `GER1`
2. uint32: the length of the JSON head
3. The JSON head, with spaces at the end up to a multiple of 4 bytes from the file start
4. The block `civil`, then zero bytes up to a multiple of 4 bytes of the block length
5. The block `military`, filled in the same way
6. 16,200 bytes: how many different planes each box of 2 degrees had on this day, 255 at most. Row 0 is 90 to 88 north, column 0 is 180 to 178 west, 180 columns.

A **run** is one plane without a hole in its signals. Its places are `step` seconds apart. The first is at `slot * step` seconds after midnight UTC. A plane with a hole in its signals has more than one run.

| Column | Type | One for each | Meaning |
| --- | --- | --- | --- |
| lat0 | int32 | run | first latitude, times `unit` |
| lon0 | int32 | run | first longitude, times `unit` |
| slot | uint16 | run | first step |
| count | uint16 | run | places in the run, at least 2 |
| plane | uint16 | run | only in `military`: the index in `military.planes` |
| dlat | int16 | place | change of latitude from the place before, times `unit`. 0 at the start of a run |
| dlon | int16 | place | the same for longitude. The sum can go past 180 degrees |
| alt | uint8 | place | height, times `high` feet |

`runs` and `points` in the head say how many runs and places a block has. `military.planes` has `[address, registration, type, callsign]`. Military means the address block of the US military. `civil` has all other planes, so it also has the military planes of other countries, and it has no names or addresses.

A plane is in a run only when its signals are not more than 7 minutes apart. Position errors that need more than 1,400 miles an hour are left out.

# ocean.json, version 1

`made` is the time of the file and all times are Unix seconds. Each row of `planes` is:

`[address, callsign, type, latitude, longitude, height in feet, course, speed in knots, time of the last signal, time to stop showing it]`

Estimated position at time `t`: start at the latitude and longitude, and follow a great circle that starts in the direction `course` for `speed * (t - time of the last signal) / 3600` nautical miles. Do not show the plane when it has a real signal, or after the last time in the row. US military planes and planes marked military are not in the file.

# Flights file, version 1

`YYYY-MM-DD.flights.gz` belongs to `YYYY-MM-DD.bin.gz` of the same day and says which runs are one flight. It starts with `GEF1`, the length of the head (uint32) and a JSON head with spaces at the end, as above. Then come these columns, without gaps between them. `n` is `flights` in the head.

| Column | Type | Length | Meaning |
| --- | --- | --- | --- |
| hex | uint32 | n | address of the plane |
| t0, t1 | int32 | n each | take-off and landing, or the first and last signal: seconds after midnight UTC |
| lat0, lon0, lat1, lon1 (in this order) | int32 | n each | the places of t0 and t1, times 0.0001 degrees |
| civil | uint32 | runs of `civil` | the flight of each run, 4294967295 for none |
| military | uint32 | runs of `military` | the same |
| from, to | uint16 | n each | the index in `airports`, 65535 when it is not known |
| type | uint16 | n | the index in `types` |
| flags | uint8 | n | 1: the take-off was heard. 2: the landing was heard. 4: already in the air when the day started. 8: still in the air when it ended |
| callsign | 8 bytes | n | ASCII with spaces |
| registration | 8 bytes | n | ASCII with spaces |

`airports` has `[lat, lon, code, name, town, country]`. Without flag 1 or 2, an airport is the likely one: the first or last signal was low and near it. The head has the runs and points of the day file. If they are not the same as in the day file, the two files do not belong together.

Between two runs of one flight there was no signal. Such a part of a path is an estimate.

# Night file, version 1

`YYYY-MM-DD.night.gz` is packed JSON for the flights that were in the air at 00:00 UTC on this day. Each row of `flights` is `[a, b, before, path before, after, path after]`:

- `a` is the flight in the file of the day before, and `b` the flight in the file of this day.
- `before` and `after` are `[time, lat, lon, flags, airport]` for the take-off on the day before and for the landing on this day.
- A path is a flat list: time, latitude, longitude, height, time, ... on the other day.

Times are seconds after this midnight, so the day before has negative times. Latitude and longitude are times 0.01 degrees, and heights are in 100 feet.
