"""Regression checks for forecasts on incomplete and irregular sensor history."""

import unittest

import pandas as pd

from service import analyze_history, generate_demo_history, AnalysisServer

NOW = pd.Timestamp("2026-12-12T08:00:00Z")


def feeds(values, end=NOW, step_minutes=1):
    times = pd.date_range(end=end, periods=len(values), freq=pd.Timedelta(minutes=step_minutes))
    return [
        {"created_at": at.isoformat(), "field3": str(value)}
        for at, value in zip(times, values)
    ]


class ForecastTests(unittest.TestCase):
    def test_increasing_fill_predicts_from_the_latest_measurement(self):
        result = analyze_history(feeds(range(10, 40)), now=NOW)
        self.assertEqual(result["forecast"]["status"], "ready")
        self.assertAlmostEqual(result["forecast"]["rate_points_per_hour"], 60)
        self.assertAlmostEqual(result["forecast"]["minutes_until_full"], 61)
        self.assertAlmostEqual(result["model"]["holdout_mae_points"], 0)

    def test_constant_fill_has_no_full_time(self):
        result = analyze_history(feeds([40] * 30), now=NOW)
        self.assertEqual(result["forecast"]["status"], "flat_or_decreasing")
        self.assertIsNone(result["forecast"]["full_at"])

    def test_short_span_does_not_forecast(self):
        result = analyze_history(feeds([10, 11, 12, 13, 14]), now=NOW)
        self.assertEqual(result["forecast"]["status"], "insufficient_data")

    def test_old_records_do_not_become_current_forecasts(self):
        result = analyze_history(feeds(range(10, 40), end=NOW - pd.Timedelta(minutes=4)), now=NOW)
        self.assertEqual(result["forecast"]["status"], "stale_data")
        self.assertIsNone(result["forecast"]["full_at"])

    def test_old_full_measurement_is_stale(self):
        result = analyze_history(feeds([100] * 30, end=NOW - pd.Timedelta(minutes=4)), now=NOW)
        self.assertEqual(result["forecast"]["status"], "stale_data")

    def test_already_full(self):
        result = analyze_history(feeds([100] * 30), now=NOW)
        self.assertEqual(result["forecast"]["status"], "already_full")
        self.assertEqual(result["forecast"]["minutes_until_full"], 0)

    def test_reset_uses_only_the_new_filling_cycle(self):
        result = analyze_history(feeds(list(range(40, 70)) + list(range(10, 20))), now=NOW)
        self.assertEqual(result["possible_emptying"]["count"], 1)
        self.assertEqual(result["model"]["training_samples"], 10)
        self.assertEqual(result["forecast"]["status"], "ready")
        self.assertAlmostEqual(result["forecast"]["minutes_until_full"], 81)

    def test_invalid_future_and_duplicate_records_are_removed(self):
        data = feeds(range(10, 40))
        data += [
            {"created_at": "not-a-time", "field3": "50"},
            {"created_at": NOW.isoformat(), "field3": "-1"},
            {"created_at": NOW.isoformat(), "field3": "NaN"},
            {"created_at": NOW.isoformat(), "field3": True},
            {"created_at": (NOW + pd.Timedelta(minutes=1)).isoformat(), "field3": "55"},
            {"created_at": NOW.isoformat(), "field3": "39"},
        ]
        result = analyze_history(data, now=NOW)
        self.assertEqual(result["quality"]["valid"], 30)
        self.assertEqual(result["quality"]["invalid"], 4)
        self.assertEqual(result["quality"]["outside_window"], 1)
        self.assertEqual(result["quality"]["duplicates"], 1)

    def test_spike_is_an_anomaly_candidate(self):
        values = [10 + i * 0.2 for i in range(80)]
        values[70] = 70
        result = analyze_history(feeds(values), now=NOW)
        self.assertEqual(result["anomalies"]["status"], "ready")
        self.assertGreaterEqual(result["anomalies"]["count"], 1)

    def test_empty_history(self):
        result = analyze_history([], now=NOW)
        self.assertEqual(result["forecast"]["status"], "insufficient_data")
        self.assertIsNone(result["latest"])

    def test_decreasing_history(self):
        result = analyze_history(feeds(range(60, 30, -1)), now=NOW)
        self.assertEqual(result["forecast"]["status"], "flat_or_decreasing")

    def test_weak_trend_is_not_presented_as_a_prediction(self):
        values = [40 + 0.1 * i + 4 * (-1) ** i for i in range(40)]
        result = analyze_history(feeds(values), now=NOW)
        self.assertEqual(result["forecast"]["status"], "unreliable")
        self.assertIsNone(result["forecast"]["full_at"])


    def test_stable_plateau_is_not_an_anomaly_from_median_lag(self):
        values = [0] * 26 + [21, 21, 31, 31]
        result = analyze_history(feeds(values), now=NOW)
        last_at = result["latest"]["at"]
        self.assertFalse(any(row["at"] == last_at for row in result["anomalies"]["recent"]))

    def test_latest_anomaly_keeps_model_diagnostics_but_withholds_full_time(self):
        values = [10 + i * 0.2 for i in range(40)] + [80]
        result = analyze_history(feeds(values), now=NOW)
        self.assertEqual(result["forecast"]["status"], "unreliable")
        self.assertIsNotNone(result["forecast"]["rate_points_per_hour"])
        self.assertIn("r2_fit", result["model"])
        self.assertIsNotNone(result["model"]["holdout_mae_points"])
        self.assertIsNone(result["forecast"]["full_at"])



    def test_increasing_demo_forecasts_full_in_40_minutes(self):
        result = analyze_history(generate_demo_history("increasing", now=NOW), now=NOW)
        self.assertEqual(result["quality"]["valid"], 41)
        self.assertEqual(result["forecast"]["status"], "ready")
        self.assertEqual(result["latest"]["fill_percent"], 60)
        self.assertAlmostEqual(result["forecast"]["minutes_until_full"], 40)
        self.assertEqual(result["anomalies"]["count"], 0)

    def test_flat_demo_does_not_claim_a_full_time(self):
        result = analyze_history(generate_demo_history("flat", now=NOW), now=NOW)
        self.assertEqual(result["forecast"]["status"], "flat_or_decreasing")
        self.assertIsNone(result["forecast"]["full_at"])

    def test_anomaly_demo_has_detectable_spike(self):
        result = analyze_history(generate_demo_history("anomaly", now=NOW), now=NOW)
        self.assertGreater(result["anomalies"]["count"], 0)
        self.assertTrue(any(row["fill_percent"] == 85 for row in result["anomalies"]["recent"]))

    def test_demo_server_labels_data_and_avoids_cloud(self):
        from unittest.mock import patch
        server = AnalysisServer(("127.0.0.1", 0), "", "", demo_scenario="increasing")
        try:
            with patch("service.fetch_history", side_effect=AssertionError("Unexpected cloud call")):
                result = server.analyze(24)
            self.assertEqual(result["source"], "demo")
            self.assertEqual(result["demo_scenario"], "increasing")
        finally:
            server.server_close()


if __name__ == "__main__":
    unittest.main()
