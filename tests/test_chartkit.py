"""Automatic tests for the chart primitives."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fitcompare import chartkit


def series(values: list[float | None]) -> list[dict]:
    return [{"t": float(index), "value": value} for index, value in enumerate(values)]


class SmoothingTest(unittest.TestCase):
    def test_the_moving_average_softens_a_spike(self):
        points = series([100.0, 100.0, 100.0, 200.0, 100.0, 100.0])

        chartkit.rolling_mean(points, "value", 2.0)

        self.assertLess(points[3]["value_s"], 150.0)
        self.assertAlmostEqual(points[5]["value_s"], 400.0 / 3.0)

    def test_missing_samples_do_not_drag_the_average_down(self):
        points = series([100.0, None, 100.0])

        chartkit.rolling_mean(points, "value", 10.0)

        self.assertEqual(points[1]["value_s"], 100.0)


class AxisTest(unittest.TestCase):
    def test_the_axis_covers_the_data_on_readable_steps(self):
        low, high, ticks = chartkit.nice_axis(143.0, 187.0)

        self.assertLessEqual(low, 143.0)
        self.assertGreaterEqual(high, 187.0)
        self.assertEqual(ticks[0], low)
        self.assertEqual(ticks[-1], high)
        self.assertGreaterEqual(len(ticks), 3)

    def test_downsampling_keeps_the_start_and_the_end_of_the_stream(self):
        points = [
            {"t": float(index), "distance": float(index), "value": float(index)}
            for index in range(2000)
        ]

        reduced = chartkit.downsample(points, ["value"])

        self.assertLessEqual(len(reduced), chartkit.TARGET_POINTS)
        self.assertLess(reduced[0]["t"], 5.0)
        self.assertGreater(reduced[-1]["t"], 1990.0)


if __name__ == "__main__":
    unittest.main()
