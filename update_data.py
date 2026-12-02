"""Read public institutional releases, never substitute demo values for missing data."""
import csv, io, json, math, re, urllib.request, urllib.parse, urllib.error, xml.etree.ElementTree as ET
from datetime import datetime, date, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from statistics import mean
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parent
TODAY=datetime.now(timezone.utc).date()
OFR='https://www.financialresearch.gov/financial-stress-index/'
FED='https://www.federalreserve.gov/releases/h41/current/'
TREAS='https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml'
BLS='https://api.bls.gov/publicAPI/v1/timeseries/data/LNS14000000'
SPECS={
'fsi':('Estrés financiero global','Mercados','puntos',OFR,'OFR · Tesoro de EE. UU.','Índice de 33 variables de crédito, volatilidad y otros mercados. Positivo = tensión superior a la media.',10),
'yield':('Tesoro a 10 años','Deuda','%', 'https://home.treasury.gov/resource-center/data-chart-center/interest-rates', 'Tesoro / Fed H.15','Se evalúa el aumento en unos cinco días hábiles, no una tasa alta por sí sola.',8),
'curve':('Curva 10 años − 3 meses','Deuda','pp','https://home.treasury.gov/resource-center/data-chart-center/interest-rates','Tesoro / Fed H.15','Inversión de la curva: posible vulnerabilidad adelantada, no señal de crisis inmediata.',8),
'credit':('Ventanilla de descuento','Liquidez','mil M USD',FED,'Fed · H.4.1','Crédito primario medio semanal; un aumento extremo puede señalar tensión bancaria.',16),
'swaps':('Swaps de dólares','Liquidez','mil M USD',FED,'Fed · H.4.1','Uso medio semanal de líneas entre bancos centrales; mide demanda extraordinaria de liquidez.',16),
'unemp':('Desempleo estadounidense','Empleo','%','https://www.bls.gov/cps/','BLS','Tasa mensual desestacionalizada; se muestra como contexto, sin puntuar dos veces la señal laboral.',65),
'sahm':('Regla de Sahm (cálculo propio)','Empleo','pp','https://www.bls.gov/cps/','BLS · cálculo propio','Media de 3 meses menos su mínimo previo de 12 meses. Ventanas con octubre de 2025: media de los dos meses publicados. Cálculo aproximado; umbral habitual 0.50 pp.',65),
}
ALLOWED_HOSTS={'www.financialresearch.gov','www.federalreserve.gov','home.treasury.gov','api.bls.gov'}
MAX_BYTES=25*1024*1024
def checked_url(url):
    p=urllib.parse.urlsplit(url)
    if p.scheme!='https' or p.hostname not in ALLOWED_HOSTS or p.username or p.password or p.port not in (None,443):
        raise ValueError('Unapproved source URL')
    return url
class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        checked_url(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def get(url):
    checked_url(url)
    req=urllib.request.Request(url,headers={'User-Agent':'TercerImpacto/1.0 (noncommercial financial data dashboard)','Accept':'*/*'})
    with urllib.request.build_opener(SafeRedirect()).open(req,timeout=25) as r:
        checked_url(r.geturl())
        data=r.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES: raise ValueError('Response exceeds size limit')
        return data.decode('utf-8-sig')
def score(x, cuts): return sum(x>=c for c in cuts)*25
def row(key,value=None,when=None,change=None,s=None):
    name,group,unit,url,source,why,maxage=SPECS[key]
    if value is not None and (not math.isfinite(value) or abs(value)>1e9): raise ValueError('Invalid numeric reading')
    if change is not None and (not math.isfinite(change) or abs(change)>1e9): raise ValueError('Invalid numeric change')
    fresh=when is not None and 0<=(TODAY-when).days<=maxage
    return dict(id=key,name=name,group=group,unit=unit,url=url,source=source,why=why,maxAge=maxage,value=round(value,3) if value is not None else None,date=when.isoformat() if when else None,change=round(change,3) if change is not None else None,score=s if fresh else None,status='ok' if fresh else ('stale' if when else 'missing'))
def parse_date(x):
    for fmt in ('%Y-%m-%d','%m/%d/%Y','%m/%d/%y','%Y%m%d'):
        try:return datetime.strptime(x.strip()[:10],fmt).date()
        except ValueError:pass
    raise ValueError('unknown date')
def parse_ofr(raw):
    r=csv.DictReader(io.StringIO(raw)); fields=r.fieldnames or []
    norm=lambda x:re.sub('[^a-z0-9]','',x.lower())
    d=next((f for f in fields if norm(f) in ('date','observationdate','datetime')),None)
    v=next((f for f in fields if norm(f) in ('ofrfsi','fsi','financialstressindex','ofrfinancialstressindex','global','globalfsi')),None)
    if not d or not v: raise ValueError('OFR CSV headers not recognized')
    pts=[]
    for x in r:
        try:
            a,b=parse_date(x[d]),float(x[v]);
            if math.isfinite(b) and a<=TODAY:pts.append((a,b))
        except (ValueError,TypeError): pass
    pts.sort();
    if not pts: raise ValueError('no OFR observations')
    day,val=pts[-1]; prev=pts[-6][1] if len(pts)>=6 else None
    return [row('fsi',val,day,val-prev if prev is not None else None,score(val,[0,1,2,4]))]
def diagnostic(e):
    if isinstance(e, urllib.error.HTTPError): return f'HTTP {e.code}'
    if isinstance(e, ValueError):
        # Messages from our own parsers only; never log raw responses or headers.
        if str(e).startswith(('OFR unavailable: ','Treasury unavailable: ')): return str(e)
        if str(e) in {'missing months','insufficient monthly data','BLS request failed','OFR CSV headers not recognized','no OFR observations','no Treasury observations','no H15 observations','BLS no valid observations'}: return str(e)
    return type(e).__name__
def ofr():
    errors=[]; stale=None
    for suffix in ('data/fsi.csv','data/files/ofr-fsi.csv'):
        try:
            rows=parse_ofr(get(OFR+suffix))
            if all(r['status']=='ok' for r in rows):
                print(f'OFR: OK ({suffix})'+(' | recovered: '+', '.join(errors) if errors else ''))
                return rows
            if stale is None or rows[0]['date']>stale[0]['date']:stale=rows
            errors.append(f'{suffix}: stale observations')
        except Exception as e: errors.append(f'{suffix}: {diagnostic(e)}')
    if stale is not None:
        print('OFR: '+', '.join(errors))
        return stale
    raise ValueError('OFR unavailable: '+', '.join(errors))
def parse_treas(raw):
    pts=[]
    for e in ET.fromstring(raw).iter():
        if e.tag.split('}')[-1]!='properties':continue
        d={c.tag.split('}')[-1]:c.text for c in e}
        try:pts.append((parse_date(d['NEW_DATE']),float(d['BC_10YEAR']),float(d['BC_3MONTH'])))
        except (KeyError,ValueError,TypeError):pass
    return pts
def treasury_rows(pts):
    pts=sorted(set(p for p in pts if p[0]<=TODAY and all(math.isfinite(v) for v in p[1:])))
    if not pts: raise ValueError('no Treasury observations')
    d,y,m=pts[-1]; prev=pts[-6] if len(pts)>=6 else None
    diff=y-prev[1] if prev else None; curve=y-m
    return [row('yield',y,d,diff,score(diff,[.10,.25,.50,.75]) if diff is not None else None),row('curve',curve,d,curve-(prev[1]-prev[2]) if prev else None,score(-curve,[.10,.40,.75,1.25]))]
def h15_series(code):
    url='https://www.federalreserve.gov/datadownload/Preview.aspx?'+urllib.parse.urlencode({'pi':'400','preview':code,'rel':'H15'})
    parser=Rows();parser.feed(get(url));out={}
    for r in parser.rows:
        if len(r)==3 and r[0]==code:
            try:
                d,v=parse_date(r[1]),float(r[2])
                if d<=TODAY and math.isfinite(v):out[d]=v
            except ValueError:pass
    if not out:raise ValueError('no H15 observations')
    return out
def treasury():
    errors=[]; stale=None
    try:
        y=h15_series('H15/H15/RIFLGFCY10_N.B');m=h15_series('H15/H15/RIFLGFCM03_N.B')
        rows=treasury_rows([(d,y[d],m[d]) for d in y.keys()&m.keys()])
        if all(r['status']=='ok' and r['score'] is not None for r in rows):
            print('Treasury: OK (Fed H15)')
            return rows
        stale=rows; errors.append('Fed H15: stale or incomplete observations')
    except Exception as e:errors.append(f'Fed H15: {diagnostic(e)}')
    pts=[]
    for month in [(TODAY.replace(day=1)-timedelta(days=1)).strftime('%Y%m'),TODAY.strftime('%Y%m')]:
        try:pts+=parse_treas(get(TREAS+'?'+urllib.parse.urlencode({'data':'daily_treasury_yield_curve','field_tdr_date_value_month':month})))
        except Exception as e:errors.append(f'Treasury {month}: {diagnostic(e)}')
    if pts:
        try:
            rows=treasury_rows(pts)
            if all(r['status']=='ok' and r['score'] is not None for r in rows):
                print('Treasury: OK (Treasury XML) | recovered: '+', '.join(errors))
                return rows
            if stale is None or rows[0]['date']>stale[0]['date']:stale=rows
            errors.append('Treasury XML: stale or incomplete observations')
        except Exception as e:errors.append(f'Treasury XML: {diagnostic(e)}')
    if stale is not None:
        print('Treasury: '+', '.join(errors))
        return stale
    raise ValueError('Treasury unavailable: '+', '.join(errors))
class Rows(HTMLParser):
    def __init__(self):super().__init__();self.rows=[];self.r=None;self.c=None;self.all=[]
    def handle_starttag(self,t,a):
        if t=='tr':self.r=[]
        if t in ('td','th') and self.r is not None:self.c=[]
    def handle_data(self,d):
        self.all.append(d)
        if self.c is not None:self.c.append(d)
    def handle_endtag(self,t):
        if t in ('td','th') and self.c is not None and self.r is not None:self.r.append(' '.join(''.join(self.c).split()));self.c=None
        if t=='tr' and self.r is not None:self.rows.append(self.r);self.r=None;self.c=None
def parse_fed(raw):
    p=Rows();p.feed(raw);txt=' '.join(' '.join(p.all).split()); m=re.search(r'Week ended\s+([A-Za-z]{3,9}\s+\d{1,2},\s*\d{4})',txt,re.I)
    if not m:raise ValueError('H41 observation date missing')
    day=None
    for fmt in ('%b %d, %Y','%B %d, %Y'):
        try:day=datetime.strptime(m.group(1),fmt).date();break
        except ValueError:pass
    if not day:raise ValueError('H41 date invalid')
    out=[]
    for key,label,cuts in [('credit','Primary credit',[5,15,40,100]),('swaps','Central bank liquidity swaps',[1,5,25,100])]:
        for r in p.rows:
            if len(r)==5 and re.fullmatch(label+r'(?:\s*\d+)?',r[0],re.I):
                num=lambda s:float(re.sub(r'[,\s]','',s.replace('−','-')))/1000
                v=num(r[1]);out.append(row(key,v,day,num(r[2]),score(v,cuts)));break
    if not out:raise ValueError('H41 rows missing')
    return out
def fed():return parse_fed(get(FED))
def parse_bls(raw):
    j=json.loads(raw)
    if j.get('status')!='REQUEST_SUCCEEDED':raise ValueError('BLS request failed')
    values={}
    for x in j['Results']['series'][0]['data']:
        if not re.fullmatch('M(0[1-9]|1[0-2])',x['period']):continue
        try:
            d=date(int(x['year']),int(x['period'][1:]),1);v=float(x['value'])
            if d<=TODAY and math.isfinite(v) and 0<=v<=100:values[d.year*12+d.month-1]=v
        except (ValueError,TypeError):continue
    if not values:raise ValueError('BLS no valid observations')
    n=max(values); y,m=divmod(n,12); d=date(y,m+1,1);v=values[n]
    prev=values.get(n-1); out=[row('unemp',v,d,v-prev if prev is not None else None)]
    known_gap=2025*12+9 # no BLS household survey in October 2025
    def average(end):
        keys=range(end-2,end+1);missing=[k for k in keys if k not in values]
        if missing and missing!=[known_gap]:return None
        return mean(values[k] for k in keys if k in values)
    def sahm(end):
        if end not in values:return None
        current=average(end); prior=[average(i) for i in range(end-12,end)]
        if current is None or any(x is None for x in prior):return None
        return round(current-min(prior),3)
    s=sahm(n);last=sahm(n-1)
    if s is None:
        print('::warning::BLS: insufficient consecutive data for Sahm; keeping unemployment')
        return out
    out.append(row('sahm',s,d,s-last if last is not None else None,score(s,[.20,.35,.50,1])))
    return out
def bls():return parse_bls(get(BLS))
def collect():
    rows={k:row(k) for k in SPECS}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures={pool.submit(f):name for name,f in [('ofr',ofr),('treasury',treasury),('fed',fed),('bls',bls)]}
        for f,name in futures.items():
            try:
                for r in f.result():rows[r['id']]=r
            except Exception as e:print(f'::warning::{name}: {diagnostic(e)}')
    result=list(rows.values())
    for r in result:
        if r['status']!='ok' or (r['id']!='unemp' and r['score'] is None):
            print(f'::warning::Signal {r["id"]}: {r["status"]}; no valid score' if r['id']!='unemp' else f'::warning::Signal {r["id"]}: {r["status"]}')
    return result
def main():
    rows=collect(); data={'generatedAt':datetime.now(timezone.utc).isoformat(),'indicators':rows,'demo':False}
    path=ROOT/'site'/'data.json';path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(f'Updated {sum(r["status"]=="ok" for r in rows)}/{len(rows)} indicators')
    print(f'MAGI: {sum(r["status"]=="ok" and r["score"] is not None and r["id"]!="unemp" for r in rows)}/6 scoring signals available')
if __name__=='__main__':main()
