"""Course matching, metrics, charts, map and report parts for fitcompare."""
from __future__ import annotations

import bisect
import datetime
import math
import re
import statistics
import unicodedata
from importlib.resources import files
from xml.sax.saxutils import escape

from . import chartkit

TILE_SERVER = "http://127.0.0.1:8765/{z}/{x}/{y}.png"

GENERATOR_VERSION = 2

COURSE_SAMPLES = 300

COURSE_START_FRACTION = 0.03

COURSE_END_FRACTION = 0.97

COURSE_MEDIAN_LIMIT_M = 40.0

COURSE_P90_LIMIT_M = 100.0

COURSE_P95_LIMIT_M = 150.0

COURSE_END_LIMIT_M = 150.0

COURSE_DISTANCE_RATIO = 0.10

RUN_KEYS = ("a", "b", "c")

RUN_COLOURS = {"a": "#d95f02", "b": "#1f6fb2", "c": "#2f8f4e"}

RUN_WIDTHS = {"a": 8.0, "b": 3.2, "c": 5.2}

RUN_OPACITY = {"a": 0.45, "b": 1.0, "c": 0.9}

RUN_MAP_DASH = {"a": "", "b": "", "c": ' stroke-dasharray="7 5"'}

RUN_STYLES = {
    "a": {
        "chart_dash": "",
        "chart_name": "solid",
        "map_line": "wide orange",
        "map_dot": "orange ring",
    },
    "b": {
        "chart_dash": ' stroke-dasharray="6 4"',
        "chart_name": "dashed",
        "map_line": "narrow blue",
        "map_dot": "blue dot",
    },
    "c": {
        "chart_dash": ' stroke-dasharray="2 3"',
        "chart_name": "dotted",
        "map_line": "dashed green",
        "map_dot": "green diamond",
    },
}

COURSE_AXIS = {
    **chartkit.X_AXES[1],
    "axis_label": "Course distance (km)",
}

def _haversine(first: tuple[float, float], second: tuple[float, float]) -> float:
    """Distance in metres between two latitude/longitude pairs."""
    radius = 6_371_000.0
    lat1, lon1 = math.radians(first[0]), math.radians(first[1])
    lat2, lon2 = math.radians(second[0]), math.radians(second[1])
    delta_lat = lat2 - lat1
    delta_lon = lon2 - lon1
    value = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(min(1.0, value)))

def _track(points: list[dict]) -> dict:
    """Located points with a strictly increasing distance."""
    located: list[dict] = []
    for point in points:
        if point.get("lat") is None or point.get("lon") is None:
            continue
        if point.get("distance") is None:
            continue
        distance = float(point["distance"])
        if located and distance <= located[-1]["distance"]:
            continue
        located.append({**point, "distance": distance})
    return {
        "points": located,
        "distances": [point["distance"] for point in located],
    }

def course_distance_points(points: list[dict]) -> list[dict]:
    """Copy the stream with ``distance`` set to cumulative GPS distance.

    The watch's recorded distance is a footpod distance. Two runs on the same
    course can differ by half a percent between years, which is dozens of metres
    at 5 km. The GPS line does not drift with that calibration, so it is the
    common axis for the charts, the cursor and the map dots. The recorded
    distance stays on the raw stream for the kilometre splits and the summary.
    """
    out: list[dict] = []
    total = 0.0
    previous: dict | None = None
    for point in points:
        current = dict(point)
        if current.get("lat") is None or current.get("lon") is None:
            current["distance"] = total
            out.append(current)
            continue
        if previous is not None:
            total += _haversine(
                (previous["lat"], previous["lon"]),
                (current["lat"], current["lon"]),
            )
        current["distance"] = total
        previous = current
        out.append(current)
    return out

def _interpolate(track: dict, distance: float, key: str) -> float | None:
    """Value of ``key`` at ``distance``, read between the two nearest records."""
    points = track["points"]
    distances = track["distances"]
    if not points:
        return None
    if distance <= distances[0]:
        return points[0].get(key)
    if distance >= distances[-1]:
        return points[-1].get(key)
    index = bisect.bisect_left(distances, distance)
    left = points[index - 1]
    right = points[index]
    span = right["distance"] - left["distance"]
    if span <= 0:
        return right.get(key)
    fraction = (distance - left["distance"]) / span
    start = left.get(key)
    end = right.get(key)
    if start is None or end is None:
        return start if start is not None else end
    return start + (end - start) * fraction

def _latlon(track: dict, distance: float) -> tuple[float, float]:
    return (
        _interpolate(track, distance, "lat"),
        _interpolate(track, distance, "lon"),
    )

def _mean_between(track: dict, start_m: float, end_m: float, key: str) -> float | None:
    values = [
        point[key]
        for point in track["points"]
        if start_m <= point["distance"] <= end_m and point.get(key) is not None
    ]
    return statistics.fmean(values) if values else None

def course_offset(first_points: list[dict], second_points: list[dict]) -> dict:
    """How far apart the two tracks run at the same distance from their starts.

    Both tracks are sampled over the ground they share. A comparison on the same
    course keeps every offset at the width of the road; a different course, or
    the same course run in the other direction, moves the offsets by hundreds of
    metres.
    """
    first = _track(first_points)
    second = _track(second_points)
    if len(first["points"]) < 2 or len(second["points"]) < 2:
        raise ValueError("both runs need at least two located records")
    common = min(first["distances"][-1], second["distances"][-1])
    if common <= 0:
        raise ValueError("both runs need recorded distance")
    span = max(first["distances"][-1], second["distances"][-1])
    offsets = []
    for index in range(COURSE_SAMPLES):
        fraction = COURSE_START_FRACTION + (
            COURSE_END_FRACTION - COURSE_START_FRACTION
        ) * index / (COURSE_SAMPLES - 1)
        distance = common * fraction
        offsets.append(_haversine(_latlon(first, distance), _latlon(second, distance)))
    ordered = sorted(offsets)
    return {
        "common_m": common,
        "median_m": statistics.median(offsets),
        "p90_m": ordered[int((len(ordered) - 1) * 0.9)],
        "p95_m": ordered[int((len(ordered) - 1) * 0.95)],
        "max_m": max(offsets),
        "end_m": _haversine(_latlon(first, common), _latlon(second, common)),
        "distance_ratio": abs(first["distances"][-1] - second["distances"][-1])
        / span,
    }

def course_matches(offset: dict) -> bool:
    """True when the measured offsets are close enough for one course."""
    return (
        offset["distance_ratio"] <= COURSE_DISTANCE_RATIO
        and offset["median_m"] <= COURSE_MEDIAN_LIMIT_M
        and offset["p90_m"] <= COURSE_P90_LIMIT_M
        and offset["p95_m"] <= COURSE_P95_LIMIT_M
        and offset["end_m"] <= COURSE_END_LIMIT_M
    )

def worst_offset(offsets: list[dict]) -> dict:
    """The pair with the largest p90 offset: the number the report leads with."""
    return max(offsets, key=lambda offset: offset["p90_m"])

def course_summary(offsets: list[dict]) -> str:
    worst = worst_offset(offsets)
    text = (
        f"median {worst['median_m']:.1f} m, p90 {worst['p90_m']:.1f} m "
        f"offset over {worst['common_m'] / 1000.0:.2f} km"
    )
    return f"worst pair {text}" if len(offsets) > 1 else text

def activity_metrics(activity: dict, points: list[dict]) -> dict:
    """The headline numbers of one run, from the FIT summary and its stream."""
    distance = float(activity.get("total_distance_m") or 0.0)
    duration = float(activity.get("total_timer_time_s") or 0.0)
    if not duration and points:
        duration = float(points[-1]["t"])
    powers = [
        float(point["power"]) for point in points if point.get("power") is not None
    ]
    return {
        "distance_m": distance,
        "duration_s": duration,
        "pace_s_km": duration / distance * 1000.0 if distance else 0.0,
        "avg_hr": activity.get("avg_heart_rate"),
        "max_hr": activity.get("max_heart_rate"),
        "avg_power_w": statistics.fmean(powers) if powers else None,
        "ascent_m": activity.get("total_ascent_m"),
    }

def _clock(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    total = int(round(seconds))
    minutes, remainder = divmod(total, 60)
    if minutes >= 60:
        hours, minutes = divmod(minutes, 60)
        return f"{hours}:{minutes:02d}:{remainder:02d}"
    return f"{minutes}:{remainder:02d}"

def _signed_clock(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    sign = "+" if seconds >= 0 else "−"
    total = abs(int(round(seconds)))
    minutes, remainder = divmod(total, 60)
    if minutes >= 60:
        hours, minutes = divmod(minutes, 60)
        return f"{sign}{hours}:{minutes:02d}:{remainder:02d}"
    return f"{sign}{minutes}:{remainder:02d}"

def _signed_number(value: float | None, digits: int, unit: str) -> str:
    if value is None:
        return "—"
    sign = "+" if value >= 0 else "−"
    return f"{sign}{abs(value):.{digits}f} {unit}"

def _value(value, unit: str, digits: int = 0) -> str:
    if value is None:
        return "—"
    return f"{value:.{digits}f} {unit}"

def _spread_number(values: list, unit: str, digits: int = 0) -> str:
    known = [round(value, digits) for value in values if value is not None]
    if len(known) < 2:
        return "—"
    return _value(max(known) - min(known), unit, digits)

def _spread_clock(values: list) -> str:
    known = [round(value) for value in values if value is not None]
    if len(known) < 2:
        return "—"
    return _clock(max(known) - min(known))

def table(headers: list[str], rows: list[list[str]]) -> str:
    """A simple pipe table."""
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(out)


def _comparison_table(runs: list[dict]) -> str:
    metrics = [run["metrics"] for run in runs]
    shorts = [run["short"] for run in runs]
    rows = []

    def add(label, values, render, difference, spread):
        cells = [render(value) for value in values]
        if len(runs) == 2:
            rows.append([label, *cells, difference(values[0], values[1])])
        else:
            rows.append([label, *cells, spread(values)])

    add(
        "Distance",
        [metric["distance_m"] / 1000.0 for metric in metrics],
        lambda value: _value(value, "km", 2),
        lambda first, second: _signed_number(second - first, 2, "km"),
        lambda values: _spread_number(values, "km", 2),
    )
    add(
        "Time",
        [metric["duration_s"] for metric in metrics],
        _clock,
        lambda first, second: _signed_clock(round(second) - round(first)),
        lambda values: _spread_clock(values),
    )
    add(
        "Pace",
        [metric["pace_s_km"] for metric in metrics],
        lambda value: f"{_clock(value)}/km",
        lambda first, second: _signed_clock(round(second) - round(first)) + "/km",
        lambda values: f"{_spread_clock(values)}/km",
    )
    add(
        "Avg HR",
        [metric["avg_hr"] for metric in metrics],
        lambda value: _value(value, "bpm"),
        lambda first, second: _signed_number(
            (second - first) if first is not None and second is not None else None,
            0,
            "bpm",
        ),
        lambda values: _spread_number(values, "bpm"),
    )
    add(
        "Max HR",
        [metric["max_hr"] for metric in metrics],
        lambda value: _value(value, "bpm"),
        lambda first, second: _signed_number(
            (second - first) if first is not None and second is not None else None,
            0,
            "bpm",
        ),
        lambda values: _spread_number(values, "bpm"),
    )
    add(
        "Avg power",
        [metric["avg_power_w"] for metric in metrics],
        lambda value: _value(value, "W"),
        lambda first, second: _signed_number(
            (second - first) if first is not None and second is not None else None,
            0,
            "W",
        ),
        lambda values: _spread_number(values, "W"),
    )
    add(
        "Ascent",
        [metric["ascent_m"] for metric in metrics],
        lambda value: _value(value, "m"),
        lambda first, second: _signed_number(
            (second - first) if first is not None and second is not None else None,
            0,
            "m",
        ),
        lambda values: _spread_number(values, "m"),
    )
    header = ["", *shorts, "Difference" if len(runs) == 2 else "Spread"]
    return table(header, rows)

def _splits(points: list[dict]) -> list[dict]:
    """One row per full kilometre, read from the distance and time stream."""
    track = _track(points)
    if len(track["points"]) < 2:
        return []
    total = track["distances"][-1]
    rows = []
    for kilometre in range(1, int(total // 1000) + 1):
        start = (kilometre - 1) * 1000.0
        end = kilometre * 1000.0
        start_s = _interpolate(track, start, "t")
        end_s = _interpolate(track, end, "t")
        if start_s is None or end_s is None:
            continue
        rows.append(
            {
                "km": kilometre,
                "seconds": end_s - start_s,
                "hr": _mean_between(track, start, end, "hr"),
                "power": _mean_between(track, start, end, "power"),
            }
        )
    return rows

def _split_table(runs: list[dict]) -> str:
    splits = [
        {row["km"]: row for row in _splits(run["points"])} for run in runs
    ]
    common = sorted(set.intersection(*(set(rows) for rows in splits)))
    if not common:
        return ""
    shorts = [run["short"] for run in runs]
    if len(runs) == 2:
        left, right = splits
        rows = []
        for kilometre in common:
            first = left[kilometre]
            second = right[kilometre]
            rows.append(
                [
                    str(kilometre),
                    _clock(first["seconds"]),
                    _clock(second["seconds"]),
                    _signed_clock(round(second["seconds"]) - round(first["seconds"])),
                    _value(first["hr"], "bpm"),
                    _value(second["hr"], "bpm"),
                    _value(first["power"], "W"),
                    _value(second["power"], "W"),
                ]
            )
        return table(
            [
                "km",
                shorts[0],
                shorts[1],
                "Δ",
                f"{shorts[0]} HR",
                f"{shorts[1]} HR",
                f"{shorts[0]} power",
                f"{shorts[1]} power",
            ],
            rows,
        )
    rows = []
    for kilometre in common:
        values = [run_splits[kilometre]["seconds"] for run_splits in splits]
        rounded = [round(value) for value in values]
        rows.append(
            [
                str(kilometre),
                *[_clock(value) for value in values],
                _clock(max(rounded) - min(rounded)),
            ]
        )
    return table(["km", *shorts, "Spread"], rows)

def _axes_for(
    point_lists: list[list[dict]],
    series: tuple = chartkit.SERIES,
    plot_top: float = chartkit.PAD_TOP,
    plot_bottom: float = chartkit.HEIGHT - chartkit.PAD_BOTTOM,
) -> list:
    """One shared y axis per stream, scaled over every run that holds it."""
    axes = []
    for item in series:
        key = f"{item['key']}_s"
        values = [
            point[key]
            for points in point_lists
            for point in points
            if point.get(key) is not None
        ]
        if len(values) < 2:
            continue
        low, high = chartkit.axis_bounds(values)
        lo, hi, ticks = chartkit.nice_axis(low, high, key=item["key"])
        y = chartkit._scale(lo, hi, plot_top, plot_bottom, item["invert"])
        axes.append((item, y, ticks))
    return axes

def _tick_labels(axes: list, svg: list[str]) -> None:
    """The per-stream tick numbers in the line colour, one column per stream."""
    plot_left = chartkit.PAD_LEFT
    plot_right = chartkit.WIDTH - chartkit.PAD_RIGHT
    for item, y, ticks in axes:
        colour = chartkit.SERIES_COLOURS[item["slot"]]
        offset = 62 if item["outboard"] else 10
        label_x = plot_left - offset if item["side"] == "left" else plot_right + offset
        anchor = "end" if item["side"] == "left" else "start"
        shown = set()
        for tick in ticks:
            text = chartkit._series_text(item, tick)
            if text in shown:
                continue
            shown.add(text)
            svg.append(
                f'<text class="k{item["slot"]}" x="{label_x:.0f}" y="{y(tick) + 5:.1f}" '
                f'font-size="14" fill="{colour}" text-anchor="{anchor}">{text}</text>'
            )

def _chart_block(
    run: dict,
    chart_id: str,
    group: str,
    time_max: float,
    distance_max: float,
) -> str:
    """One run's stream chart on the shared time or distance axis."""
    points = run["chart_points"]
    series = chartkit.SERIES
    plot_left = chartkit.PAD_LEFT
    plot_top = chartkit.PAD_TOP
    plot_bottom = chartkit.HEIGHT - chartkit.PAD_BOTTOM
    plot_right = chartkit.WIDTH - chartkit.PAD_RIGHT

    axes = _axes_for([points], series)

    controls = []
    for item, _y, _ticks in axes:
        control_id = f"{chart_id}-{item['key']}"
        controls.append(
            f'<input type="checkbox" class="c{item["slot"]}" id="{control_id}" checked>'
            f'<label class="n{item["slot"]}" for="{control_id}">{item["label"]}</label>'
        )

    title = f"Stream metrics · {run['label']}"
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{chartkit.WIDTH}" '
        f'height="{chartkit.HEIGHT}" viewBox="0 0 {chartkit.WIDTH} {chartkit.HEIGHT}" '
        f'role="img" {chartkit.FONT} fill="currentColor" aria-labelledby="{chart_id}-title">',
        f'<title id="{chart_id}-title">{escape(title)}</title>',
        f'<text x="{plot_left}" y="24" font-size="16">{escape(title)}</text>',
        f'<text x="{plot_left}" y="46" font-size="13" opacity=".8">'
        f'{escape(run["subtitle"])}</text>',
        f'<clipPath id="{chart_id}-clip"><rect x="{plot_left}" y="{plot_top}" '
        f'width="{plot_right - plot_left}" height="{plot_bottom - plot_top}"/></clipPath>',
    ]
    _tick_labels(axes, svg)
    for axis in chartkit.X_AXES:
        extent = time_max if axis["key"] == "t" else distance_max
        label_axis = axis if axis["key"] == "t" else COURSE_AXIS
        svg.append(
            chartkit._orientation_layers(
                points,
                label_axis,
                [(item, y) for item, y, _ticks in axes],
                extent,
                chart_id,
                default=axis["key"] == "distance",
            )
        )
    svg.append(
        f'<rect x="{plot_left}" y="{plot_top}" width="{plot_right - plot_left}" '
        f'height="{plot_bottom - plot_top}" fill="none" stroke="currentColor" '
        f'stroke-opacity=".35"/>'
    )
    svg.append("</svg>")

    return (
        f'<div class="rc rc-cmp-chart" id="{chart_id}" data-cmp="{group}" '
        f'data-run="{run["side"]}" data-run-label="{run["short"]}" '
        f'data-tmax="{time_max:.1f}" data-dmax="{distance_max:.1f}" '
        f'data-hover="{chartkit._hover_columns(series)}" '
        f'data-samples="{chartkit._samples(points, series)}">'
        + "".join(controls)
        + "\n"
        + "\n".join(svg)
        + "\n</div>"
    )

BOTH_READOUT_Y = 74
BOTH_READOUT_STEP = 19
BOTH_READOUT_GAP = 10


def _combined_plot_top(lines: int) -> float:
    """Leave one cursor readout line per run, plus the header line."""
    last_bottom = BOTH_READOUT_Y + (max(1, lines) - 1) * BOTH_READOUT_STEP + 5
    return max(chartkit.PAD_TOP, last_bottom + BOTH_READOUT_GAP)


def _combined_layers(
    runs: list[dict],
    axes: list,
    axis: dict,
    x_max: float,
    chart_id: str,
    default: bool,
    plot_top: float,
) -> str:
    """Ticks, every run's lines and a cursor for one x axis of the combined chart."""
    plot_left = chartkit.PAD_LEFT
    plot_right = chartkit.WIDTH - chartkit.PAD_RIGHT
    plot_bottom = chartkit.HEIGHT - chartkit.PAD_BOTTOM
    width_px = plot_right - plot_left
    x_key = axis["key"]

    def x_px(value: float) -> float:
        return plot_left + (value / x_max) * width_px

    parts = []
    for value, label in chartkit._x_ticks(x_key, x_max):
        x = x_px(value)
        parts.append(
            '<g class="tk">'
            f'<line x1="{x:.1f}" y1="{plot_top}" x2="{x:.1f}" y2="{plot_bottom}" '
            'stroke="currentColor" stroke-opacity=".16"/>'
            f'<text x="{x:.1f}" y="{plot_bottom + 22}" font-size="14" '
            f'text-anchor="middle">{label}</text>'
            "</g>"
        )
    parts.append(
        f'<text x="{plot_left + width_px / 2:.1f}" y="{chartkit.HEIGHT - 14}" '
        f'font-size="13" opacity=".8" text-anchor="middle">{escape(axis["axis_label"])}</text>'
    )

    lines = []
    for item, y, _ticks in axes:
        colour = chartkit.SERIES_COLOURS[item["slot"]]
        for run in runs:
            dash = RUN_STYLES[run["side"]]["chart_dash"]
            lines.extend(
                chartkit._polylines(
                    run["chart_points"],
                    x_key,
                    x_px,
                    y,
                    f"{item['key']}_s",
                    item["slot"],
                    "s",
                    f' {chartkit.POLYLINE_STYLE} stroke="{colour}"{dash}',
                )
            )
    parts.append(f'<g clip-path="url(#{chart_id}-clip)">')
    parts.extend(lines)
    parts.append("</g>")
    parts.append(
        f'<g class="hz" visibility="hidden">'
        f'<line class="hc" x1="{plot_left}" y1="{plot_top}" x2="{plot_left}" '
        f'y2="{plot_bottom}" stroke="currentColor" stroke-opacity=".8" '
        f'stroke-width="1" stroke-dasharray="3 2"/>'
        f'<text class="ht" x="{plot_left}" y="{chartkit.READOUT_Y}" font-size="14"></text>'
        "</g>"
    )
    hidden = "" if default else ' visibility="hidden"'
    return f'<g class="{axis["layer"]}"{hidden}>' + "\n".join(parts) + "</g>"

def _combined_chart(
    runs: list[dict],
    chart_id: str,
    group: str,
    time_max: float,
    distance_max: float,
) -> str:
    """All runs in one chart, with one shared y axis per stream."""
    series = chartkit.SERIES
    plot_left = chartkit.PAD_LEFT
    plot_top = _combined_plot_top(len(runs) + 1)
    plot_bottom = chartkit.HEIGHT - chartkit.PAD_BOTTOM
    plot_right = chartkit.WIDTH - chartkit.PAD_RIGHT
    axes = _axes_for([run["chart_points"] for run in runs], series, plot_top)

    controls = []
    for item, _y, _ticks in axes:
        control_id = f"{chart_id}-{item['key']}"
        controls.append(
            f'<input type="checkbox" class="c{item["slot"]}" id="{control_id}" checked>'
            f'<label class="n{item["slot"]}" for="{control_id}">{item["label"]}</label>'
        )

    heading = "Both runs" if len(runs) == 2 else "All three runs"
    title = f"{heading} · " + " vs ".join(run["short"] for run in runs)
    styles = " · ".join(
        f"{RUN_STYLES[run['side']]['chart_name']} {run['short']}" for run in runs
    )
    subtitle = f"{styles} · {chartkit._smooth_note(series)}"
    labels = " ".join(
        f'data-label-{run["side"]}="{run["short"]}"' for run in runs
    )
    samples = " ".join(
        f'data-samples-{run["side"]}="{chartkit._samples(run["chart_points"], series)}"'
        for run in runs
    )
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{chartkit.WIDTH}" '
        f'height="{chartkit.HEIGHT}" viewBox="0 0 {chartkit.WIDTH} {chartkit.HEIGHT}" '
        f'role="img" {chartkit.FONT} fill="currentColor" aria-labelledby="{chart_id}-title">',
        f'<title id="{chart_id}-title">{escape(title)}</title>',
        f'<text x="{plot_left}" y="24" font-size="16">{escape(title)}</text>',
        f'<text x="{plot_left}" y="46" font-size="13" opacity=".8">'
        f'{escape(subtitle)}</text>',
        f'<clipPath id="{chart_id}-clip"><rect x="{plot_left}" y="{plot_top}" '
        f'width="{plot_right - plot_left}" height="{plot_bottom - plot_top}"/></clipPath>',
    ]
    _tick_labels(axes, svg)
    for axis in chartkit.X_AXES:
        extent = time_max if axis["key"] == "t" else distance_max
        label_axis = axis if axis["key"] == "t" else COURSE_AXIS
        svg.append(
            _combined_layers(
                runs,
                axes,
                label_axis,
                extent,
                chart_id,
                default=axis["key"] == "distance",
                plot_top=plot_top,
            )
        )
    svg.append(
        f'<rect x="{plot_left}" y="{plot_top}" width="{plot_right - plot_left}" '
        f'height="{plot_bottom - plot_top}" fill="none" stroke="currentColor" '
        f'stroke-opacity=".35"/>'
    )
    svg.append("</svg>")

    return (
        f'<div class="rc rc-cmp-both" id="{chart_id}" data-cmp="{group}-both" '
        f'data-map="{group}" {labels} '
        f'data-tmax="{time_max:.1f}" data-dmax="{distance_max:.1f}" '
        f'data-hover="{chartkit._hover_columns(series)}" {samples}>'
        + "".join(controls)
        + "\n"
        + "\n".join(svg)
        + "\n</div>"
    )

def _map_slices(points: list[dict], chunk_m: float) -> list[list[dict]]:
    """The located track in slices short enough for a dot to follow."""
    located = [
        point
        for point in points
        if point.get("lat") is not None
        and point.get("lon") is not None
        and point.get("distance") is not None
    ]
    slices = []
    index = 0
    while index < len(located) - 1:
        end = index
        while (
            end < len(located) - 1
            and located[end]["distance"] - located[index]["distance"] < chunk_m
        ):
            end += 1
        if end == index:
            end += 1
        chunk = located[index : end + 1]
        if len(chunk) >= 2 and chunk[-1]["distance"] > chunk[0]["distance"]:
            slices.append(chunk)
        index = end
    return slices

def _dot_markup(side: str) -> str:
    """The map dot for one run: ring, filled dot or diamond."""
    colour = RUN_COLOURS[side]
    if side == "a":
        return (
            f'<g class="cdm" data-run="a" visibility="hidden">'
            f'<circle r="8" fill="none" stroke="{colour}" stroke-width="3"/></g>'
        )
    if side == "b":
        return (
            f'<g class="cdm" data-run="b" visibility="hidden">'
            f'<circle r="4.5" fill="{colour}" stroke="#ffffff" stroke-width="1.2"/></g>'
        )
    return (
        f'<g class="cdm" data-run="c" visibility="hidden">'
        f'<polygon points="0,-6 6,0 0,6 -6,0" fill="{colour}" '
        'stroke="#ffffff" stroke-width="1.2"/></g>'
    )

def _map_block(runs: list[dict], group: str) -> str:
    """One map with every track and a dot for each run."""
    width = chartkit.WIDTH - chartkit.PAD_LEFT - chartkit.PAD_RIGHT
    frame = chartkit.map_frame(
        [run["course_points"] for run in runs],
        width,
        chartkit.MAP_MAX_HEIGHT,
    )
    if frame is None:
        return ""
    project = frame["project"]
    panel_width, panel_height = frame["width"], frame["height"]
    tile_url = TILE_SERVER

    parts = [
        f'<div class="rc rc-map rc-cmp-map" id="{group}-mapblock" data-cmp="{group}">',
        '<div class="rctl">',
        '<span class="rl2">zoom</span>',
    ]
    zoom = [
        (f"{group}-fit", "z1", "Fit", True),
        (f"{group}-close", "z2", "Close", False),
        (f"{group}-closer", "z3", "Closer", False),
    ]
    parts.extend(
        f'<input type="radio" class="rz {css}" name="{group}-zoom" id="{control_id}"'
        + (" checked" if checked else "")
        + f'><label for="{control_id}">{label}</label>'
        for control_id, css, label, checked in zoom
    )
    parts.extend(
        [
            f'<a class="rreset" href="#{group}-origin">⟲ reset</a>',
            '<span class="rattr">© OpenStreetMap contributors</span>',
            "</div>",
            '<div class="rmap">',
            f'<span id="{group}-origin"></span>',
            f'<svg class="msvg" xmlns="http://www.w3.org/2000/svg" width="{panel_width:.0f}" '
            f'height="{panel_height:.0f}" viewBox="0 0 {panel_width:.1f} {panel_height:.1f}" '
            f'preserveAspectRatio="xMidYMid meet" role="img" {chartkit.FONT} '
            f'fill="currentColor" aria-label="Comparison route map">',
            f'<clipPath id="{group}-map"><rect x="{-panel_width / 2:.1f}" '
            f'y="{-panel_height / 2:.1f}" width="{panel_width * 2:.1f}" '
            f'height="{panel_height * 2:.1f}"/></clipPath>',
            f'<g clip-path="url(#{group}-map)">',
        ]
    )
    for x, y, size, zoom_level, tile_x, tile_y in frame["tiles"]:
        url = tile_url.format(z=zoom_level, x=tile_x, y=tile_y)
        parts.append(
            f'<image x="{x:.1f}" y="{y:.1f}" width="{size:.1f}" height="{size:.1f}" '
            f'href="{url}" preserveAspectRatio="none"/>'
        )
    for run in runs:
        side = run["side"]
        colour = RUN_COLOURS[side]
        for chunk in _map_slices(run["course_points"], chartkit.MAP_CHUNK_M):
            points = " ".join(
                "%.0f,%.0f" % project(point["lat"], point["lon"]) for point in chunk
            )
            parts.append(
                f'<polyline points="{points}" fill="none" stroke="{colour}" '
                f'stroke-width="{RUN_WIDTHS[side]}" stroke-linejoin="round" '
                f'stroke-linecap="round" opacity="{RUN_OPACITY[side]}" '
                f'data-run="{side}"{RUN_MAP_DASH[side]} '
                f'data-at="{chunk[0]["distance"]:.1f},{chunk[-1]["distance"]:.1f}"/>'
            )
    parts.append("</g>")

    located_first = [
        point
        for point in runs[0]["course_points"]
        if point.get("lat") is not None and point.get("lon") is not None
    ]
    start = project(located_first[0]["lat"], located_first[0]["lon"])
    finish = project(located_first[-1]["lat"], located_first[-1]["lon"])
    parts.append(
        f'<circle class="mk mka" cx="{start[0]:.0f}" cy="{start[1]:.0f}" r="4" '
        'fill="#ffffff" stroke="#000000" stroke-width="1"/>'
    )
    finish_id = f"{group}-finish"
    fx, fy = round(finish[0]), round(finish[1])
    parts.append(
        f'<clipPath id="{finish_id}"><circle cx="{fx}" cy="{fy}" r="4"/></clipPath>'
    )
    cell = 8 / 4
    squares = "".join(
        f'<rect x="{fx - 4 + column * cell:g}" y="{fy - 4 + row * cell:g}" '
        f'width="{cell:g}" height="{cell:g}" fill="#000000"/>'
        for row in range(4)
        for column in range(4)
        if (row + column) % 2 == 0
    )
    parts.append(
        f'<g class="mk mkb" clip-path="url(#{finish_id})">'
        f'<rect x="{fx - 4}" y="{fy - 4}" width="8" height="8" fill="#ffffff"/>{squares}</g>'
    )
    parts.append(
        f'<circle class="mk mkb" cx="{fx}" cy="{fy}" r="4" fill="none" '
        'stroke="#000000" stroke-width="1"/>'
    )
    for run in runs:
        parts.append(_dot_markup(run["side"]))
    parts.append("</svg></div></div>")
    return "".join(parts)

def _map_legend(runs: list[dict]) -> str:
    """The one line above the map that names each run's line and dot."""
    parts = [
        f"{run['short']} is the {RUN_STYLES[run['side']]['map_line']} line "
        f"and the {RUN_STYLES[run['side']]['map_dot']}"
        for run in runs
    ]
    return "Map: " + "; ".join(parts) + ". The cursor in any chart moves all dots."

COMPARE_SCRIPT = """const ZOOM = { z1: 1, z2: 1.7, z3: 2.5 };
const MIN_ZOOM = 0.5;
const MAX_ZOOM = 4;
// Bump when this script's contract with the markup changes.
const SCRIPT_VERSION = '2';

const clock = (seconds) => {
  const total = Math.max(0, Math.round(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const rest = total % 60;
  const pad = (value) => String(value).padStart(2, '0');
  return hours ? `${hours}:${pad(minutes)}:${pad(rest)}` : `${minutes}:${pad(rest)}`;
};

const signed = (seconds) => {
  const sign = seconds >= 0 ? '+' : '−';
  const total = Math.abs(Math.round(seconds));
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  return `${sign}${minutes}:${String(rest).padStart(2, '0')}`;
};

const format = {
  hr: (value) => `${Math.round(value)} bpm`,
  power: (value) => `${Math.round(value)} W`,
  pace: (value) => `${clock(value)}/km`,
  speed: (value) => `${Math.round(value)} km/h`,
  elevation: (value) => `${Math.round(value)} m`,
};

const attachedCharts = new WeakSet();
const attachedMaps = new WeakSet();
const attachedAxes = new WeakSet();
const attachedBoth = new WeakSet();

const parseSamples = (text) =>
  (text || '')
    .split(';')
    .filter(Boolean)
    .map((row) => row.split(',').map((cell) => (cell === '' ? null : Number(cell))))
    .filter((row) => row.length > 2 && Number.isFinite(row[1]))
    .sort((left, right) => left[1] - right[1]);

const parseHover = (text) =>
  (text || '')
    .split(',')
    .filter(Boolean)
    .map((entry) => {
      const [key, slot] = entry.split(':');
      return { key, slot: Number(slot) };
    });

const parseChart = (chart) => {
  if (chart.__rcc) return chart.__rcc;
  const svg = chart.querySelector('svg');
  const clip = svg && svg.querySelector('clipPath rect');
  if (!svg || !clip) return null;
  const rows = parseSamples(chart.dataset.samples);
  if (rows.length < 2) return null;
  chart.__rcc = {
    rows,
    hover: parseHover(chart.dataset.hover),
    svg,
    left: Number(clip.getAttribute('x')),
    top: Number(clip.getAttribute('y')),
    across: Number(clip.getAttribute('width')),
    down: Number(clip.getAttribute('height')),
    tmax: Number(chart.dataset.tmax) || 0,
    dmax: Number(chart.dataset.dmax) || 0,
    cursors: {
      t: svg.querySelector('g.xt .hz'),
      d: svg.querySelector('g.xd .hz'),
    },
  };
  return chart.__rcc;
};

const parseBoth = (chart) => {
  if (chart.__rccBoth) return chart.__rccBoth;
  const svg = chart.querySelector('svg');
  const clip = svg && svg.querySelector('clipPath rect');
  if (!svg || !clip) return null;
  const rows = {
    a: parseSamples(chart.dataset.samplesA),
    b: parseSamples(chart.dataset.samplesB),
    c: parseSamples(chart.dataset.samplesC),
  };
  if (rows.a.length < 2 || rows.b.length < 2) return null;
  chart.__rccBoth = {
    rows,
    hover: parseHover(chart.dataset.hover),
    svg,
    left: Number(clip.getAttribute('x')),
    top: Number(clip.getAttribute('y')),
    across: Number(clip.getAttribute('width')),
    down: Number(clip.getAttribute('height')),
    tmax: Number(chart.dataset.tmax) || 0,
    dmax: Number(chart.dataset.dmax) || 0,
    labels: {
      a: chart.dataset.labelA || '',
      b: chart.dataset.labelB || '',
      c: chart.dataset.labelC || '',
    },
    cursors: {
      t: svg.querySelector('g.xt .hz'),
      d: svg.querySelector('g.xd .hz'),
    },
  };
  return chart.__rccBoth;
};

const nearestBy = (rows, column, value) => {
  let low = 0;
  let high = rows.length - 1;
  while (low < high) {
    const mid = (low + high) >> 1;
    if (rows[mid][column] < value) low = mid + 1;
    else high = mid;
  }
  const after = rows[low];
  const before = rows[Math.max(0, low - 1)];
  return Math.abs(before[column] - value) <= Math.abs(after[column] - value)
    ? before
    : after;
};

const valueAt = (rows, distance, column) => {
  if (distance <= rows[0][1]) return rows[0][column];
  if (distance >= rows[rows.length - 1][1]) return rows[rows.length - 1][column];
  let low = 0;
  let high = rows.length - 1;
  while (low + 1 < high) {
    const mid = (low + high) >> 1;
    if (rows[mid][1] <= distance) low = mid;
    else high = mid;
  }
  const first = rows[low];
  const next = rows[high];
  const span = next[1] - first[1];
  const fraction = span > 0 ? (distance - first[1]) / span : 0;
  const start = first[column];
  const end = next[column];
  if (start === null || end === null) return start === null ? end : start;
  return start + (end - start) * fraction;
};

const distanceAtTime = (rows, time) => {
  if (time <= rows[0][0]) return rows[0][1];
  const last = rows[rows.length - 1];
  if (time >= last[0]) return last[1];
  let low = 0;
  let high = rows.length - 1;
  while (low + 1 < high) {
    const mid = (low + high) >> 1;
    if (rows[mid][0] <= time) low = mid;
    else high = mid;
  }
  const first = rows[low];
  const next = rows[high];
  const span = next[0] - first[0];
  const fraction = span > 0 ? (time - first[0]) / span : 0;
  return first[1] + (next[1] - first[1]) * fraction;
};

const chartsFor = (id) =>
  [...document.querySelectorAll('.rc-cmp-chart, .rc-cmp-both')].filter(
    (chart) => chart.dataset.cmp === id
  );

const bothFor = (mapId) =>
  [...document.querySelectorAll('.rc-cmp-both')].find(
    (chart) => chart.dataset.map === mapId
  );

const switchFor = (id) =>
  [...document.querySelectorAll('.rc-cmp-axis')].find((node) => node.dataset.cmp === id);

const axisOf = (id) => {
  const control = switchFor(id);
  const time = control && control.querySelector('input.cx-t');
  return time && time.checked ? 't' : 'd';
};

const extentOf = (info, axis) => (axis === 't' ? info.tmax : info.dmax);

const applyAxes = (id) => {
  const axis = axisOf(id);
  for (const chart of chartsFor(id)) {
    const layers = { t: chart.querySelector('g.xt'), d: chart.querySelector('g.xd') };
    for (const key of ['t', 'd']) {
      if (layers[key]) {
        layers[key].setAttribute('visibility', key === axis ? 'visible' : 'hidden');
      }
    }
  }
};

const signedKm = (metres) => {
  const sign = metres >= 0 ? '+' : '−';
  return `${sign}${(Math.abs(metres) / 1000).toFixed(2)} km`;
};

const mapFor = (id) =>
  [...document.querySelectorAll('.rc-cmp-map')].find((wrap) => wrap.dataset.cmp === id);

const readoutFor = (id) =>
  [...document.querySelectorAll('.rc-cmp-read')].find((line) => line.dataset.cmp === id);

const hideChart = (chart) => {
  for (const cursor of chart.querySelectorAll('.hz')) {
    cursor.setAttribute('visibility', 'hidden');
  }
};

const hideDots = (id) => {
  const map = mapFor(id);
  if (!map) return;
  for (const dot of map.querySelectorAll('.cdm')) {
    dot.setAttribute('visibility', 'hidden');
  }
};

const hideBothChart = (chart) => {
  for (const cursor of chart.querySelectorAll('.hz')) {
    cursor.setAttribute('visibility', 'hidden');
  }
  for (const label of chart.querySelectorAll('.ht')) label.textContent = '';
};

const hideBoth = (chart) => {
  hideBothChart(chart);
  hideDots(chart.dataset.map);
};

const hideGroup = (id) => {
  for (const chart of chartsFor(id)) hideChart(chart);
  hideDots(id);
  const line = readoutFor(id);
  if (line) line.textContent = '';
  const other = bothFor(id);
  if (other) hideBothChart(other);
};

const writeChart = (chart, info, axis, value, distance) => {
  const extent = extentOf(info, axis);
  const cursor = info.cursors[axis];
  if (!cursor || !extent) return;
  for (const key of ['t', 'd']) {
    const other = info.cursors[key];
    if (other && key !== axis) other.setAttribute('visibility', 'hidden');
  }
  const x = info.left + (value / extent) * info.across;
  cursor.querySelector('.hc').setAttribute('x1', x.toFixed(1));
  cursor.querySelector('.hc').setAttribute('x2', x.toFixed(1));
  const label = cursor.querySelector('.ht');
  while (label.firstChild) label.removeChild(label.firstChild);
  const append = (content, attrs) => {
    const span = document.createElementNS('http://www.w3.org/2000/svg', 'tspan');
    for (const name of Object.keys(attrs || {})) span.setAttribute(name, attrs[name]);
    span.textContent = content;
    label.appendChild(span);
  };
  const at = nearestBy(info.rows, axis === 't' ? 0 : 1, value);
  append(
    axis === 't' ? clock(value) : `${(distance / 1000).toFixed(2)} km`,
    {}
  );
  const second =
    axis === 't'
      ? `${(distance / 1000).toFixed(2)} km`
      : clock(valueAt(info.rows, distance, 0));
  if (second) append(second, { dx: '9' });
  info.hover.forEach((series, index) => {
    const seriesValue = at[2 + index];
    if (seriesValue === null || !Number.isFinite(seriesValue)) return;
    const line = info.svg.querySelector(`.s${series.slot}`);
    append(format[series.key](seriesValue), {
      class: `v${series.slot}`,
      dx: '9',
      fill: line ? line.getAttribute('stroke') : 'currentColor',
    });
  });
  cursor.setAttribute('visibility', 'visible');
};

const parseSlices = (svg) => {
  const out = {};
  for (const line of svg.querySelectorAll('polyline[data-run]')) {
    const [from, to] = (line.dataset.at || '').split(',').map(Number);
    const points = (line.getAttribute('points') || '')
      .trim()
      .split(' ')
      .filter(Boolean)
      .map((pair) => pair.split(',').map(Number));
    if (!points.length || !Number.isFinite(from) || !Number.isFinite(to)) continue;
    const run = line.dataset.run;
    if (!out[run]) out[run] = [];
    out[run].push({ from, to, points });
  }
  return out;
};

const sliceAt = (slices, distance) => {
  let low = 0;
  let high = slices.length - 1;
  while (low <= high) {
    const mid = (low + high) >> 1;
    if (distance < slices[mid].from) high = mid - 1;
    else if (distance > slices[mid].to) low = mid + 1;
    else return slices[mid];
  }
  return null;
};

const updateDots = (id, positions) => {
  const map = mapFor(id);
  const svg = map && map.querySelector('.msvg');
  if (!svg) return;
  if (!map.__rccSlices) map.__rccSlices = parseSlices(svg);
  for (const run of ['a', 'b', 'c']) {
    const dot = svg.querySelector(`.cdm[data-run="${run}"]`);
    if (!dot) continue;
    const distance = positions[run];
    if (distance === null || distance === undefined) {
      dot.setAttribute('visibility', 'hidden');
      continue;
    }
    const slice = sliceAt(map.__rccSlices[run], distance);
    if (!slice) {
      dot.setAttribute('visibility', 'hidden');
      continue;
    }
    const span = slice.to - slice.from;
    const fraction = span > 0 ? Math.min(1, Math.max(0, (distance - slice.from) / span)) : 0;
    const first = slice.points[0];
    const last = slice.points[slice.points.length - 1];
    dot.setAttribute(
      'transform',
      `translate(${(first[0] + (last[0] - first[0]) * fraction).toFixed(1)} ` +
        `${(first[1] + (last[1] - first[1]) * fraction).toFixed(1)})`
    );
    dot.setAttribute('visibility', 'visible');
  }
};

const differenceText = (axis, entries) => {
  if (entries.length < 2) return '';
  if (entries.length === 2) {
    return axis === 't'
      ? signedKm(entries[1].distance - entries[0].distance)
      : signed(entries[1].time - entries[0].time);
  }
  if (axis === 't') {
    const distances = entries.map((item) => Math.round(item.distance));
    return `spread ${((Math.max(...distances) - Math.min(...distances)) / 1000).toFixed(2)} km`;
  }
  const times = entries
    .map((item) => Math.round(item.time))
    .filter(Number.isFinite);
  return times.length > 1
    ? `spread ${clock(Math.max(...times) - Math.min(...times))}`
    : '';
};

const comparisonText = (axis, value, entries) => {
  if (!entries.length) return '';
  if (axis === 't') {
    let text = `At ${clock(value)}`;
    for (const item of entries) {
      text += ` · ${item.label} ${(item.distance / 1000).toFixed(2)} km`;
    }
    const difference = differenceText(axis, entries);
    if (difference) text += ` · ${difference}`;
    return text;
  }
  let text = `At ${(value / 1000).toFixed(2)} km`;
  for (const item of entries) {
    if (Number.isFinite(item.time)) text += ` · ${item.label} ${clock(item.time)}`;
  }
  const difference = differenceText(axis, entries);
  if (difference) text += ` · ${difference}`;
  return text;
};

const bothSegments = (axis, value, entries, info) => {
  const head = axis === 't'
    ? `At ${clock(value)}`
    : `At ${(value / 1000).toFixed(2)} km`;
  const segments = [[{ text: head }]];
  for (const item of entries) {
    const parts = [{ text: `${item.label} ` }];
    parts.push({
      text: axis === 't'
        ? `${(item.distance / 1000).toFixed(2)} km`
        : clock(item.time),
    });
    info.hover.forEach((series, index) => {
      const seriesValue = item.row ? item.row[2 + index] : null;
      if (seriesValue === null || !Number.isFinite(seriesValue)) return;
      const line = info.svg.querySelector(`.s${series.slot}`);
      parts.push({
        text: ` ${format[series.key](seriesValue)}`,
        cls: `v${series.slot}`,
        fill: line ? line.getAttribute('stroke') : 'currentColor',
      });
    });
    segments.push(parts);
  }
  const difference = differenceText(axis, entries);
  if (difference) segments.push([{ text: ` · ${difference}` }]);
  return segments;
};

const writeBothText = (label, axis, value, entries, info) => {
  while (label.firstChild) label.removeChild(label.firstChild);
  const segments = bothSegments(axis, value, entries, info);
  const head = segments[0];
  const blocks = segments.slice(1, 1 + entries.length);
  const tail = segments.slice(1 + entries.length);
  const lines = [[head], ...blocks.map((block) => [block])];
  if (tail.length) lines[lines.length - 1].push(...tail);
  lines.forEach((line, index) => {
    let first = true;
    for (const segment of line) {
      for (const part of segment) {
        const span = document.createElementNS('http://www.w3.org/2000/svg', 'tspan');
        if (first) {
          span.setAttribute('x', label.getAttribute('x'));
          if (index) span.setAttribute('dy', '19');
          first = false;
        }
        if (part.cls) span.setAttribute('class', part.cls);
        if (part.fill) span.setAttribute('fill', part.fill);
        span.textContent = part.text;
        label.appendChild(span);
      }
    }
  });
};

const showGroup = (id, axis, value) => {
  const other = bothFor(id);
  if (other) hideBothChart(other);
  const entries = [];
  const positions = { a: null, b: null, c: null };
  for (const chart of chartsFor(id)) {
    const info = parseChart(chart);
    if (!info) continue;
    const run = chart.dataset.run;
    const label = chart.dataset.runLabel || '';
    if (axis === 't') {
      const first = info.rows[0][0];
      const last = info.rows[info.rows.length - 1][0];
      if (!info.tmax || value < first - 1 || value > last + 1) {
        hideChart(chart);
        continue;
      }
      const time = Math.min(last, Math.max(first, value));
      const distance = distanceAtTime(info.rows, time);
      writeChart(chart, info, 't', time, distance);
      positions[run] = distance;
      entries.push({ label, time, distance });
    } else {
      const first = info.rows[0][1];
      const last = info.rows[info.rows.length - 1][1];
      if (!info.dmax || value < first - 1 || value > last + 1) {
        hideChart(chart);
        continue;
      }
      const distance = Math.min(last, Math.max(first, value));
      const time = valueAt(info.rows, distance, 0);
      writeChart(chart, info, 'd', distance, distance);
      positions[run] = distance;
      entries.push({ label, time, distance });
    }
  }
  updateDots(id, positions);
  const line = readoutFor(id);
  if (line) line.textContent = comparisonText(axis, value, entries);
};

const showBoth = (chart, axis, value) => {
  const info = parseBoth(chart);
  if (!info) return;
  const mapId = chart.dataset.map;
  for (const main of chartsFor(mapId)) hideChart(main);
  const mainLine = readoutFor(mapId);
  if (mainLine) mainLine.textContent = '';
  const entries = [];
  const positions = { a: null, b: null, c: null };
  for (const run of ['a', 'b', 'c']) {
    const rows = info.rows[run];
    if (!rows || rows.length < 2) continue;
    const label = info.labels[run];
    if (axis === 't') {
      const first = rows[0][0];
      const last = rows[rows.length - 1][0];
      if (value < first - 1 || value > last + 1) continue;
      const time = Math.min(last, Math.max(first, value));
      const distance = distanceAtTime(rows, time);
      positions[run] = distance;
      entries.push({ label, time, distance, row: nearestBy(rows, 0, time) });
    } else {
      const first = rows[0][1];
      const last = rows[rows.length - 1][1];
      if (value < first - 1 || value > last + 1) continue;
      const distance = Math.min(last, Math.max(first, value));
      const time = valueAt(rows, distance, 0);
      positions[run] = distance;
      entries.push({ label, time, distance, row: nearestBy(rows, 1, distance) });
    }
  }
  const extent = axis === 't' ? info.tmax : info.dmax;
  const cursor = info.cursors[axis];
  if (cursor && extent && entries.length) {
    for (const key of ['t', 'd']) {
      const layer = info.cursors[key];
      if (layer && key !== axis) layer.setAttribute('visibility', 'hidden');
    }
    const x = info.left + (value / extent) * info.across;
    cursor.querySelector('.hc').setAttribute('x1', x.toFixed(1));
    cursor.querySelector('.hc').setAttribute('x2', x.toFixed(1));
    writeBothText(cursor.querySelector('.ht'), axis, value, entries, info);
    cursor.setAttribute('visibility', 'visible');
  } else {
    hideBothChart(chart);
  }
  updateDots(mapId, positions);
};

const attachChart = (chart) => {
  if (attachedCharts.has(chart)) return;
  if (chart.dataset.rccChart === SCRIPT_VERSION) return;
  const info = parseChart(chart);
  if (!info) return;
  attachedCharts.add(chart);
  chart.dataset.rccChart = SCRIPT_VERSION;
  applyAxes(chart.dataset.cmp);
  const aim = (event) => {
    const box = info.svg.getBoundingClientRect();
    const view = info.svg.viewBox.baseVal;
    if (!box.width || !box.height || !view.width) return;
    const x = ((event.clientX - box.left) / box.width) * view.width;
    const y = ((event.clientY - box.top) / box.height) * view.height;
    if (
      x < info.left ||
      x > info.left + info.across ||
      y < info.top ||
      y > info.top + info.down
    ) {
      hideGroup(chart.dataset.cmp);
      return;
    }
    const id = chart.dataset.cmp;
    const axis = axisOf(id);
    const extent = extentOf(info, axis);
    if (!extent) return;
    showGroup(id, axis, ((x - info.left) / info.across) * extent);
  };
  info.svg.addEventListener('pointermove', aim);
  info.svg.addEventListener('pointerdown', aim);
  info.svg.addEventListener('pointerleave', () => hideGroup(chart.dataset.cmp));
};

const attachAxis = (control) => {
  if (attachedAxes.has(control)) return;
  attachedAxes.add(control);
  for (const radio of control.querySelectorAll('input.cx')) {
    radio.addEventListener('change', () => {
      const id = control.dataset.cmp;
      applyAxes(id);
      const both = [...document.querySelectorAll('.rc-cmp-both')].find(
        (chart) => chart.dataset.cmp === id
      );
      if (both) hideBoth(both);
      else hideGroup(id);
    });
  }
};

const attachBoth = (chart) => {
  if (attachedBoth.has(chart)) return;
  if (chart.dataset.rccBoth === SCRIPT_VERSION) return;
  const info = parseBoth(chart);
  if (!info) return;
  attachedBoth.add(chart);
  chart.dataset.rccBoth = SCRIPT_VERSION;
  applyAxes(chart.dataset.cmp);
  const aim = (event) => {
    const box = info.svg.getBoundingClientRect();
    const view = info.svg.viewBox.baseVal;
    if (!box.width || !box.height || !view.width) return;
    const x = ((event.clientX - box.left) / box.width) * view.width;
    const y = ((event.clientY - box.top) / box.height) * view.height;
    if (
      x < info.left ||
      x > info.left + info.across ||
      y < info.top ||
      y > info.top + info.down
    ) {
      hideBoth(chart);
      return;
    }
    const id = chart.dataset.cmp;
    const axis = axisOf(id);
    const extent = axis === 't' ? info.tmax : info.dmax;
    if (!extent) return;
    showBoth(chart, axis, ((x - info.left) / info.across) * extent);
  };
  info.svg.addEventListener('pointermove', aim);
  info.svg.addEventListener('pointerdown', aim);
  info.svg.addEventListener('pointerleave', () => hideBoth(chart));
};

const attachMap = (wrap) => {
  if (attachedMaps.has(wrap)) return;
  if (wrap.dataset.rccMap === SCRIPT_VERSION) return;
  const svg = wrap.querySelector('.msvg');
  if (!svg) return;
  const viewport = wrap.querySelector('.rmap') || wrap;
  attachedMaps.add(wrap);
  wrap.dataset.rccMap = SCRIPT_VERSION;
  viewport.classList.add('live');
  const box = svg.viewBox.baseVal;
  const fit = { x: box.x, y: box.y, w: box.width, h: box.height };
  const view = { ...fit };
  const cover = {
    x: fit.x - fit.w / 2,
    y: fit.y - fit.h / 2,
    w: fit.w * 2,
    h: fit.h * 2,
  };
  let zoom = 1;

  const apply = () =>
    svg.setAttribute(
      'viewBox',
      `${view.x.toFixed(1)} ${view.y.toFixed(1)} ${view.w.toFixed(1)} ${view.h.toFixed(1)}`
    );

  const clamp = () => {
    const limit = (start, size, coverStart, coverSize) => {
      if (size >= coverSize) return coverStart + (coverSize - size) / 2;
      return Math.min(coverStart + coverSize - size, Math.max(coverStart, start));
    };
    view.x = limit(view.x, view.w, cover.x, cover.w);
    view.y = limit(view.y, view.h, cover.y, cover.h);
  };

  const zoomTo = (next, clientX, clientY) => {
    const rect = svg.getBoundingClientRect();
    const fx = rect.width ? (clientX - rect.left) / rect.width : 0.5;
    const fy = rect.height ? (clientY - rect.top) / rect.height : 0.5;
    const anchorX = view.x + fx * view.w;
    const anchorY = view.y + fy * view.h;
    zoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, next));
    view.w = fit.w / zoom;
    view.h = fit.h / zoom;
    view.x = anchorX - fx * view.w;
    view.y = anchorY - fy * view.h;
    clamp();
    apply();
  };

  viewport.addEventListener(
    'wheel',
    (event) => {
      event.preventDefault();
      zoomTo(zoom * Math.exp(-event.deltaY * 0.0015), event.clientX, event.clientY);
    },
    { passive: false }
  );

  viewport.addEventListener('dblclick', (event) => {
    event.preventDefault();
    zoomTo(zoom > 1.2 ? 1 : 2.2, event.clientX, event.clientY);
  });

  let drag = null;
  viewport.addEventListener('pointerdown', (event) => {
    if (event.button !== 0) return;
    drag = { x: event.clientX, y: event.clientY, vx: view.x, vy: view.y };
    viewport.setPointerCapture(event.pointerId);
    viewport.classList.add('dragging');
    event.preventDefault();
  });
  viewport.addEventListener('pointermove', (event) => {
    if (!drag) return;
    const rect = svg.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    view.x = drag.vx - ((event.clientX - drag.x) * view.w) / rect.width;
    view.y = drag.vy - ((event.clientY - drag.y) * view.h) / rect.height;
    clamp();
    apply();
  });
  const stop = (event) => {
    if (!drag) return;
    drag = null;
    viewport.classList.remove('dragging');
    if (event.pointerId !== undefined && viewport.hasPointerCapture(event.pointerId)) {
      viewport.releasePointerCapture(event.pointerId);
    }
  };
  viewport.addEventListener('pointerup', stop);
  viewport.addEventListener('pointercancel', stop);

  const setBase = (base) => {
    const rect = svg.getBoundingClientRect();
    zoomTo(base, rect.left + rect.width / 2, rect.top + rect.height / 2);
  };
  for (const input of wrap.querySelectorAll('input.rz')) {
    input.addEventListener('change', () => {
      const base = ZOOM[input.classList[1]];
      if (base) setBase(base);
    });
  }

  const reset = wrap.querySelector('.rreset');
  if (reset) {
    reset.addEventListener('click', (event) => {
      event.preventDefault();
      zoom = 1;
      Object.assign(view, fit);
      apply();
      const pill = wrap.querySelector('input.z1');
      if (pill) pill.checked = true;
    });
  }
  const checked = wrap.querySelector('input.rz:checked');
  if (checked && ZOOM[checked.classList[1]]) zoom = ZOOM[checked.classList[1]];
  if (zoom !== 1) {
    view.w = fit.w / zoom;
    view.h = fit.h / zoom;
    view.x = fit.x + (fit.w - view.w) / 2;
    view.y = fit.y + (fit.h - view.h) / 2;
    clamp();
  }
  apply();
};

const scan = () => {
  for (const chart of document.querySelectorAll('.rc-cmp-chart')) attachChart(chart);
  for (const chart of document.querySelectorAll('.rc-cmp-both')) attachBoth(chart);
  for (const wrap of document.querySelectorAll('.rc-cmp-map')) attachMap(wrap);
  for (const control of document.querySelectorAll('.rc-cmp-axis')) attachAxis(control);
};

scan();
const watcher = (window.__rccWatcher = window.__rccWatcher || {});
watcher.scan = scan;
if (!watcher.observed) {
  watcher.observed = true;
  let timer = 0;
  const later = () => {
    clearTimeout(timer);
    timer = setTimeout(() => watcher.scan(), 150);
  };
  new MutationObserver(later).observe(document.body, { childList: true, subtree: true });
  window.addEventListener('resize', later);
}"""

def _run_subtitle(run: dict) -> str:
    return chartkit._chart_head(
        run["metrics"]["distance_m"],
        run["metrics"]["duration_s"],
        chartkit.SERIES,
    )

def _comparison_parts(runs: list[dict], offsets: list[dict]) -> dict:
    """Prepare every generated block once for the note and the HTML page."""
    for index, run in enumerate(runs):
        run["side"] = RUN_KEYS[index]
        run["metrics"] = activity_metrics(run["activity"], run["points"])
        run.setdefault("course_points", course_distance_points(run["points"]))
        run["chart_points"] = chartkit._chart_points(
            run["course_points"], chartkit.SERIES
        )
        run["subtitle"] = _run_subtitle(run)
    time_max = max(
        max((point.get("t") or 0) for point in run["chart_points"])
        for run in runs
    ) or 1.0
    distance_max = max(
        max((point.get("distance") or 0) for point in run["chart_points"])
        for run in runs
    ) or 1.0
    group = "rcc-" + "-".join(
        str(run["activity"]["activity_id"]) for run in runs
    )
    map_html = _map_block(runs, group)
    chart_blocks = [
        _chart_block(
            run,
            f"{group}-{run['side']}",
            group,
            time_max,
            distance_max,
        )
        for run in runs
    ]
    axis_switch = (
        f'<div class="rc rc-cmp-axis" data-cmp="{group}">'
        '<span class="rl">x</span>'
        f'<input type="radio" class="cx cx-t" name="{group}-x" '
        f'id="{group}-x-t"><label class="nx" for="{group}-x-t">Time</label>'
        f'<input type="radio" class="cx cx-d" name="{group}-x" '
        f'id="{group}-x-d" checked><label class="nx" for="{group}-x-d">Distance</label>'
        "</div>"
    )
    both_chart = _combined_chart(
        runs,
        f"{group}-both-chart",
        group,
        time_max,
        distance_max,
    )
    both_switch = (
        f'<div class="rc rc-cmp-axis" data-cmp="{group}-both">'
        '<span class="rl">x</span>'
        f'<input type="radio" class="cx cx-t" name="{group}-both-x" '
        f'id="{group}-both-x-t"><label class="nx" for="{group}-both-x-t">Time</label>'
        f'<input type="radio" class="cx cx-d" name="{group}-both-x" '
        f'id="{group}-both-x-d" checked><label class="nx" for="{group}-both-x-d">Distance</label>'
        "</div>"
    )

    properties = {
        "type": "comparison",
        "generator": GENERATOR_VERSION,
        "sport": "running",
    }
    for run in runs:
        suffix = run["side"]
        properties[f"date_{suffix}"] = run["short"]
        properties[f"activity_{suffix}"] = run["activity"]["activity_id"]
        properties[f"fit_{suffix}"] = run["activity"]["filename"]
    worst = worst_offset(offsets)
    properties["course_median_m"] = round(worst["median_m"], 1)
    properties["course_p90_m"] = round(worst["p90_m"], 1)
    properties["course_p95_m"] = round(worst["p95_m"], 1)

    summary = []
    for run in runs:
        metrics = run["metrics"]
        summary.append(
            f"{run['short']} · {metrics['distance_m'] / 1000.0:.2f} km · "
            f"{_clock(metrics['duration_s'])} · "
            f"{_clock(metrics['pace_s_km'])}/km · "
            f"HR {_value(metrics['avg_hr'], 'bpm')} · "
            f"{_value(metrics['avg_power_w'], 'W')}"
        )
    summary.append(f"Same course: {course_summary(offsets)}.")
    return {
        "group": group,
        "time_max": time_max,
        "distance_max": distance_max,
        "map_html": map_html,
        "chart_blocks": chart_blocks,
        "axis_switch": axis_switch,
        "both_chart": both_chart,
        "both_switch": both_switch,
        "readout": f'<div class="rc-cmp-read" data-cmp="{group}"></div>',
        "comparison": _comparison_table(runs),
        "splits": _split_table(runs),
        "legend": _map_legend(runs),
        "summary": summary,
        "properties": properties,
    }

def comparison_parts(runs: list[dict], offsets: list[dict]) -> dict:
    """Prepare every generated block once for a report."""
    return _comparison_parts(runs, offsets)


def _markdown_table_to_html(markdown: str) -> str:
    """Turn one of this module's simple pipe tables into an HTML table."""
    lines = [line.strip() for line in markdown.splitlines() if line.strip()]
    if len(lines) < 2:
        return ""
    header = [cell.strip() for cell in lines[0].strip("|").split("|")]
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in lines[2:]
    ]
    out = ['<table class="data">', "<thead><tr>"]
    out.extend(f"<th>{escape(cell)}</th>" for cell in header)
    out.append("</tr></thead><tbody>")
    for row in rows:
        out.append(
            "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>"
        )
    out.append("</tbody></table>")
    return "\n".join(out)


def html_slug(title: str) -> str:
    """A URL-safe file stem for an HTML report."""
    ascii_title = (
        unicodedata.normalize("NFKD", title)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", ascii_title).strip("-").lower()
    return slug or "run-comparison"


def _page_css() -> str:
    """The package stylesheet, embedded so one HTML file stands alone."""
    try:
        return files("fitcompare").joinpath("static/comparison.css").read_text(
            encoding="utf-8"
        )
    except (OSError, ModuleNotFoundError):
        return ""


THEME_SCRIPT = """const themeButton = document.getElementById('theme-toggle');
const showTheme = () => {
  themeButton.textContent = document.body.classList.contains('theme-light')
    ? 'Dark'
    : 'Light';
};
themeButton.addEventListener('click', () => {
  const light = !document.body.classList.contains('theme-light');
  document.body.classList.toggle('theme-light', light);
  document.body.classList.toggle('theme-dark', !light);
  showTheme();
});
showTheme();"""


def build_markdown(title: str, runs: list[dict], offsets: list[dict]) -> str:
    """The comparison as one Markdown report, without vault frontmatter."""
    parts = _comparison_parts(runs, offsets)
    summary = "\n".join(f"> {line}" for line in parts["summary"])
    body = "\n\n".join(
        part
        for part in [
            f"# {title}\n\n{summary}",
            "## Comparison\n\n" + parts["comparison"],
            "## Combined chart\n\n"
            + parts["both_switch"]
            + "\n\n"
            + parts["both_chart"],
            "## Route\n\n"
            + parts["legend"]
            + "\n\n"
            + parts["map_html"],
            "## Charts\n\n"
            + parts["axis_switch"]
            + "\n\n"
            + parts["readout"]
            + "\n\n"
            + "\n\n".join(parts["chart_blocks"]),
            ("## Splits\n\n" + parts["splits"]) if parts["splits"] else "",
            "```dataviewjs\n" + COMPARE_SCRIPT + "\n```",
        ]
        if part
    )
    return body.rstrip() + "\n"


def build_html(
    title: str,
    runs: list[dict],
    offsets: list[dict],
    source_note: str | None = None,
) -> str:
    """The comparison as one standalone HTML page, dark by default."""
    parts = _comparison_parts(runs, offsets)
    summary = "".join(f"<p>{escape(line)}</p>" for line in parts["summary"])
    comparison = _markdown_table_to_html(parts["comparison"])
    splits = _markdown_table_to_html(parts["splits"]) if parts["splits"] else ""
    split_section = f"<h2>Splits</h2>\n{splits}" if splits else ""
    charts = "\n".join(parts["chart_blocks"])
    source = (
        f'<p class="meta">Source note: <code>{escape(str(source_note))}</code></p>'
        if source_note
        else ""
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>{_page_css()}</style>
</head>
<body class="theme-dark">
<main>
<div class="head">
  <div>
    <h1>{escape(title)}</h1>
    <p class="meta">Generated {datetime.date.today().isoformat()} · {len(runs)} runs</p>
    {source}
  </div>
  <button id="theme-toggle" class="theme-toggle" type="button">Light</button>
</div>
<div class="summary">{summary}</div>
<h2>Comparison</h2>
{comparison}
<h2>Combined chart</h2>
{parts["both_switch"]}
{parts["both_chart"]}
<h2>Route</h2>
<p>{escape(parts["legend"])}</p>
{parts["map_html"]}
<h2>Charts</h2>
{parts["axis_switch"]}
{parts["readout"]}
{charts}
{split_section}
</main>
<script>{THEME_SCRIPT}</script>
<script>{COMPARE_SCRIPT}</script>
</body>
</html>
"""
