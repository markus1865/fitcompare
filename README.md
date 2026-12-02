# fitcompare

[![CI](https://github.com/markus1865/fitcompare/actions/workflows/ci.yml/badge.svg)](https://github.com/markus1865/fitcompare/actions/workflows/ci.yml)

Compare two or three runs that follow the same course. The product reads FIT
files directly, checks every pair of GPS tracks, and writes a Markdown report or
one standalone HTML page.

## Examples

![Dark comparison page: summary, comparison table, combined chart, and a map with both tracks](docs/example-dark.jpg)

*The page shows the summary, the comparison table, the
combined chart, and the route map.*

![Light comparison page scrolled to the splits table](docs/example-light.jpg)

*The same report in the light theme, scrolled to the kilometre splits. Each row
shows the pace, the heart rate, and the power of both runs.*

The `examples/` directory holds the two real FIT files. Build the example page
and the screenshots again:

```sh
python examples/make_examples.py
```

The report needs no network. The screenshots also need Chromium, ImageMagick,
and the local OSM tile proxy on `http://127.0.0.1:8765`. The script skips a
screenshot when a tool is missing.

## Features

1. Reads two or three FIT files directly, with `fitparse`.
2. Compares every pair of GPS tracks on a common distance axis. The watch
   distance is a footpod value, so the tool uses the GPS line for the charts,
   the cursor, and the map dots.
3. Rejects a pair that does not follow the same course. The check uses the
   median, p90, and p95 offset and the length ratio.
4. Writes one standalone HTML page. The page embeds the CSS and the script, so
   one file is enough.
5. Opens dark and has a Light/Dark switch.
6. Shows one combined chart and one chart for each run. Switch the x axis
   between time and distance, and pick heart rate, pace, power, or elevation.
7. Shows one map with every track, with zoom, close, and reset controls. The
   cursor in a chart moves all position dots. The readout shows the current
   pace, heart rate, power, and elevation of each run.
8. Shows a comparison table. Two runs get a Difference column. Three runs get a
   Spread column.
9. Shows one row for each kilometre split, with pace, heart rate, and power.
10. Writes a Markdown report with the same blocks, and a `dataviewjs` script for
    an Obsidian note.

## Requirements

1. Python 3.11 or later.
2. The Python package `fitparse`, version 1.2.0 or later.
3. The local OSM tile proxy on `http://127.0.0.1:8765` for the map tiles. The
   charts and the tables still work without it.
4. Chromium and ImageMagick, only to build the example screenshots.

## Install

```sh
python3 -m pip install -e .
```

## Use

```sh
fitcompare 2025-02-26_18379943391.fit 2025-03-04_18433601885.fit 2025-03-28_18659179019.fit --html report.html
fitcompare race-2025.fit race-2026.fit --markdown report.md
```

Give a file path or a directory to `--html` and `--markdown`. A directory gets a
file name from the report title. A path without the suffix gets the suffix.

Without `--html` and `--markdown`, the tool prints the Markdown report to the
terminal. The terminal also shows the course offset of the worst pair.

Use the two example files:

```sh
fitcompare examples/2025-09-13_20373014192.fit examples/2026-09-12_24334158539.fit --html example.html
```

## Use as a library

```python
from fitcompare import (
    build_html, build_markdown, course_distance_points, course_matches,
    course_offset, course_summary, load_run,
)

runs = [load_run("one.fit"), load_run("two.fit")]
points = [course_distance_points(run["points"]) for run in runs]
offset = course_offset(points[0], points[1])
if not course_matches(offset):
    raise SystemExit(course_summary([offset]))
page = build_html("Two runs", runs, [offset])
```

A run is a mapping with `activity`, `points`, `label` and `short`. The activity
mapping holds `total_distance_m`, `total_timer_time_s`, `avg_heart_rate`,
`max_heart_rate` and `total_ascent_m`. A point holds `t`, `distance`, `lat`,
`lon`, `hr`, `pace`, `power` and `elevation`.

## Tests

Run the automatic tests:

```sh
python -m unittest discover -s tests -v
```

The workflow `CI` runs the same command on Python 3.11 to 3.14 for every push
and pull request. The required status check is `test`.

The tests cover the FIT loader, the course check, the metrics, the reports, the
chart primitives, and the command line. They need no FIT file and no network.

## Contributing

1. Read [CONTRIBUTING.md](CONTRIBUTING.md).
2. Open a pull request against `main`. The `test` check must pass.
3. The repository owner can push directly to `main`.
4. Report a security problem in private. Read [SECURITY.md](.github/SECURITY.md).

## License

MIT. See [LICENSE](LICENSE).
