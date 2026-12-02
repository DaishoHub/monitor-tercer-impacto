import unittest, json
from datetime import timedelta
from update_data import *
class Tests(unittest.TestCase):
    def test_score(self):
        self.assertEqual(score(4,[0,1,2,4]),100)
        self.assertEqual(score(-1,[0,1,2,4]),0)
    def test_missing(self):
        self.assertIsNone(row('fsi',2,TODAY-timedelta(days=30),0,75)['score'])
    def test_ofr(self):
        x=parse_ofr('Date,OFR FSI\n'+TODAY.isoformat()+',2.1\n')[0]
        self.assertEqual(x['score'],75)
    def test_treas(self):
        xml=f'<root><properties><NEW_DATE>{TODAY.isoformat()}T00:00:00</NEW_DATE><BC_10YEAR>4.1</BC_10YEAR><BC_3MONTH>3.2</BC_3MONTH></properties></root>'
        self.assertEqual(parse_treas(xml)[0][1:],(4.1,3.2))
    def test_fed(self):
        d=TODAY.strftime('%b %d, %Y');raw=f'<p>Week ended {d}</p><table><tr><td>Primary credit</td><td>8,810</td><td>- 556</td><td>+ 1,927</td><td>8,886</td></tr><tr><td>Central bank liquidity swaps 8</td><td>145</td><td>- 1</td><td>99</td><td>145</td></tr></table>'
        self.assertEqual(parse_fed(raw)[0]['value'],8.81)
    def test_bls(self):
        p=[];n=TODAY.year*12+TODAY.month-1
        for i in range(20):
            y,m=divmod(n-i,12);p.append({'year':str(y),'period':f'M{m+1:02}','value':'4.0'})
        self.assertEqual(parse_bls(json.dumps({'status':'REQUEST_SUCCEEDED','Results':{'series':[{'data':p}]}}))[1]['value'],0)
if __name__=='__main__':unittest.main()
