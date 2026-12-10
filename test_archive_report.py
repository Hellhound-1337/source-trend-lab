import csv
from fractions import Fraction
import io,json
from pathlib import Path
import subprocess,sys,unittest

R=Path(__file__).resolve().parent


class ActualReport(unittest.TestCase):
    def cli(self,*args):
        return subprocess.run([sys.executable,"-B","archive_report.py",*args],cwd=R,capture_output=True,timeout=5)

    def test_batch_matches_exact_archive(self):
        args=("--source","federal-register","--baseline","2024-01-08","2024-01-14","--comparison","2025-01-06","2025-01-12")
        proc=self.cli(*args,"--format","json")
        self.assertEqual(proc.returncode,0)
        self.assertEqual(proc.stdout,self.cli(*args,"--format","json").stdout)
        r=json.loads(proc.stdout)
        self.assertEqual(r["external_actions"],0)
        for x,counts in zip(r["comparisons"],[(499,609),(65,62),(27,21)]):
            a,b=counts
            self.assertEqual((x["baseline"]["items"],x["comparison"]["items"]),(a,b))
            delta=x["changes_comparison_minus_baseline"]
            self.assertEqual(Fraction(delta["items_per_known_calendar_day_exact"]),Fraction(b-a,7))
            self.assertEqual(Fraction(delta["share_percentage_points_exact"]),100*(Fraction(b,609)-Fraction(a,499)))
        html=self.cli(*args).stdout
        self.assertIn(b'href="#proposed-rule"',html)
        self.assertIn(b"Supporting query evidence",html)

    def test_zero_gap_and_uncaptured_date(self):
        args=("--baseline","2024-01-08","2024-01-14","--comparison","2025-01-11","2025-01-12","--category","all","--category","rule","--format","csv")
        p=self.cli(*args)
        self.assertEqual(p.returncode,0)
        selected=[r for r in csv.DictReader(io.StringIO(p.stdout.decode())) if r["role"]=="comparison"]
        all_,rule=selected
        self.assertEqual((all_["state"],all_["count"],all_["count_per_day_exact"],all_["share_exact"]),("measured_zero","0","0",""))
        self.assertEqual((rule["state"],rule["count"],rule["query_url"],rule["count_per_day_change_exact"]),("unobserved","","",""))
        bad=self.cli("--baseline","2024-01-09","2024-01-14","--comparison","2025-01-06","2025-01-12")
        self.assertEqual((bad.returncode,bad.stdout),(2,b""))
        self.assertIn(b"--list-windows",bad.stderr)
        self.assertEqual(self.cli("--list-windows").returncode,0)
