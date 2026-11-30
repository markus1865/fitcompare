"""Chart primitives for fitcompare: axes, smoothing, SVG lines and map frames."""
from __future__ import annotations

import math
from collections import deque
from xml.sax.saxutils import escape

WIDTH = 1248

HEIGHT = 520

PAD_LEFT = 108

PAD_RIGHT = 108

PAD_TOP = 92

PAD_BOTTOM = 58

TARGET_POINTS = 500

MAX_X_TICKS = 40

SERIES = (
    {
        "key": "hr",
        "label": "Heart rate",
        "unit": "bpm",
        "slot": 1,
        "side": "left",
        "outboard": False,
        "invert": False,
    },
    {
        "key": "pace",
        "label": "Pace",
        "unit": "min/km",
        "slot": 2,
        "side": "right",
        "outboard": False,
        "invert": True,
    },
    {
        "key": "power",
        "label": "Power",
        "unit": "W",
        "slot": 3,
        "side": "left",
        "outboard": True,
        "invert": False,
    },
    {
        "key": "elevation",
        "label": "Elevation",
        "unit": "m",
        "slot": 4,
        "side": "right",
        "outboard": True,
        "invert": False,
    },
)

SMOOTH_S = {"hr": 5, "power": 5, "pace": 5, "speed": 5, "cadence": 5, "elevation": 5}

def _chart_head(distance_m: float | None, duration_s: float, series: tuple = SERIES) -> str:
    """The subtitle line: distance, then time, then the smoothing note."""
    parts = []
    if distance_m:
        parts.append(f"{distance_m / 1000.0:.1f} km")
    parts.append(_clock(duration_s))
    return " · ".join(parts + [_smooth_note(series)])

def _smooth_note(series: tuple = SERIES) -> str:
    """The subtitle fragment that names the windows, e.g. "moving average: 5 s …"."""
    return (
        f"moving average: {SMOOTH_S['hr']:g} s heart rate/power, "
        f"{SMOOTH_S[series[1]['key']]:g} s {series[1]['label'].lower()}/elevation"
    )

SERIES_COLOURS = {
    1: "#c2452d",
    2: "#1f6fb2",
    3: "#2f8f4e",
    4: "#c99700",
}

X_AXES = (
    {
        "key": "t",
        "label": "Time",
        "axis_label": "Elapsed time",
        "layer": "xt",
        "switch": "cx-t",
    },
    {
        "key": "distance",
        "label": "Distance",
        "axis_label": "Distance (km)",
        "layer": "xd",
        "switch": "cx-d",
    },
)

def _clock(seconds: float) -> str:
    total = int(round(seconds or 0))
    minutes, remainder = divmod(total, 60)
    if minutes >= 60:
        hours, minutes = divmod(minutes, 60)
        return f"{hours}:{minutes:02d}:{remainder:02d}"
    return f"{minutes}:{remainder:02d}"

def _pace_label(seconds: float) -> str:
    total = int(round(seconds or 0))
    return f"{total // 60}:{total % 60:02d}"

def rolling_mean(points: list[dict], key: str, window_s: float) -> None:
    """Moving average of ``key`` over ``window_s``, written to ``key_s``.

    Missing samples are skipped instead of dragging the line down, and a value
    that is older than the window is dropped instead of holding stale watts.
    """
    values = [point[key] for point in points]
    times = [point["t"] for point in points]
    window: deque = deque()
    total = 0.0
    for index, value in enumerate(values):
        limit = times[index] - window_s
        while window and window[0][0] < limit:
            total -= window.popleft()[1]
        if value is not None:
            window.append((times[index], value))
            total += value
        points[index][f"{key}_s"] = total / len(window) if window else None

def downsample(points: list[dict], keys: list[str]) -> list[dict]:
    """Average consecutive records into at most ``TARGET_POINTS`` buckets."""
    if len(points) <= TARGET_POINTS:
        return points
    step = math.ceil(len(points) / TARGET_POINTS)
    columns = ["t", "distance", *keys]
    out = []
    for start in range(0, len(points), step):
        chunk = points[start : start + step]
        bucket = {}
        for key in columns:
            values = [point[key] for point in chunk if point[key] is not None]
            bucket[key] = sum(values) / len(values) if values else None
        out.append(bucket)
    return out

def _nice_step(raw: float, candidates: tuple[float, ...] | None = None) -> float:
    if raw <= 0:
        return 1.0
    if candidates:
        for candidate in candidates:
            if candidate >= raw:
                return float(candidate)
        # Keep doubling instead of pinning the largest candidate: a stream with a
        # corrupt timestamp can span years, and a fixed step then asks for one
        # tick per millimetre and writes a megabyte of tick labels.
        step = float(candidates[-1])
        while step < raw:
            step *= 2
        return step
    magnitude = 10 ** math.floor(math.log10(raw))
    for multiple in (1, 2, 2.5, 5, 10):
        if raw <= multiple * magnitude:
            return multiple * magnitude
    return 10 * magnitude

INT_STEPS = (1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000)

def nice_axis(low: float, high: float, target: int = 5, *, key: str = "") -> tuple:
    """``(lo, hi, ticks)`` rounded to readable numbers that cover the data."""
    if high - low < 1e-6:
        low, high = low - 1, high + 1
    # pace steps that divide a minute read as 5:00 / 5:30 rather than 5:50
    candidates = (10, 15, 20, 30, 60, 90, 120) if key == "pace" else INT_STEPS
    step = _nice_step((high - low) / target, candidates)
    lo = math.floor(low / step) * step
    hi = math.ceil(high / step) * step
    count = int(round((hi - lo) / step)) or 1
    return lo, hi, [lo + index * step for index in range(count + 1)]

def _scale(lo: float, hi: float, top: float, bottom: float, invert: bool):
    span = (hi - lo) or 1.0

    def y(value: float) -> float:
        fraction = (value - lo) / span
        return top + fraction * (bottom - top) if invert else bottom - fraction * (bottom - top)

    return y

def _x_ticks(x_key: str, x_max: float) -> list[tuple[float, str]]:
    if x_key == "t":
        step = _nice_step(x_max / 7, (30, 60, 120, 300, 600, 900, 1200, 1800, 3600))
    else:
        step = _nice_step(x_max / 8, (100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000))
    if step <= 0:
        return [(0.0, "0")]
    ticks = []
    value = 0.0
    while value <= x_max + step * 0.001 and len(ticks) < MAX_X_TICKS:
        label = _clock(value) if x_key == "t" else f"{value / 1000:g}"
        ticks.append((value, label))
        value += step
    return ticks

def _values(points: list[dict], key: str) -> list[float]:
    return [point[key] for point in points if point.get(key) is not None]

def _percentile(ordered: list[float], fraction: float) -> float:
    if len(ordered) == 1:
        return ordered[0]
    position = fraction * (len(ordered) - 1)
    low = math.floor(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)

def robust_range(values: list[float]) -> tuple[float, float]:
    """Scale bounds that ignore the extreme 1 % on both ends, plus 5 % headroom.

    A pause at a traffic light turns into a one-minute pace of twelve and would
    otherwise squash the whole run into the top of the plot; the same few samples
    stretch a heart-rate axis down to standing-still values. The headroom keeps
    the near-misses inside the frame, and the plot clips whatever is left over.
    """
    if len(values) < 40:
        return min(values), max(values)
    ordered = sorted(values)
    low = _percentile(ordered, 0.01)
    high = _percentile(ordered, 0.99)
    if high - low < 1e-6:
        return ordered[0], ordered[-1]
    pad = (high - low) * 0.05
    return low - pad, high + pad

def axis_bounds(values: list[float]) -> tuple[float, float]:
    """Robust bounds, unless the trim would hide a noticeable part of the run.

    The check counts samples instead of comparing spans: one acceleration to
    46 km/h and a ten-second ramp from standstill can double the span of a ride
    without describing any of it, and a span test then keeps an axis twice as
    tall as the work it plots.
    """
    low, high = robust_range(values)
    data_low, data_high = min(values), max(values)
    if data_high - data_low <= 0:
        return low, high
    outside = sum(1 for value in values if value < low or value > high)
    if outside > len(values) * 0.10:
        return data_low, data_high
    return low, high

def _series_text(series: dict, value: float) -> str:
    if series["key"] == "pace":
        return _pace_label(value)
    return f"{value:.0f}"

def _polylines(
    points: list[dict],
    x_key: str,
    x_px,
    y,
    key: str,
    slot: int,
    prefix: str = "l",
    attrs: str = "",
) -> list[str]:
    """Broken line work: one polyline per run of samples without a gap."""
    out = []
    segment: list[str] = []
    for point in points:
        value = point.get(key)
        x_value = point.get(x_key)
        if value is None or x_value is None:
            if segment:
                out.append(
                    f'<polyline class="{prefix}{slot}" points="{" ".join(segment)}"{attrs}/>'
                )
                segment = []
            continue
        segment.append(f"{x_px(x_value):.0f},{y(value):.0f}")
    if segment:
        out.append(f'<polyline class="{prefix}{slot}" points="{" ".join(segment)}"{attrs}/>')
    return out

def _chart_points(points: list[dict], series: tuple = SERIES) -> list[dict]:
    prepared = [dict(point) for point in points]
    keys = [item["key"] for item in series]
    for key in keys:
        rolling_mean(prepared, key, SMOOTH_S[key])
    # lat/lon stay in the buckets so a hover step can place a dot on the route
    keep = [f"{key}_s" for key in keys] + ["lat", "lon"]
    return downsample(prepared, keep)

READOUT_Y = 74

MAP_MAX_HEIGHT = 620

POLYLINE_STYLE = 'fill="none" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"'

FONT = 'font-family="system-ui,sans-serif"'

MAP_CHUNK_M = 25.0

def _mercator(lat: float, lon: float) -> tuple[float, float]:
    """Normalised Web Mercator, the space the OSM tiles are cut in."""
    x = (lon + 180.0) / 360.0
    sin_lat = math.sin(math.radians(lat))
    y = 0.5 - math.log((1 + sin_lat) / (1 - sin_lat)) / (4 * math.pi)
    return x, y

def map_frame(
    tracks: list[list[dict]], width: float, max_height: float
) -> dict | None:
    """The frame every track in ``tracks`` fits inside: projection and tiles.

    One frame for several tracks keeps a comparison map honest: both routes are
    projected with the same scale and the same tiles, so an offset between them
    is the ground, not the layout. Returns ``None`` when no track has usable GPS.
    """
    located_tracks = [
        [
            point
            for point in points
            if point.get("lat") is not None and point.get("lon") is not None
        ]
        for points in tracks
    ]
    located_tracks = [track for track in located_tracks if len(track) >= 2]
    if not located_tracks:
        return None

    mercator = [
        _mercator(point["lat"], point["lon"])
        for track in located_tracks
        for point in track
    ]
    xs = [value[0] for value in mercator]
    ys = [value[1] for value in mercator]
    span_x = (max(xs) - min(xs)) or 1e-12
    span_y = (max(ys) - min(ys)) or 1e-12
    margin_x, margin_y = span_x * 0.06, span_y * 0.06
    x0, x1 = min(xs) - margin_x, max(xs) + margin_x
    y0, y1 = min(ys) - margin_y, max(ys) + margin_y
    span_x, span_y = x1 - x0, y1 - y0

    # The panel keeps the full plot width and only its height follows the track,
    # capped at ``max_height``. A tall track gets extra area on its narrow axis
    # instead of a narrower panel: the note scales the SVG to its own line width,
    # so a panel of a different aspect than the frame would crop the route.
    panel_width = width
    panel_height = min(max_height, panel_width * (span_y / span_x))
    aspect = panel_width / panel_height
    if span_x / span_y > aspect:
        span_y = span_x / aspect
    else:
        span_x = span_y * aspect
    centre_x, centre_y = (x0 + x1) / 2, (y0 + y1) / 2
    x0, x1 = centre_x - span_x / 2, centre_x + span_x / 2
    y0, y1 = centre_y - span_y / 2, centre_y + span_y / 2
    scale = panel_width / span_x  # panel pixels per normalised unit

    # the detailed layer covers the track; the count cap keeps a long run from
    # asking for hundreds of tiles at one zoom
    zoom = max(1, min(19, round(math.log2(max(1.0, scale / 256.0)))))
    while zoom > 1 and _tile_count(x0, x1, y0, y1, zoom) > 60:
        zoom -= 1

    def project(lat: float, lon: float) -> tuple[float, float]:
        x, y = _mercator(lat, lon)
        return ((x - x0) * scale, (y - y0) * scale)

    def tile_layer(layer_zoom: int, bx0: float, bx1: float, by0: float, by1: float):
        step = 1.0 / (2 ** layer_zoom)
        size = step * scale
        out = []
        for tx in range(math.floor(bx0 / step), math.floor(bx1 / step) + 1):
            for ty in range(math.floor(by0 / step), math.floor(by1 / step) + 1):
                out.append(
                    ((tx * step - x0) * scale, (ty * step - y0) * scale, size, layer_zoom, tx, ty)
                )
        return out

    # Zooming out past the route would show nothing, so a coarser layer covers
    # twice the extent around it; the detailed layer is drawn on top.
    ring = 0.5
    wide = tile_layer(
        max(1, zoom - 1),
        x0 - span_x * ring,
        x1 + span_x * ring,
        y0 - span_y * ring,
        y1 + span_y * ring,
    )
    tiles = wide + tile_layer(zoom, x0, x1, y0, y1)
    return {
        "project": project,
        "tiles": tiles,
        "width": panel_width,
        "height": panel_height,
    }

def _tile_count(x0: float, x1: float, y0: float, y1: float, zoom: int) -> int:
    step = 1.0 / (2 ** zoom)
    return (math.floor(x1 / step) - math.floor(x0 / step) + 1) * (
        math.floor(y1 / step) - math.floor(y0 / step) + 1
    )

def _orientation_layers(
    points: list[dict],
    axis: dict,
    axes_by_series: list[tuple],
    x_max: float,
    chart_id: str,
    default: bool,
    height: int = HEIGHT,
) -> str:
    """Ticks, lines and hover targets for one x axis, wrapped in one layer."""
    plot_left, plot_right = PAD_LEFT, WIDTH - PAD_RIGHT
    plot_top, plot_bottom = PAD_TOP, HEIGHT - PAD_BOTTOM
    width_px = plot_right - plot_left
    height_px = plot_bottom - plot_top
    x_key = axis["key"]

    def x_px(value: float) -> float:
        return plot_left + (value / x_max) * width_px

    parts = []
    for value, label in _x_ticks(x_key, x_max):
        x = x_px(value)
        # one group per tick so the range slider can move the gridline and its
        # label together and drop the pair when it falls outside the window
        parts.append(
            '<g class="tk">'
            f'<line x1="{x:.1f}" y1="{plot_top}" x2="{x:.1f}" y2="{plot_bottom}" '
            'stroke="currentColor" stroke-opacity=".16"/>'
            f'<text x="{x:.1f}" y="{plot_bottom + 22}" font-size="14" '
            f'text-anchor="middle">{label}</text>'
            "</g>"
        )
    parts.append(
        f'<text x="{plot_left + width_px / 2:.1f}" y="{HEIGHT - 14}" font-size="13" '
        f'opacity=".8" text-anchor="middle">{escape(axis["axis_label"])}</text>'
    )

    lines = []
    for item, y in axes_by_series:
        colour = SERIES_COLOURS[item["slot"]]
        lines.extend(
            _polylines(
                points,
                x_key,
                x_px,
                y,
                f"{item['key']}_s",
                item["slot"],
                "s",
                f' {POLYLINE_STYLE} stroke="{colour}"',
            )
        )
    parts.append(f'<g clip-path="url(#{chart_id}-clip)">')
    parts.extend(lines)
    parts.append("</g>")

    # One cursor for the whole layer. The script moves it and writes the readout
    # from `data-samples`, so the hover follows the window the slider picked
    # instead of stepping through 64 fixed slices of the whole run. Without the
    # script nothing is revealed: the plot still draws, it just has no cursor.
    parts.append(
        f'<g class="hz" visibility="hidden">'
        f'<line class="hc" x1="{plot_left}" y1="{plot_top}" x2="{plot_left}" '
        f'y2="{plot_bottom}" stroke="currentColor" stroke-opacity=".8" '
        f'stroke-width="1" stroke-dasharray="3 2"/>'
        f'<text class="ht" x="{plot_left}" y="{READOUT_Y}" font-size="14"></text>'
        "</g>"
    )

    hidden = "" if default else ' visibility="hidden"'
    return f'<g class="{axis["layer"]}"{hidden}>' + "\n".join(parts) + "</g>"

def _hover_columns(series: tuple = SERIES) -> str:
    """How the hover rows are laid out: series key and its CSS slot, in order."""
    return ",".join(f"{item['key']}:{item['slot']}" for item in series)

def _samples(points: list[dict], series: tuple = SERIES) -> str:
    """One row per plotted sample: time, distance, then each series' value.

    The script needs the numbers, not just the drawn coordinates, to write a
    readout anywhere inside the window: the polylines carry pixels only. A
    missing value is an empty cell, so a run without watts keeps its columns.
    """
    rows = []
    for point in points:
        cells = [f"{point.get('t') or 0:.0f}", f"{point.get('distance') or 0:.0f}"]
        for item in series:
            value = point.get(f"{item['key']}_s")
            cells.append("" if value is None else f"{value:.0f}")
        rows.append(",".join(cells))
    return ";".join(rows)
