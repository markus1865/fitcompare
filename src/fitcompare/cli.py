"""Command line for the standalone fitcompare product."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import (
    build_html,
    build_markdown,
    course_distance_points,
    course_matches,
    course_offset,
    course_summary,
    html_slug,
    load_run,
)


def _report_path(value: Path, title: str, suffix: str) -> Path:
    path = value.expanduser()
    if path.is_dir() or str(value).endswith(("/", "\\")):
        return path / f"{html_slug(title)}{suffix}"
    if path.suffix.lower() != suffix:
        return path.with_name(path.name + suffix)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fitcompare",
        description="Compare two or three runs on the same course from FIT files",
    )
    parser.add_argument("runs", nargs="+", metavar="FIT", help="two or three FIT files")
    parser.add_argument("--html", type=Path, help="write a standalone HTML page")
    parser.add_argument("--markdown", type=Path, help="write a Markdown report")
    parser.add_argument("--title", help="report title")
    args = parser.parse_args(argv)
    if len(args.runs) not in (2, 3):
        parser.error("give two or three FIT files")

    runs = []
    for name in args.runs:
        try:
            runs.append(load_run(name))
        except (OSError, ValueError, RuntimeError) as error:
            print(f"[fitcompare] {name}: {error}", file=sys.stderr)
            return 1

    points = [course_distance_points(run["points"]) for run in runs]
    offsets = []
    for first in range(len(points)):
        for second in range(first + 1, len(points)):
            offset = course_offset(points[first], points[second])
            offsets.append(offset)
            if not course_matches(offset):
                print(
                    f"[fitcompare] {runs[first]['short']} and "
                    f"{runs[second]['short']} do not follow the same course: "
                    f"{course_summary([offset])}",
                    file=sys.stderr,
                )
                return 1

    title = args.title or (
        "Run comparison — " + " vs ".join(run["short"] for run in runs)
    )
    markdown_path = None
    if args.markdown is not None:
        markdown_path = _report_path(args.markdown, title, ".md")
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_path.write_text(
            build_markdown(title, runs, offsets), encoding="utf-8"
        )
        print(f"[fitcompare] markdown: {markdown_path}")
    if args.html is not None:
        html_path = _report_path(args.html, title, ".html")
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(
            build_html(
                title,
                runs,
                offsets,
                source_note=str(markdown_path) if markdown_path else None,
            ),
            encoding="utf-8",
        )
        print(f"[fitcompare] html: {html_path}")
    if args.html is None and args.markdown is None:
        print(build_markdown(title, runs, offsets))
    print(f"[fitcompare] course: {course_summary(offsets)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
