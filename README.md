# fitcompare

Compare two or three runs that follow the same course. The product reads FIT
files directly, checks every pair of GPS tracks, and writes a Markdown report or
one standalone HTML page.

## Install

```sh
python3 -m pip install -e .
```

## Use

```sh
fitcompare 2025-02-26_18379943391.fit 2025-03-04_18433601885.fit 2025-03-28_18659179019.fit --html report.html
fitcompare race-2025.fit race-2026.fit --markdown report.md
```

The HTML page opens dark and has a Light/Dark switch. The page carries one
combined chart, one map with every track, one chart per run, the comparison
table and the kilometre splits. It needs the local OSM tile proxy on
`http://127.0.0.1:8765`; the charts and tables still work without it.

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

## Vault adapter

The running coach vault uses this package through `rcv run-compare`. The adapter
adds the vault note, frontmatter, the human log and the `~/aiReports` link; the
comparison engine and the HTML page live here.
