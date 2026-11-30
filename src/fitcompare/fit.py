"""Read the two or three runs directly from FIT files."""
from __future__ import annotations

from pathlib import Path

import fitparse


def _degrees(value):
    """FIT position values are semicircles."""
    if value is None:
        return None
    return value * (180.0 / 2**31)


def _first(values: dict, *names):
    for name in names:
        value = values.get(name)
        if value is not None:
            return value
    return None


def _fill_pace(points: list[dict]) -> None:
    """Fill a missing pace stream from distance and time."""
    anchor = None
    for point in points:
        if point.get("distance") is None:
            anchor = None
            continue
        if anchor is None:
            anchor = point
            continue
        elapsed = point["t"] - anchor["t"]
        covered = point["distance"] - anchor["distance"]
        if elapsed <= 0 or covered <= 0:
            continue
        speed = covered / elapsed
        point["pace"] = 1000.0 / speed if speed >= 0.8 else None
        anchor = point


def load_run(path: str | Path) -> dict:
    """One run dict with points and summary values, ready for a comparison."""
    path = Path(path)
    fit = fitparse.FitFile(str(path))
    records = []
    activity = {}
    session = {}
    for message in fit.get_messages():
        values = message.get_values()
        if message.name == "activity":
            activity = values
        elif message.name == "session" and not session:
            session = values
        elif message.name == "record":
            records.append(values)

    start_utc = session.get("start_time") or next(
        (
            record.get("timestamp")
            for record in records
            if record.get("timestamp") is not None
        ),
        None,
    )
    start_local = activity.get("local_timestamp") or start_utc
    if start_utc is None or start_local is None:
        raise ValueError(f"{path.name} has no start time")

    points = []
    for values in records:
        timestamp = values.get("timestamp")
        if timestamp is None:
            continue
        elapsed = (timestamp - start_utc).total_seconds()
        if elapsed < 0:
            continue
        speed = _first(values, "enhanced_speed", "speed")
        points.append(
            {
                "t": elapsed,
                "distance": values.get("distance"),
                "lat": _degrees(values.get("position_lat")),
                "lon": _degrees(values.get("position_long")),
                "hr": values.get("heart_rate"),
                "pace": (
                    1000.0 / speed
                    if speed is not None and speed >= 0.8
                    else None
                ),
                "power": _first(values, "power", "Power"),
                "elevation": _first(
                    values, "enhanced_altitude", "altitude"
                ),
            }
        )
    points.sort(key=lambda point: point["t"])
    if not any(point["pace"] is not None for point in points):
        _fill_pace(points)

    distance = (
        session.get("total_distance")
        or (points[-1]["distance"] if points else None)
        or 0.0
    )
    duration = (
        session.get("total_timer_time")
        or session.get("total_elapsed_time")
        or (points[-1]["t"] if points else 0.0)
    )
    date = start_local.date().isoformat()
    clock = start_local.strftime("%H%M")
    activity_summary = {
        "activity_id": path.stem,
        "filename": path.name,
        "total_distance_m": distance,
        "total_timer_time_s": duration,
        "avg_heart_rate": session.get("avg_heart_rate"),
        "max_heart_rate": session.get("max_heart_rate"),
        "total_ascent_m": session.get("total_ascent"),
    }
    return {
        "activity": activity_summary,
        "points": points,
        "label": f"{date} {clock} run",
        "short": date,
    }
