"""Offline trend dashboard for synthetic monitored publication counts."""
import argparse,csv,io,json
from collections import defaultdict
from datetime import date,timedelta
from html import escape
from pathlib import Path

ALIASES={'heat-pumps':'heat pumps','heat-pump':'heat pumps','heating electrification':'heat pumps',
         'solar':'solar','solar power':'solar','tidal':'tidal','tidal generation':'tidal'}
SCOPES=('fictional alpha','fictional bravo','fictional charlie')
FIRST=date(2040,1,1)
FIELDS=('day','source','topic','matched','monitored')

def toy():
    for i in range(42):
        day=(FIRST+timedelta(days=i)).isoformat()
        for sx,s in enumerate(SCOPES):
            n=(300,180,120)[sx]*(3 if i>=28 and sx==0 else 1)*(2 if i%7 in (4,5) else 1)
            for topic in ('heat pumps','solar','tidal'):
                rate={'heat pumps':(.035 if 14<=i<28 else .01),
                      'solar':(.04 if i%7 in (4,5) else .01),'tidal':.003 if sx==0 else 0}[topic]
                alias=({'heat pumps':('heat-pumps','heating electrification'),'solar':('solar','solar power'),
                        'tidal':('tidal','tidal generation')}[topic][i%2])
                yield day,s,alias,int(n*rate+.5),n

def make_csv():
    b=io.StringIO();w=csv.writer(b,lineterminator='\n');w.writerow(FIELDS);w.writerows(toy());return b.getvalue()

def load(csv_text):
    rd=csv.DictReader(io.StringIO(csv_text))
    if tuple(rd.fieldnames or [])!=FIELDS: raise ValueError('invalid header')
    stock={};denoms={}
    for row in rd:
        if None in row or any(v is None for v in row.values()):raise ValueError('malformed CSV row')
        d,source,topic,m,n=(row[x] for x in FIELDS)
        d=date.fromisoformat(d)
        if topic not in ALIASES or not source.strip():raise ValueError('unknown topic or blank source')
        k=(d,source,ALIASES[topic]);m,n=int(m),int(n)
        if k in stock or not 0<=m<=n or n<=0: raise ValueError('duplicate topic-source-day or invalid counts')
        if (d,source) in denoms and denoms[d,source]!=n:raise ValueError('inconsistent source-day denominator')
        denoms[d,source]=n;stock[k]=m,n
    if not stock:raise ValueError('no data')
    return stock

def evaluate(stock, topic, sources, asof):
    window=[[asof-timedelta(days=i) for i in range(13,6,-1)],[asof-timedelta(days=i) for i in range(6,-1,-1)]]
    out={'asof':asof.isoformat(),'topic':topic,'periods':[[w[0].isoformat(),w[-1].isoformat()] for w in window],
         'selected_sources':list(sources),'source_evidence':[],'excluded_incomplete_sources':[]}
    for s in sources:
        rows=[[stock.get((d,s,topic)) for d in w] for w in window]
        if any(r is None for group in rows for r in group):
            out['excluded_incomplete_sources'].append(s);continue
        counts=[(sum(m for m,n in group),sum(n for m,n in group)) for group in rows]
        rates=[100*m/n for m,n in counts]
        out['source_evidence'].append({'source':s,'matches':[m for m,n in counts],'monitored':[n for m,n in counts],
                                       'percentage':rates,'delta_pp':rates[1]-rates[0]})
    es=out['source_evidence'];out['distinct_active_sources']=[sum(e['matches'][i]>0 for e in es) for i in (0,1)]
    m=[sum(e['matches'][i] for e in es) for i in (0,1)]
    n=[sum(e['monitored'][i] for e in es) for i in (0,1)]
    out.update(matches=m,monitored=n,pooled_pct=[100*a/b if b else None for a,b in zip(m,n)],
               balanced_pct=[sum(e['percentage'][i] for e in es)/len(es) if es else None for i in (0,1)],
               signal='low_evidence')
    if len(es)<2 or min(n)<500 or max(m)<20 or max(out['distinct_active_sources'])<2: return out
    delta=sum(e['delta_pp'] for e in es)/len(es); pos=sum(e['delta_pp']>=.8 for e in es); neg=sum(e['delta_pp']<=-.8 for e in es)
    out.update(delta_pp=delta,concordant_sources={'up':pos,'down':neg},signal='stable')
    if delta>=.8 and pos>=2 and out['distinct_active_sources'][1]>=2:out['signal']='up'
    if delta<=-.8 and neg>=2 and out['distinct_active_sources'][0]>=2:out['signal']='down'
    if abs(delta)>=.8 and out['signal']=='stable': out['signal']='mixed_sources'
    return out

def analyze(stock,ts,sources,start,end):
    series=[]; old={}
    for i in range((end-start).days+1):
        d=start+timedelta(days=i)
        for t in ts:
            x=evaluate(stock,t,sources,d); sign=x['signal']
            x['reversal']=sign in {'up','down'} and old.get(t) not in (None,sign)
            if sign in {'up','down'}:old[t]=sign
            series.append(x)
    return {'scope':'Synthetic publication share only. Not public opinion, causal effect or live monitoring.',
            'rule':'Two consecutive nonoverlapping 7-day windows; complete same-source panel; equal weight per source; directional agreement from at least two sources; the fixed thresholds are heuristic.',
            'thresholds':{'min_complete_sources':2,'min_articles_each_window':500,'min_matched_in_either_window':20,'min_abs_delta_pp':.8},
            'series':series}

def render(r):
    esc=lambda x:escape(str(x))
    def row(x):
        p=['%.3f%%'%n if n is not None else 'Unavailable' for n in x['balanced_pct']]
        return '<tr>'+''.join('<td>'+esc(v)+'</td>' for v in [x['asof'],x['topic'],*p,
          '/'.join(map(str,x['matches'])),'/'.join(map(str,x['monitored'])),len(x['source_evidence']),
          ', '.join(x['excluded_incomplete_sources']) or 'None',x['signal'], 'Yes' if x['reversal'] else 'No'])+'</tr>'
    headers=['As of','Topic','Previous share','Current share','Matches prev/current','Monitored prev/current','Complete sources','Excluded sources','Change','Reversal']
    h=''.join('<th scope="col">'+esc(x)+'</th>' for x in headers)
    return ("<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>M01 Trend Tracker</title><style>body{font:1rem/1.5 system-ui;color:#172033;margin:auto;padding:1rem;max-width:80rem}"
            "td,th{border-bottom:1px solid #64748b;text-align:left;padding:.4rem}section{overflow:auto}section:focus{outline:2px solid #1d4ed8}</style>"
            "<main><h1>M01 · Synthetic source trends</h1><p>"+esc(r['scope'])+"</p><p>"+esc(r['rule'])+
            "</p><section tabindex='0' aria-label='Scrollable trend table'><table><caption>Paired weekly source panels</caption><thead><tr>"+h+
            "</tr></thead><tbody>"+''.join(row(x) for x in r['series'])+"</tbody></table></section><p>See report.json for exact dates and per-source evidence.</p></main></html>\n")

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',type=Path);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--topic',choices=sorted(set(ALIASES.values())));p.add_argument('--source',action='append')
    p.add_argument('--start',type=date.fromisoformat);p.add_argument('--end',type=date.fromisoformat)
    a=p.parse_args()
    try:
        st=load(a.input.read_text(encoding='utf-8') if a.input else make_csv())
        dates={k[0] for k in st}; ss=sorted({k[1] for k in st}); src=sorted(set(a.source or ss))
        if not set(src)<=set(ss):raise ValueError('unknown source filter')
        start=a.start or min(dates)+timedelta(days=13);end=a.end or max(dates)
        if not min(dates)+timedelta(days=13)<=start<=end<=max(dates) or (end-start).days>365:
            raise ValueError('date range outside available support or longer than 366 days')
        rep=analyze(st,[a.topic] if a.topic else sorted(set(ALIASES.values())),src,start,end)
        a.output.mkdir(parents=True,exist_ok=False)
        (a.output/'report.json').write_text(json.dumps(rep,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        (a.output/'report.html').write_text(render(rep),encoding='utf-8')
    except (ValueError,OSError) as ex:p.error(str(ex))
if __name__=='__main__':main()
