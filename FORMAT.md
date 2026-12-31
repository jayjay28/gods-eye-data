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
