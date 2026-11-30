"""fitcompare: compare two or three runs that follow the same course."""

from .compare import (
    COMPARE_SCRIPT,
    COURSE_END_LIMIT_M,
    COURSE_MEDIAN_LIMIT_M,
    COURSE_P90_LIMIT_M,
    COURSE_P95_LIMIT_M,
    RUN_KEYS,
    TILE_SERVER,
    activity_metrics,
    build_html,
    build_markdown,
    comparison_parts,
    course_distance_points,
    course_matches,
    course_offset,
    course_summary,
    html_slug,
    worst_offset,
)
from .fit import load_run

__all__ = [
    "COMPARE_SCRIPT",
    "COURSE_END_LIMIT_M",
    "COURSE_MEDIAN_LIMIT_M",
    "COURSE_P90_LIMIT_M",
    "COURSE_P95_LIMIT_M",
    "RUN_KEYS",
    "TILE_SERVER",
    "activity_metrics",
    "build_html",
    "build_markdown",
    "comparison_parts",
    "course_distance_points",
    "course_matches",
    "course_offset",
    "course_summary",
    "html_slug",
    "load_run",
    "worst_offset",
]

__version__ = "0.1.0"
