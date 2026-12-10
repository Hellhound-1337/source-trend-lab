import csv,io,json,subprocess,sys,tempfile,unittest
from pathlib import Path
import archive_replay as archive

ROOT=Path(__file__).resolve().parent
FIXTURE=archive.FIXTURE.read_bytes()
def invoke(*args):
    return subprocess.run([sys.executable,"-B","tracker.py",*map(str,args)],
                          cwd=ROOT,capture_output=True,timeout=6)

class ArchiveReplay(unittest.TestCase):
    def test_actual_operating_controls_and_exact_outputs(self):
        for args,name in [((),"archive-replay.json"),
                          (("--window","weekend-2025","--series","rule","--format","csv"),"archive-missing.csv")]:
            p=invoke("archive",*args)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(p.stdout,(ROOT/"evidence"/name).read_bytes())

    def test_missing_and_measured_zero_have_different_exports(self):
        p=invoke("archive","--window","weekend-2025","--series","rule","--format","csv")
        row=list(csv.DictReader(io.StringIO(p.stdout.decode())))[0]
        self.assertEqual((row["indexed_documents"],row["state"]),("","unobserved"))
        p=invoke("archive","--window","weekend-2025","--series","all")
        cell=json.loads(p.stdout)["selected"]
        self.assertEqual((cell["indexed_documents"],cell["state"],cell["share"]),(0,"measured_zero",None))

    def test_sparse_positive_never_disappears(self):
        rows=archive.load(FIXTURE)
        template=dict(rows[("jan-2025","rule")],count=1)
        rows[("jan-2025","rule")]=template
        cell=archive.cell(rows,"jan-2025","rule")
        self.assertEqual((cell["state"],cell["indexed_documents"]),("sparse",1))

    def test_partition_arithmetic_protects_report(self):
        rows=archive.load(FIXTURE)
        good=archive.build(rows,"jan-2025","proposed-rule")
        compare=good["matched_calendar_comparison"]
        self.assertTrue(compare["weekday_aligned"])
        self.assertEqual(compare["absolute_change_documents"],compare["current"]["indexed_documents"]-compare["prior"]["indexed_documents"])
        count=rows[("late-2025","all")]["count"]
        rows[("late-2025","all")]=dict(rows[("late-2025","all")],count=count+1)
        with self.assertRaisesRegex(ValueError,"counting identity"):
            archive.build(rows,"jan-2025","rule")

    def test_bad_digest_and_unpublished_date_filters_refuse(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"changed.json";p.write_bytes(FIXTURE+b"\n")
            for args in (("--snapshot",p),("--window","unknown-old-period"),("--source","social")):
                result=invoke("archive",*args)
                self.assertEqual(result.returncode,2)
                self.assertFalse(result.stdout)

    def test_original_cli_and_wrapped_output_agree(self):
        with tempfile.TemporaryDirectory() as t:
            a,b=Path(t)/"base",Path(t)/"wrapper"
            base=subprocess.run([sys.executable,"-B","m01.py","--output",str(a)],cwd=ROOT,capture_output=True,timeout=5)
            wrapper=invoke("--output",b)
            self.assertEqual((base.returncode,wrapper.returncode),(0,0))
            for name in ("report.json","report.html"):
                self.assertEqual((a/name).read_bytes(),(b/name).read_bytes())
