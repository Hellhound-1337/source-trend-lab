"""Exact operator-path boundary checks for the seasonal candidate."""
from contextlib import contextmanager
from html import unescape
import json
import re
import subprocess
import sys
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener,ProxyHandler

import seasonal_alerts as seasonal
import trend_workbench as workbench


FORM=dict(seasonal.DEFAULT,mode="demo",data="",sources="",terms="tidal",output="json")
OPENER=build_opener(ProxyHandler({}))


@contextmanager
def workbench_server(*args):
    command=[sys.executable,"-B","trend_workbench.py","--port","0",*args]
    with subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) as proc:
        try:
            line=proc.stdout.readline()
            m=re.fullmatch(r"Open (http://127\.0\.0\.1:\d+/) \(Ctrl\+C stops\)\n",line)
            if not m:
                raise RuntimeError("Exact local app did not start.")
            yield m.group(1)
        finally:
            proc.terminate()
            try:
                proc.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()


def fetch(base,path,form=None):
    b=urlencode(form).encode("ascii") if form is not None else None
    try:
        r=OPENER.open(base+path,b,timeout=3)
    except HTTPError as exc:
        r=exc
    with r:
        return r.code,r.headers.get("Content-Disposition"),r.read()


class Seasonal(unittest.TestCase):
    def test_native_exact_download_and_independent_events(self):
        with workbench_server() as url:
            self.assertIn(b'href="/seasonal"',fetch(url,"")[2])
            form=fetch(url,"seasonal")[2]
            self.assertIn(b'id="training_through"',form)
            code,attachment,result=fetch(url,"seasonal",FORM)
            self.assertEqual(code,200)
            self.assertIn("M01-seasonal.json",attachment)
            doc=json.loads(result)
            self.assertIsNone(doc["pooled_alert"])
            expected={("fictional-alpha","2031-03-05"),("fictional-beta","2031-03-14")}
            weekday={(s["source"],d["day"]) for s in doc["series"] for d in s["days"] if d["weekday"]["decision"]=="alert"}
            self.assertEqual(expected,weekday)
            for policy,count in (("weekday",0),("raw",3)):
                decisions={(s["source"],d["day"]):d[policy]["decision"] for s in doc["series"] for d in s["days"]}
                self.assertEqual(sum(x=="alert" for k,x in decisions.items() if k not in expected),count)
                self.assertTrue(all(decisions[e]=="alert" for e in expected))
                self.assertEqual(sum(x=="missing-coverage" for x in decisions.values()),4)
            code,_,html=fetch(url,"seasonal",dict(FORM,output="view"))
            self.assertEqual(code,200)
            exact=re.search(rb'<textarea hidden id="comparison-evidence"[^>]*>(.*?)</textarea>',html,re.S)
            self.assertEqual(unescape(exact[1].decode()).encode(),result)
            self.assertIn(b"Unknown is not zero",html)
            self.assertIn(b"[hidden]{display:none!important}",html)
            self.assertIn(b"Download this exact alert report",html)

    def test_fixed_boundary_ignores_future_and_withholds_new_occurrence(self):
        original=workbench.SEASONAL_DEMO.read_bytes()
        def analyze(blob):
            return seasonal.analyze([(blob,None,"fictional")],FORM)["series"][0]["days"]
        before=analyze(original)
        future=original+b"coverage,2031-04-15,fictional-alpha,,,,\n"+b"article,2031-04-15,fictional-alpha,fictional-alpha-2031-03-03-0,Tidal,,tidal\n"
        self.assertEqual(before,analyze(future))
        repeat=original+b"article,2031-03-05,fictional-alpha,fictional-alpha-2031-03-03-0,Tidal,,tidal\n"
        after=analyze(repeat)
        self.assertEqual(before[:2],after[:2])
        self.assertEqual(after[2]["weekday"]["decision"],"reused-identity")
        self.assertIsNone(after[2]["known"])

    def test_missing_capture_and_bad_reference_do_not_substitute_source(self):
        with workbench_server("--snapshot","nonexistent-m01-proof-dir") as url:
            status,_,form=fetch(url,"seasonal")
            self.assertEqual(status,200)
            self.assertIn(b"failed local verification",form)
            self.assertNotIn(b'value="snapshot"',form)
            status,attachment,err=fetch(url,"seasonal",dict(FORM,mode="snapshot"))
            self.assertEqual(status,422)
            self.assertIsNone(attachment)
            self.assertIn(b"No verified Federal Register",err)
            status,_,err=fetch(url,"seasonal",dict(FORM,training_through="2031-03-04"))
            self.assertEqual(status,422)
            self.assertIn(b"fixed reference must end",err)
            status,_,err=fetch(url,"seasonal",dict(FORM,data="not-my-input"))
            self.assertEqual(status,422)
            self.assertNotIn(b"not-my-input",err)

    def test_fallback_requires_explicit_directory_and_valid_bytes(self):
        seen=[]
        expected=(b"metadata",{"test":True})
        def loader(path):
            seen.append(path)
            if path=="broken":
                raise ValueError("unverified")
            return expected
        self.assertEqual(workbench.restore_capture(loader,"broken",None,"Provider")[0],None)
        self.assertEqual(seen,["broken"])
        got,notes=workbench.restore_capture(loader,"broken","verified-fallback","Provider")
        self.assertIs(got,expected)
        self.assertTrue(any("explicitly selected last-known-good archive" in x for x in notes))
        self.assertEqual(seen,["broken","broken","verified-fallback"])


if __name__=="__main__":
    unittest.main()
