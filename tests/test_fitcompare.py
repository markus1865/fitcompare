import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fitcompare import (
    activity_metrics,
    build_html,
    build_markdown,
    course_distance_points,
    course_matches,
    course_offset,
    course_summary,
    load_run,
    worst_offset,
)
from support import make_run, straight_track
from fitcompare.compare import _combined_plot_top


class CourseTest(unittest.TestCase):
    def test_the_same_line_matches(self):
        first = course_distance_points(straight_track())
        second = course_distance_points(straight_track(0.00005))

        offset = course_offset(first, second)

        self.assertTrue(course_matches(offset))
        self.assertLess(offset["median_m"], 10.0)

    def test_a_track_that_turns_away_does_not_match(self):
        first = course_distance_points(straight_track())
        second = course_distance_points(straight_track(0.002))

        offset = course_offset(first, second)

        self.assertFalse(course_matches(offset))
        self.assertIn("median", course_summary([offset]))

    def test_gps_distance_replaces_the_recorded_distance(self):
        points = [
            {**straight_track()[0], "distance": 0.0},
            {**straight_track()[0], "lat": 48.000009, "distance": 100.0},
        ]

        distances = course_distance_points(points)

        self.assertAlmostEqual(distances[1]["distance"], 1.0, delta=0.2)
        self.assertEqual(points[1]["distance"], 100.0)

    def test_one_located_point_is_rejected(self):
        one_point = straight_track()[:1]

        with self.assertRaises(ValueError):
            course_offset(one_point, straight_track())


class MetricsTest(unittest.TestCase):
    def test_the_stream_time_fills_a_missing_duration(self):
        activity = {"total_distance_m": 1000.0, "total_timer_time_s": 0.0}
        points = [{"t": 0.0, "power": 200.0}, {"t": 300.0, "power": 240.0}]

        metrics = activity_metrics(activity, points)

        self.assertEqual(metrics["duration_s"], 300.0)
        self.assertAlmostEqual(metrics["pace_s_km"], 300.0)
        self.assertAlmostEqual(metrics["avg_power_w"], 220.0)


class ReportTest(unittest.TestCase):
    def runs(self):
        runs = [
            make_run("one", "2025-02-01"),
            make_run("two", "2025-03-02", 0.00003),
            make_run("three", "2025-04-03", 0.00006),
        ]
        points = [course_distance_points(item["points"]) for item in runs]
        offsets = [
            course_offset(points[0], points[1]),
            course_offset(points[0], points[2]),
            course_offset(points[1], points[2]),
        ]
        return runs, offsets

    def test_the_html_page_is_dark_by_default_and_has_a_light_switch(self):
        runs, offsets = self.runs()

        page = build_html("Three runs", runs, offsets)

        self.assertIn('class="theme-dark"', page)
        self.assertIn('id="theme-toggle"', page)
        self.assertIn("theme-light", page)
        self.assertIn("--page-bg: #16181d", page)
        self.assertIn("--page-bg: #ffffff", page)
        self.assertIn("color-scheme: dark", page)
        self.assertIn('<table class="data">', page)
        self.assertEqual(page.count('<div class="rc rc-cmp-chart"'), 3)
        self.assertIn('class="rc rc-cmp-both"', page)
        self.assertIn("data-samples-a=", page)
        self.assertIn("data-samples-b=", page)
        self.assertIn("writeBothText(cursor.querySelector('.ht')", page)
        self.assertIn("const SCRIPT_VERSION", page)

    def test_the_combined_chart_reserves_a_header_and_one_line_per_run(self):
        self.assertEqual(_combined_plot_top(3), 127)
        self.assertEqual(_combined_plot_top(4), 146)

    def test_the_html_page_escapes_the_title(self):
        runs, offsets = self.runs()

        page = build_html('<b>Two</b> & runs', runs, offsets)

        self.assertNotIn("<b>Two</b>", page)
        self.assertIn("&lt;b&gt;Two&lt;/b&gt; &amp; runs", page)

    def test_two_runs_show_a_difference_column(self):
        runs = [make_run("one", "2025-02-01"), make_run("two", "2025-03-02")]
        points = [course_distance_points(item["points"]) for item in runs]
        offsets = [course_offset(points[0], points[1])]

        report = build_markdown("Two runs", runs, offsets)

        self.assertIn("Difference", report)
        self.assertNotIn("Spread", report)

    def test_the_markdown_report_has_the_chart_and_map_sections(self):
        runs, offsets = self.runs()

        report = build_markdown("Three runs", runs, offsets)

        self.assertIn("# Three runs", report)
        self.assertIn("## Comparison", report)
        self.assertIn("## Combined chart", report)
        self.assertIn("## Route", report)
        self.assertIn("## Charts", report)
        self.assertIn("## Splits", report)
        self.assertIn("```dataviewjs", report)
        self.assertIn("Spread", report)

    def test_the_worst_pair_leads_the_summary(self):
        runs, offsets = self.runs()

        worst = worst_offset(offsets)

        self.assertIs(worst, offsets[1])


class FakeMessage:
    def __init__(self, name, values):
        self.name = name
        self._values = values

    def get_values(self):
        return self._values


class FakeFitFile:
    messages = []

    def __init__(self, path):
        self.path = path

    def get_messages(self):
        yield from self.messages


class FitLoaderTest(unittest.TestCase):
    def setUp(self):
        import fitcompare.fit as fit_module

        self.module = fit_module
        self.old = fit_module.fitparse.FitFile
        fit_module.fitparse.FitFile = FakeFitFile

    def tearDown(self):
        self.module.fitparse.FitFile = self.old

    def test_load_run_reads_points_power_and_local_time(self):
        start = datetime.datetime(2025, 2, 26, 8, 1, 48)
        local = datetime.datetime(2025, 2, 26, 9, 1, 48)
        FakeFitFile.messages = [
            FakeMessage("activity", {"local_timestamp": local}),
            FakeMessage(
                "session",
                {
                    "start_time": start,
                    "total_distance": 1000.0,
                    "total_timer_time": 300.0,
                    "avg_heart_rate": 150,
                    "max_heart_rate": 170,
                    "total_ascent": 10,
                },
            ),
            FakeMessage(
                "record",
                {
                    "timestamp": start,
                    "distance": 1.0,
                    "position_lat": 580859702,
                    "position_long": 107342293,
                    "enhanced_speed": 3.0,
                    "heart_rate": 120,
                    "Power": 250,
                    "enhanced_altitude": 438.0,
                },
            ),
            FakeMessage(
                "record",
                {
                    "timestamp": start + datetime.timedelta(seconds=10),
                    "distance": 31.0,
                    "position_lat": 580859802,
                    "position_long": 107342393,
                    "enhanced_speed": 3.0,
                    "heart_rate": 130,
                    "Power": 260,
                    "enhanced_altitude": 439.0,
                },
            ),
        ]

        run = load_run("2025-02-26_18379943391.fit")

        self.assertEqual(run["short"], "2025-02-26")
        self.assertEqual(run["label"], "2025-02-26 0901 run")
        self.assertEqual(len(run["points"]), 2)
        self.assertEqual(run["points"][1]["power"], 260)
        self.assertAlmostEqual(run["points"][0]["lat"], 48.687, places=2)
        self.assertAlmostEqual(run["activity"]["total_distance_m"], 1000.0)


if __name__ == "__main__":
    unittest.main()
