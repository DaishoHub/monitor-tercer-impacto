"""Optional agenda/news update. No credentials; no changes to the risk index."""
import json, re, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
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
    req=urllib.request.Request(checked(url),headers={'User-Agent':'TercerImpacto/1.3 (noncommercial calendar)','Accept':'*/*'})
    with urllib.request.build_opener(SafeRedirect()).open(req,timeout=20) as r:
        checked(r.geturl()); b=r.read(LIMIT+1)
        if len(b)>LIMIT:raise ValueError('response too large')
        return b.decode('utf-8-sig')
def parse_ics(raw,today):
    if 'BEGIN:VCALENDAR' not in raw:raise ValueError('invalid ICS')
    raw=re.sub(r'\r?\n[ \t]','',raw);events=[]
    rules=[('employment situation','Reporte de empleo de EE. UU.','Nóminas, desempleo y salarios.'),('consumer price index','Inflación CPI de EE. UU.','Inflación al consumidor y expectativas de tasas.'),('producer price index','Inflación PPI de EE. UU.','Precios de producción y presiones de costos.'),('job openings and labor turnover','Vacantes y rotación laboral (JOLTS)','Demanda de trabajadores y fortaleza del empleo.'),('employment cost index','Costo del empleo (ECI)','Evolución de salarios y beneficios laborales.')]
    for part in re.findall(r'BEGIN:VEVENT\s*([\s\S]*?)END:VEVENT',raw):
        fields={}
        for l in part.splitlines():
            if ':' in l:
                k,v=l.split(':',1);fields[k]=v.strip()
        summary=fields.get('SUMMARY','').casefold()
        if fields.get('STATUS','').upper()=='CANCELLED':continue
        rule=next((r for r in rules if r[0] in summary),None)
        if not rule:continue
        start=next(((k,v) for k,v in fields.items() if k.split(';')[0]=='DTSTART'),None)
        if not start:continue
        k,v=start
        try:
            if re.fullmatch(r'\d{8}',v): d=datetime.strptime(v,'%Y%m%d').date();t='Hora por confirmar'
            else:
                if v.endswith('Z'):dt=datetime.strptime(v,'%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc).astimezone(NY)
                elif 'TZID=America/New_York' in k or 'TZID=US/Eastern' in k or 'TZID=' not in k:dt=datetime.strptime(v,'%Y%m%dT%H%M%S').replace(tzinfo=NY)
                else:continue
                d=dt.date();t=dt.strftime('%H:%M ET')
        except ValueError:continue
        if today<=d<=today+timedelta(days=60):events.append(dict(date=d.isoformat(),time=t,category='Macroeconomía',title=rule[1],why=rule[2],url='https://www.bls.gov/schedule/',status='scheduled',origin='automatic'))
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
        bls=pool.submit(lambda:parse_ics(get(BLS),today));news=pool.submit(lambda:parse_rss(get(RSS),today))
        try:
            auto=bls.result()
            if not auto:raise ValueError('no upcoming BLS events parsed')
            # Replace editorial BLS items only when the feed covers their title and calendar month.
            keys={(e['title'],e['date'][:7]) for e in auto}
            data['events']=[e for e in data['events'] if (e['title'],e['date'][:7]) not in keys]+auto
            data['blsStatus']='ok'
        except Exception as e:
            print('::warning::Calendar BLS: '+type(e).__name__);data['blsStatus']='unavailable'
        try:data['news']=news.result();data['newsStatus']='ok'
        except Exception as e:print('::warning::Calendar Fed RSS: '+type(e).__name__);data['newsStatus']='unavailable'
    data['generatedAt']=datetime.now(timezone.utc).isoformat();data['events'].sort(key=lambda e:(e['date'],e['time']))
    temp=PATH.with_suffix('.tmp');temp.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8');temp.replace(PATH)
    print('Calendar updated:',data['blsStatus'],data['newsStatus'])
if __name__=='__main__':main()
