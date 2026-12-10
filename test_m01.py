import unittest
from datetime import timedelta
from m01 import *
class Verify(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.st=load(make_csv())
    def point(self,t,i):
        return evaluate(self.st,t,SCOPES,FIRST+timedelta(days=i))
    def test_known_rise(self): self.assertEqual(self.point('heat pumps',20)['signal'],'up')
    def test_known_fall(self): self.assertEqual(self.point('heat pumps',34)['signal'],'down')
    def test_exact_reversal(self):
        r=analyze(self.st,['heat pumps'],SCOPES,FIRST+timedelta(days=13),FIRST+timedelta(days=41))
        self.assertEqual(sum(x['reversal'] for x in r['series']),1)
    def test_seasonality(self): self.assertTrue(all(self.point('solar',i)['signal']=='stable' for i in range(13,42)))
    def test_low_count(self): self.assertTrue(all(self.point('tidal',i)['signal']=='low_evidence' for i in range(13,42)))
    def test_volume_not_share(self):
        x=self.point('solar',34);self.assertGreater(x['matches'][1],x['matches'][0]);self.assertEqual(x['signal'],'stable')
    def test_one_source(self): self.assertEqual(evaluate(self.st,'heat pumps',SCOPES[:1],FIRST+timedelta(days=20))['signal'],'low_evidence')
    def test_missing_is_not_zero(self):
        s=self.st.copy();del s[FIRST+timedelta(days=20),SCOPES[0],'heat pumps']
        r=evaluate(s,'heat pumps',SCOPES,FIRST+timedelta(days=20))
        self.assertEqual(r['excluded_incomplete_sources'],[SCOPES[0]])
    def test_no_future(self):
        d=FIRST+timedelta(days=20);subset={k:v for k,v in self.st.items() if k[0]<=d}
        self.assertEqual(evaluate(subset,'heat pumps',SCOPES,d),self.point('heat pumps',20))
    def test_duplicates(self):
        buf=make_csv();self.assertRaises(ValueError,load,buf+buf.splitlines()[1]+'\n')
if __name__=='__main__':unittest.main()
