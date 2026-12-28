import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import update

class ClassificationTests(unittest.TestCase):
 def setUp(self):
  self.master={'TWSE':{'2330':('STOCK','1994-09-05'),'0050':('ETF','2003-06-30'),'9103':('TDR','2002-12-13')},
  'TPEx':{'3105':('STOCK','2011-12-13'),'716188':('WARRANT','2026-10-07'),'00679B':('ETF','2017-01-17'),'1234A':('PREFERRED','2020-01-01')}}
 def test_join_by_venue_and_symbol(self):
  for m,c,k in [('TWSE','2330','STOCK'),('TWSE','0050','ETF'),('TPEx','3105','STOCK'),('TPEx','716188','WARRANT'),('TPEx','00679B','ETF'),('TWSE','9103','TDR'),('TPEx','1234A','PREFERRED'),('TWSE','716188','UNCLASSIFIED'),('TPEx','00999','UNCLASSIFIED')]:
   self.assertEqual(update.classify(m,c,'2026-12-24',self.master),k)
 def test_pre_listing_and_unavailable_source(self):
  self.assertEqual(update.classify('TPEx','716188','2026-01-01',self.master),'UNCLASSIFIED')
  self.assertEqual(update.classify('TWSE','2330','2026-12-24',{}),'UNCLASSIFIED')
 def test_incomplete_master_fails_closed(self):
  with self.assertRaises(ValueError):update.twse_master([],{'stat':'OK','fields':['上市日期','證券代號'],'data':[]})
  with self.assertRaises(ValueError):update.tpex_master(b'<html/>')
 def test_breadth_denominator(self):
  rows=[{'change':1,'volume':5},{'change':-1,'volume':4},{'change':0,'volume':3},{'change':None,'volume':2}]
  h=update.heat_for(rows)
  self.assertEqual((h['measured'],h['universe_count'],h['advance_ratio'],h['change_coverage']),(3,4,50.,75.))
 def test_ambiguous_symbol_does_not_rank(self):
  r={'symbol':'716188','market':'TPEx','date':'2026-12-24','asset_type':'WARRANT'}
  h=update.heat_for([]);h.update({'session':r['date'],'etf':update.heat_for([]),'excluded_count':1})
  with self.assertRaises(ValueError):update.validate_output({'catalog':[r],'market_heat':h,'rankings':{'short':[r]}})
 def test_parse_unknown_never_defaults_to_stock(self):
  raw=[{'Date':'1151224','Code':'999999','Name':'Unknown','ClosingPrice':'2','TradeVolume':'10','Change':'0'},
       {'Date':'1151224','Code':'2330','Name':'Company','ClosingPrice':'100','TradeVolume':'10','Change':'1'}]
  rows=update.parse('TWSE',raw,self.master)
  self.assertEqual([x['asset_type'] for x in rows],['UNCLASSIFIED','STOCK'])
if __name__=='__main__':unittest.main()
