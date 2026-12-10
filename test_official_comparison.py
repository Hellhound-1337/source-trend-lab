from datetime import datetime, timezone
import json
import unittest

import official_comparison as dual
import osti_metadata as osti
import trend_coverage as coverage

START, END = "2026-10-19", "2026-11-15"
T = "2026-12-01T10:00:00+00:00"
NOW = datetime(2026,12,2,tzinfo=timezone.utc)
FORM = {**coverage.DEFAULT,"sources":"","terms":""}
HEAD = b"kind,day,source,canonical_id,title,url,topics\n"
RAW = json.dumps([{"osti_id":12345,"publication_date":"2026-10-20T12:00:00Z","title":"Fictional topic abstract",
                  "product_type":"Technical Report","description":"Never projected"}]).encode()
REC = {"topic":"example public topic","publication_start":START,"publication_end":END,"retrieved_utc":T,
       "metadata_rows":1,"index_total":1,"scope_complete":True,"query_url":"https://www.osti.gov/api/v1/records"}

class OfficialTests(unittest.TestCase):
    def test_projection_fails_closed_and_keeps_partial(self):
        b,t,n,c=osti.normalize(RAW,"1",False,START,END)
        self.assertEqual((t,n,c),(1,1,True))
        self.assertNotIn(b"Never projected",b)
        self.assertIn(b"https://www.osti.gov/biblio/12345",b)
        self.assertFalse(osti.normalize(RAW,"3",True,START,END)[3])
        for raw,count,next_page in [(RAW,"3",False),(RAW,None,False),
                                      (RAW.replace(b"10-20",b"10-18"),"1",False)]:
            with self.assertRaises(ValueError):
                osti.normalize(raw,count,next_page,START,END)

    def test_separate_not_pooled_and_missing_scope(self):
        fr = (HEAD,{**REC,"metadata_rows":0,"index_total":0})
        b,_,_,_=osti.normalize(RAW,"1",False,START,END)
        ost = (b,{**REC,"source_id":"doe-osti"})
        r=dual.compare(fr,ost,FORM,at=NOW)
        self.assertIsNone(r["pooled_result"])
        self.assertEqual([x["comparison"]["baseline"]["hits"] for x in r["indexes"]],[0,1])
        self.assertEqual(r["indexes"][1]["comparison"]["change_in_unique_matches_per_day"]["exact"],"-1/14")
        self.assertEqual(r["indexes"][1]["capture_age_seconds"],50400)
        partial=dual.compare(fr,(b,{**ost[1],"scope_complete":False}),FORM,at=NOW)
        self.assertIsNone(partial["indexes"][1]["comparison"]["change_in_unique_matches_per_day"])
        with self.assertRaises(ValueError):
            dual.compare(fr,(b,{**ost[1],"topic":"different"}),FORM,at=NOW)

    def test_source_labels_cannot_filter_away_other_index(self):
        f = (HEAD,REC)
        with self.assertRaises(ValueError):
            dual.compare(f,f,{**FORM,"sources":"doe-osti"},at=NOW)
