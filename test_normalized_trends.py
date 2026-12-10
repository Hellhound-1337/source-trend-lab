import json
from fractions import Fraction
from pathlib import Path
import subprocess
import sys
import unittest
from normalized_trends import analyze

HERE = Path(__file__).resolve().parent


class NormalizedTrends(unittest.TestCase):
    def run_cli(self, *args):
        p = subprocess.run([sys.executable, "-B", "normalized_trends.py", *args], cwd=HERE,
                           capture_output=True, text=True, check=True)
        return json.loads(p.stdout)

    def test_actual_federal_register_rule_math(self):
        r = self.run_cli("--baseline-window", "jan-2024", "--comparison-window", "jan-2025", "--series", "rule")
        a, b = r["baseline"], r["comparison"]
        self.assertEqual((a["items"], a["all_series_items"], b["items"], b["all_series_items"]), (65,499,62,609))
        self.assertEqual(a["items_per_known_calendar_day"], {"numerator":65,"denominator":7,"exact":"65/7"})
        self.assertEqual(b["items_per_known_calendar_day"]["exact"], "62/7")
        k = r["changes_comparison_minus_baseline"]
        self.assertEqual(k["items_per_known_calendar_day_exact"], "-3/7")
        self.assertEqual(Fraction(k["share_percentage_points_exact"]), Fraction(100*(62*499-65*609),609*499))
        self.assertTrue(r["comparison_gate"]["shares_comparable"])
        self.assertEqual(r["provenance"]["snapshot_sha256"], "50296376608c47c172654e756caaffb90fe65650a0aeb27a9fa0755a9b4a1d35")

    def test_actual_official_weekend_missing_and_zero(self):
        for series in ("all", "rule"):
            r = self.run_cli("--baseline-window","weekend-2025","--comparison-window","jan-2025","--series",series)
            self.assertFalse(r["comparison_gate"]["rates_comparable"])
            a = r["baseline"]
            self.assertIsNone(a["share_of_indexed_items"])
            self.assertEqual(a["all_series_items"],0)
            if series=="all":
                self.assertEqual((a["state"],a["calendar_days_with_query_scope"],a["items_per_known_calendar_day"]["exact"]),("measured_zero",2,"0"))
            else:
                self.assertEqual((a["state"],a["calendar_days_with_query_scope"],a["items_per_known_calendar_day"]),("unobserved",0,None))

    def test_new_fictional_matched_missing_vs_measured_zero_and_sparse(self):
        bounds = {"f0":("2023-02-06","2023-02-12"),"f1":("2024-02-05","2024-02-11")}
        rows = {("f0","all"):{"count":40},("f1","all"):{"count":60},("f0","rule"):{"count":0}}
        r=analyze(rows,bounds,"f0","f1","rule")
        self.assertEqual((r["baseline"]["state"],r["comparison"]["state"]),("measured_zero","unobserved"))
        self.assertIsNone(r["changes_comparison_minus_baseline"]["items_per_known_calendar_day_exact"])
        rows["f1","rule"]={"count":1}
        self.assertIn("neither_positive_observation_is_sparse",
                      analyze(rows,bounds,"f0","f1","rule")["comparison_gate"]["blocking_reasons"])
        rows["f1","rule"]={"count":21}
        r=analyze(rows,bounds,"f0","f1","rule")
        self.assertEqual(r["changes_comparison_minus_baseline"]["items_per_known_calendar_day_exact"],"3")
        self.assertEqual(r["changes_comparison_minus_baseline"]["share_percentage_points_exact"],"35")

    def test_reverse_windows_are_not_compared(self):
        r=self.run_cli("--baseline-window","jan-2025","--comparison-window","jan-2024","--series","proposed-rule")
        self.assertIn("baseline_strictly_before_comparison",r["comparison_gate"]["blocking_reasons"])
        self.assertTrue(all(x is None for x in r["changes_comparison_minus_baseline"].values()))
