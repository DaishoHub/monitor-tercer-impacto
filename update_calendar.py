"""Optional agenda/news update. No credentials; no changes to the risk index."""
import json, re, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from calendar import month_name
from urllib.error import HTTPError
from pathlib import Path
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parent
PATH=ROOT/'site'/'calendar.json'
NY=ZoneInfo('America/New_York')
HOSTS={'www.bls.gov','www.federalreserve.gov'}
LIMIT=2*1024*1024
BLS='https://www.bls.gov/schedule/news_release/bls.ics'
RSS='https://www.federalreserve.gov/feeds/press_monetary.xml'
def checked(url):
    p=urllib.parse.urlsplit(url)
    if p.scheme!='https' or p.hostname not in HOSTS or p.username or p.password or p.port not in (None,443):raise ValueError('source not allowed')
    return url
class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return super().redirect_request(req,fp,code,msg,headers,checked(newurl))
def get(url):
    req=urllib.request.Request(checked(url),headers={'User-Agent':'TercerImpacto/1.3.1 (noncommercial calendar)','Accept':'*/*'})
    with urllib.request.build_opener(SafeRedirect()).open(req,timeout=20) as r:
        checked(r.geturl()); b=r.read(LIMIT+1)
        if len(b)>LIMIT:raise ValueError('response too large')
        return b.decode('utf-8-sig')
RULES=[('employment situation','Reporte de empleo de EE. UU.','Nóminas, desempleo y salarios.'),('consumer price index','Inflación CPI de EE. UU.','Inflación al consumidor y expectativas de tasas.'),('producer price index','Inflación PPI de EE. UU.','Precios de producción y presiones de costos.'),('job openings and labor turnover','Vacantes y rotación laboral (JOLTS)','Demanda de trabajadores y fortaleza del empleo.'),('employment cost index','Costo del empleo (ECI)','Evolución de salarios y beneficios laborales.')]

def parse_ics(raw,today):
    if 'BEGIN:VCALENDAR' not in raw:raise ValueError('invalid ICS')
    raw=re.sub(r'\r?\n[ \t]','',raw);events=[]

    for part in re.findall(r'BEGIN:VEVENT\s*([\s\S]*?)END:VEVENT',raw):
        fields={}
        for l in part.splitlines():
            if ':' in l:
                k,v=l.split(':',1);fields[k]=v.strip()
        summary=fields.get('SUMMARY','').casefold()
        if fields.get('STATUS','').upper()=='CANCELLED':continue
        rule=next((r for r in RULES if r[0] in summary),None)
        if not rule:continue
        start=next(((k,v) for k,v in fields.items() if k.split(';')[0]=='DTSTART'),None)
        if not start:continue
        k,v=start
        try:
            if re.fullmatch(r'\d{8}',v): d=datetime.strptime(v,'%Y%m%d').date();t='Hora por confirmar'
            else:
                if v.endswith('Z'):dt=datetime.strptime(v,'%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc).astimezone(NY)
                elif 'TZID=America/New_York' in k or 'TZID=US/Eastern' in k or 'TZID=Eastern Standard Time' in k or 'TZID=' not in k:dt=datetime.strptime(v,'%Y%m%dT%H%M%S').replace(tzinfo=NY)
                else:continue
                d=dt.date();t=dt.strftime('%H:%M ET')
        except ValueError:continue
        if today<=d<=today+timedelta(days=60):events.append(dict(date=d.isoformat(),time=t,category='Macroeconomía',title=rule[1],why=rule[2],url='https://www.bls.gov/schedule/',status='scheduled',origin='automatic'))
    return list({(e['date'],e['title']):e for e in events}.values())
class ScheduleRows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows=[]; self.row=None; self.cell=None
    def handle_starttag(self,tag,attrs):
        if tag=='tr': self.row=[]; self.cell=None
        elif tag in ('td','th') and self.row is not None: self.cell=[]
        elif tag=='br' and self.cell is not None: self.cell.append(' ')
    def handle_data(self,data):
        if self.cell is not None: self.cell.append(data)
    def handle_endtag(self,tag):
        if tag in ('td','th') and self.cell is not None and self.row is not None:
            self.row.append(' '.join(' '.join(self.cell).split())); self.cell=None
        elif tag=='tr' and self.row is not None:
            self.rows.append(self.row); self.row=None; self.cell=None

def parse_month(raw,year,month,today,url):
    parser=ScheduleRows(); parser.feed(raw); parser.close()
    events=[]; recognized=0
    for row in parser.rows:
        if len(row)!=3: continue
        m=re.fullmatch(r'(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})',row[0],re.I)
        if not m: continue
        month_text,day,y=m.groups()
        if month_text.casefold()!=month_name[month].casefold() or int(y)!=year: continue
        try: d=date(year,month,int(day))
        except ValueError: continue
        recognized+=1
        rule=next((r for r in RULES if r[0] in row[2].casefold()),None)
        if not rule or not today<=d<=today+timedelta(days=60): continue
        try: t=datetime.strptime(row[1].upper(),'%I:%M %p').strftime('%H:%M ET')
        except ValueError: t='Hora por confirmar'
        events.append(dict(date=d.isoformat(),time=t,category='Macroeconomía',title=rule[1],why=rule[2],url=url,status='scheduled' if t!='Hora por confirmar' else 'tentative',origin='automatic'))
    if not recognized: raise ValueError('no recognized rows in monthly BLS table')
    return events

def reason(e):
    if isinstance(e,HTTPError): return 'HTTP '+str(e.code)
    if isinstance(e,ValueError) and str(e) in ('invalid ICS','no upcoming BLS events parsed','no recognized rows in monthly BLS table','source not allowed','response too large','monthly BLS fallback incomplete'): return str(e)
    return type(e).__name__

def collect_bls(today):
    try:
        auto=parse_ics(get(BLS),today)
        if not auto: raise ValueError('no upcoming BLS events parsed')
        print('Calendar BLS: OK (ICS)'); return auto
    except Exception as e:
        print('Calendar BLS ICS: '+reason(e)+'; trying monthly tables')
    end=today+timedelta(days=60); m=today.replace(day=1); events=[]
    while m<=end:
        url=f'https://www.bls.gov/schedule/{m.year}/{m.month:02d}_sched_list.htm'
        try: events.extend(parse_month(get(url),m.year,m.month,today,url))
        except Exception as e:
            print(f'Calendar BLS {m:%Y-%m}: '+reason(e)); raise ValueError('monthly BLS fallback incomplete') from e
        m=(m.replace(day=28)+timedelta(days=4)).replace(day=1)
    if not events: raise ValueError('no upcoming BLS events parsed')
    print('Calendar BLS: OK (monthly tables)')
    return list({(e['date'],e['title']):e for e in events}.values())

def parse_rss(raw,today):
    if re.search(r'<!\s*(DOCTYPE|ENTITY)',raw,re.I):raise ValueError('XML declarations prohibited')
    root=ET.fromstring(raw); out=[]
    for item in root.findall('./channel/item')[:50]:
        try:
            title=' '.join((item.findtext('title') or '').split());url=checked(item.findtext('link') or '');d=parsedate_to_datetime(item.findtext('pubDate') or '')
            if d.tzinfo is None:continue
            day=d.astimezone(NY).date()
            if title and len(title)<=300 and today-timedelta(days=30)<=day<=today:out.append(dict(date=day.isoformat(),title=title,url=url))
        except (ValueError,TypeError,OverflowError):continue
    if root.tag!='rss':raise ValueError('unexpected RSS format')
    return sorted(out,key=lambda e:e['date'],reverse=True)[:12]
def main():
    data=json.loads(PATH.read_text()); today=datetime.now(NY).date()
    data['events']=[e for e in data['events'] if e['origin']=='editorial'];data['news']=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        bls=pool.submit(collect_bls,today);news=pool.submit(lambda:parse_rss(get(RSS),today))
        try:
            auto=bls.result()
            if not auto:raise ValueError('no upcoming BLS events parsed')
            # Replace editorial BLS items only when the feed covers their title and calendar month.
            keys={(e['title'],e['date'][:7]) for e in auto}
            data['events']=[e for e in data['events'] if (e['title'],e['date'][:7]) not in keys]+auto
            data['blsStatus']='ok'
        except Exception as e:
            print('::warning::Calendar BLS: '+reason(e));data['blsStatus']='unavailable'
        try:data['news']=news.result();data['newsStatus']='ok'
        except Exception as e:print('::warning::Calendar Fed RSS: '+type(e).__name__);data['newsStatus']='unavailable'
    data['generatedAt']=datetime.now(timezone.utc).isoformat();data['events'].sort(key=lambda e:(e['date'],e['time']))
    temp=PATH.with_suffix('.tmp');temp.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8');temp.replace(PATH)
    print('Calendar updated:',data['blsStatus'],data['newsStatus'])
if __name__=='__main__':main()
