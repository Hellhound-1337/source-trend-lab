import subprocess
import sys
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

import official_comparison as dual
from test_official_comparison import FORM,HEAD,REC,NOW,RAW
from osti_metadata import normalize


class SourceSelection(unittest.TestCase):
    def test_local_terms_stay_separate_from_capture_topic(self):
        fr=(HEAD,{**REC,"metadata_rows":0,"index_total":0})
        blob,*_=normalize(RAW,"1",False,REC["publication_start"],REC["publication_end"])
        o=(blob,{**REC,"source_id":"doe-osti"})
        result=dual.compare(fr,o,{**FORM,"terms":"abstract"},at=NOW)
        html=dual.render(result)
        self.assertEqual(result["local_filter"],"abstract")
        self.assertNotEqual(result["public_topic"],"abstract")
        self.assertIn("before any local filter",html)
        self.assertIsNone(result["pooled_result"])

    def test_refusing_mixed_input_keeps_only_safe_selection(self):
        with subprocess.Popen([sys.executable,"-B","trend_workbench.py","--port","0"],text=True,
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE) as p:
            try:
                url=next(x for x in p.stdout.readline().split() if x.startswith("http://127.0.0.1:"))
                form={**FORM,"mode":"demo","data":"PRIVATE_NOWHERE_DATA","base_start":"2026-10-23","output":"view"}
                with self.assertRaises(HTTPError) as error:urlopen(url.rstrip("/")+"/compare",data=urlencode(form).encode(),timeout=3)
                self.assertEqual(error.exception.code,422)
                html=error.exception.read().decode()
                self.assertIn("Clear the CSV field",html)
                self.assertIn('value="2026-10-23"',html)
                self.assertIn('<option value="demo" selected>',html)
                self.assertNotIn("PRIVATE_NOWHERE_DATA",html)
            finally:p.terminate()

    def test_exact_displayed_report_is_embedded_without_untrusted_markup(self):
        from html.parser import HTMLParser
        import json
        import trend_workbench
        fr=(HEAD,{**REC,"metadata_rows":0,"index_total":0})
        blob,*_=normalize(RAW.replace(b"Fictional topic abstract",b"Plain title </textarea><img> & text"),"1",False,REC["publication_start"],REC["publication_end"])
        report=dual.compare(fr,(blob,{**REC,"source_id":"doe-osti"}),FORM,at=NOW)
        html=trend_workbench.official_result(report)
        self.assertIn("Download this exact comparison",html)
        self.assertNotIn("</textarea><img>",html)
        class Capture(HTMLParser):
            found=False
            contents=""
            def handle_starttag(self,tag,attrs):
                if tag=="textarea" and ("id","comparison-evidence") in attrs:self.found=True
            def handle_endtag(self,tag):
                if tag=="textarea":self.found=False
            def handle_data(self,text):
                if self.found:self.contents+=text
        b=Capture()
        b.feed(html)
        self.assertEqual(b.contents,json.dumps(report,indent=2,allow_nan=False)+"\n")
