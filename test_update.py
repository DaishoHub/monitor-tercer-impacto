import unittest, json, contextlib, io
from unittest.mock import patch
import update_data as magi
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
class MaintenanceTests(unittest.TestCase):
    def test_ofr_preferred(self):
        raw='Date,OFR FSI\n'+TODAY.isoformat()+',-1\n'
        with patch.object(magi,'get',return_value=raw) as fetch, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(magi.ofr()[0]['status'],'ok')
            fetch.assert_called_once_with(magi.OFR+'data/fsi.csv')
    def test_ofr_recovered(self):
        raw='Date,OFR FSI\n'+TODAY.isoformat()+',-1\n'
        log=io.StringIO()
        with patch.object(magi,'get',side_effect=[ValueError('bad'),raw]) as fetch, contextlib.redirect_stdout(log):
            self.assertEqual(magi.ofr()[0]['status'],'ok')
            self.assertEqual(fetch.call_count,2)
        self.assertIn('recovered:',log.getvalue())
        self.assertNotIn('::warning::',log.getvalue())
    def test_ofr_stale_tries_backup(self):
        raw=lambda day: 'Date,OFR FSI\n'+day.isoformat()+',-1\n'
        with patch.object(magi,'get',side_effect=[raw(TODAY-timedelta(days=20)),raw(TODAY)]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(magi.ofr()[0]['status'],'ok')
    def test_ofr_both_fail(self):
        with patch.object(magi,'get',side_effect=ValueError('bad')):
            with self.assertRaisesRegex(ValueError,'OFR unavailable'):magi.ofr()
    def test_h15_preferred(self):
        vals={TODAY-timedelta(days=i):4.0 for i in range(6)}
        with patch.object(magi,'h15_series',side_effect=[vals,vals]), patch.object(magi,'get') as fetch, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(len(magi.treasury()),2)
            fetch.assert_not_called()
    def test_treasury_recovered(self):
        pts=[(TODAY-timedelta(days=i),4.,3.) for i in range(6)]
        log=io.StringIO()
        with patch.object(magi,'h15_series',side_effect=ValueError('bad')), patch.object(magi,'get',return_value='xml'), patch.object(magi,'parse_treas',return_value=pts), contextlib.redirect_stdout(log):
            self.assertEqual(magi.treasury()[0]['status'],'ok')
        self.assertIn('recovered:',log.getvalue())
        self.assertNotIn('::warning::',log.getvalue())
    def test_missing_signals_warn(self):
        log=io.StringIO()
        with patch.object(magi,'ofr',return_value=[]), patch.object(magi,'treasury',return_value=[]), patch.object(magi,'fed',return_value=[]), patch.object(magi,'bls',return_value=[]), contextlib.redirect_stdout(log):
            result=magi.collect()
        self.assertEqual(len(result),7)
        self.assertTrue(all(r['score'] is None for r in result))
        self.assertIn('::warning::Signal fsi',log.getvalue())
if __name__=='__main__':unittest.main()
