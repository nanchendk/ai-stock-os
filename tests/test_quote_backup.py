import sys,unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import update

D='2026-12-29'
NOW=datetime(2026,12,29,20,30,tzinfo=ZoneInfo('Asia/Taipei'))
MASTER={'TWSE':{'2330':('STOCK',None),'0050':('ETF',None)},'TPEx':{}}
FIELDS=['證券代號','證券名稱','成交股數','收盤價','漲跌(+/-)','漲跌價差']
def dated(day='20261229'):
 rows=[['2330','台積電','1,000','100','<p style=color:red>+</p>','2'],['0050','ETF','500','40','<p style=color:green>-</p>','1'],['1234','平盤','5','10','','0.00'],['1235','除息','6','10','X','0.00']]
 rows += [[str(i),'股票','100','10','','0'] for i in range(2000,2050)]
 return {'stat':'OK','date':day,'tables':[{'fields':['指數'],'data':[['a']]},{'fields':FIELDS,'data':rows}]}
def feed(market,day):
 return [{'Date':day,'Code':str(i),'Name':'上市','ClosingPrice':'20','TradeVolume':'200','Change':'1'} if market=='TWSE' else {'Date':day,'SecuritiesCompanyCode':str(i),'CompanyName':'上櫃','Close':'10','TradingShares':'100','Change':'-1'} for i in range(3000,3051)]
class BackupTests(unittest.TestCase):
 def test_fields_direction_and_classification(self):
  rows=update.parse_twse_dated(dated(),D,MASTER)
  self.assertEqual([(r['change'],r['asset_type']) for r in rows[:4]],[(2,'STOCK'),(-1,'ETF'),(0,'UNCLASSIFIED'),(None,'UNCLASSIFIED')])
  self.assertEqual(rows[0]['volume'],1000)
 def test_reject_wrong_date(self):
  with self.assertRaises(ValueError):update.parse_twse_dated(dated('20261228'),D,MASTER)
 def test_stale_primary_replaced_by_dated(self):
  def f(url):
   if url==update.SOURCES['TWSE']:return feed('TWSE','1151228')
   if url==update.SOURCES['TPEx']:return feed('TPEx','1151229')
   return dated()
  with patch.object(update,'fetch',side_effect=f):
   rows,err,origin,backup=update.load_quotes(MASTER,'2026-12-28',NOW)
  self.assertEqual({r['date'] for rr in rows.values() for r in rr},{D})
  self.assertEqual(origin['TWSE'],'official dated backup')
 def test_both_stale_primary_probe_today(self):
  def f(url):
   if url==update.SOURCES['TWSE']:return feed('TWSE','1151228')
   if url==update.SOURCES['TPEx']:return feed('TPEx','1151228')
   return dated()
  with patch.object(update,'fetch',side_effect=f):
   rows,_,origin,_=update.load_quotes(MASTER,'2026-12-28',NOW)
  self.assertEqual(rows['TWSE'][0]['date'],D)
  self.assertEqual(rows['TPEx'][0]['date'],'2026-12-28')
 def test_wrong_session_not_used(self):
  def f(url):
   if url==update.SOURCES['TWSE']:return feed('TWSE','1151228')
   if url==update.SOURCES['TPEx']:return feed('TPEx','1151229')
   return dated('20261228')
  with patch.object(update,'fetch',side_effect=f):
   rows,_,origin,errors=update.load_quotes(MASTER,'2026-12-28',NOW)
  self.assertEqual(rows['TWSE'][0]['date'],'2026-12-28')
  self.assertIn(D,errors)
  self.assertEqual(origin['TWSE'],'official feed')
 def test_primary_current_no_dated_request(self):
  with patch.object(update,'fetch',side_effect=[feed('TWSE','1151229'),feed('TPEx','1151229')]) as m:
   update.load_quotes(MASTER,'2026-12-28',NOW)
  self.assertEqual(m.call_count,2)
 def test_holiday_weekend_probe(self):
  now=datetime(2027,1,2,20,30,tzinfo=ZoneInfo('Asia/Taipei'))
  self.assertEqual(update.probe_days(now,'2026-12-31'),['2027-01-01','2026-12-31'])
 def test_mixed_and_duplicate_rejected(self):
  rows=update.parse('TWSE',feed('TWSE','1151229'),MASTER)
  with self.assertRaises(ValueError):update.checked_quotes(rows+[rows[0]])
  rows[-1]['date']='2026-12-28'
  with self.assertRaises(ValueError):update.checked_quotes(rows)
if __name__=='__main__':unittest.main()
