"""Build the example report and its screenshots from the two FIT files.

Run this script from any directory:

    python examples/make_examples.py

The report needs no network. The screenshots also need Chromium, ImageMagick,
and the local OSM tile proxy on http://127.0.0.1:8765. The script skips a
screenshot when a tool is missing.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fitcompare import (  # noqa: E402
    build_html,
    course_distance_points,
    course_matches,
    course_offset,
    load_run,
)

TITLE = "Run comparison — 2025-09-13 vs 2026-09-12"
FILES = (
    ROOT / "examples" / "2025-09-13_20373014192.fit",
    ROOT / "examples" / "2026-09-12_24334158539.fit",
)
DOCS = ROOT / "docs"
PAGE = DOCS / "example-report.html"
TEMP_PAGE = DOCS / "example-report-temp.html"
DARK_PAGE = DOCS / "example-report-cursor.html"

DARK_PNG = DOCS / "example-dark.png"
DARK_JPG = DOCS / "example-dark.jpg"
LIGHT_PNG = DOCS / "example-light.png"
LIGHT_JPG = DOCS / "example-light.jpg"

HIDE_BEFORE_SPLITS = """
<script>
const main = document.querySelector('main');
const nodes = [...main.children];
const at = nodes.findIndex((node) => node.id === 'splits');
nodes.slice(0, at).forEach((node) => { node.style.display = 'none'; });
</script>
</body>"""

SHOW_CURSOR = """
<script>
setTimeout(() => {
  const chart = document.querySelector('.rc-cmp-both');
  const svg = chart.querySelector('svg');
  const box = svg.getBoundingClientRect();
  const view = svg.viewBox.baseVal;
  const clip = chart.querySelector('clipPath rect');
  const left = Number(clip.getAttribute('x'));
  const top = Number(clip.getAttribute('y'));
  const across = Number(clip.getAttribute('width'));
  const down = Number(clip.getAttribute('height'));
  const x = box.left + box.width * ((left + across * 0.5) / view.width);
  const y = box.top + box.height * ((top + down * 0.5) / view.height);
  svg.dispatchEvent(new PointerEvent('pointermove', {
    clientX: x, clientY: y, bubbles: true
  }));
}, 400);
</script>
</body>"""


def build_report() -> None:
    runs = [load_run(path) for path in FILES]
    points = [course_distance_points(run["points"]) for run in runs]
    offsets = [course_offset(points[0], points[1])]
    if not course_matches(offsets[0]):
        raise SystemExit("the example runs do not follow the same course")
    PAGE.write_text(build_html(TITLE, runs, offsets), encoding="utf-8")
    print(f"report: {PAGE}")


def light_page() -> None:
    html = PAGE.read_text(encoding="utf-8")
    html = html.replace('class="theme-dark"', 'class="theme-light"')
    html = html.replace("<h2>Splits</h2>", '<h2 id="splits">Splits</h2>')
    html = html.replace("</body>", HIDE_BEFORE_SPLITS, 1)
    TEMP_PAGE.write_text(html, encoding="utf-8")


def cursor_page() -> None:
    html = PAGE.read_text(encoding="utf-8")
    html = html.replace("</body>", SHOW_CURSOR, 1)
    DARK_PAGE.write_text(html, encoding="utf-8")


def take_screenshot(page: Path, output: Path, width: int, height: int) -> bool:
    chromium = shutil.which("chromium") or shutil.which("google-chrome")
    if chromium is None:
        return False
    subprocess.run(
        [
            chromium,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--hide-scrollbars",
            "--virtual-time-budget=3000",
            f"--window-size={width},{height}",
            f"--screenshot={output}",
            page.as_uri(),
        ],
        check=True,
        capture_output=True,
    )
    return True


def crop_to_jpg(source: Path, output: Path, height: int) -> bool:
    convert = shutil.which("convert") or shutil.which("magick")
    if convert is None:
        return False
    subprocess.run(
        [
            convert,
            str(source),
            "-crop",
            f"1440x{height}+0+0",
            "+repage",
            "-quality",
            "90",
            str(output),
        ],
        check=True,
    )
    return True


def build_screenshots() -> None:
    cursor_page()
    if not take_screenshot(DARK_PAGE, DARK_PNG, 1440, 3100):
        print("screenshots: skipped, no Chromium")
        return
    if not crop_to_jpg(DARK_PNG, DARK_JPG, 2170):
        print("screenshots: skipped, no ImageMagick")
        return
    light_page()
    take_screenshot(TEMP_PAGE, LIGHT_PNG, 1440, 1000)
    crop_to_jpg(LIGHT_PNG, LIGHT_JPG, 480)
    for path in (DARK_PNG, LIGHT_PNG, TEMP_PAGE, DARK_PAGE):
        path.unlink(missing_ok=True)
    print(f"screenshots: {DARK_JPG}, {LIGHT_JPG}")


def main() -> None:
    build_report()
    build_screenshots()


if __name__ == "__main__":
    main()
