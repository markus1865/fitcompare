"""Shared run samples for the automatic tests."""


def straight_track(offset_lat: float = 0.0) -> list[dict]:
    points = []
    for index in range(101):
        covered = index * 10.0
        points.append(
            {
                "lat": 48.0 + offset_lat + covered / 1000.0 * 0.001,
                "lon": 8.0 + covered / 1000.0 * 0.01,
                "distance": covered,
                "t": float(index * 3),
                "hr": 150.0,
                "pace": 300.0,
                "power": 300.0,
                "elevation": 400.0,
            }
        )
    return points


def make_run(activity_id: str, short: str, offset_lat: float = 0.0) -> dict:
    return {
        "activity": {
            "activity_id": activity_id,
            "filename": f"{activity_id}.fit",
            "total_distance_m": 1000.0,
            "total_timer_time_s": 300.0,
            "avg_heart_rate": 150.0,
            "max_heart_rate": 170.0,
            "total_ascent_m": 10.0,
        },
        "points": straight_track(offset_lat),
        "label": f"{short} run",
        "short": short,
    }
