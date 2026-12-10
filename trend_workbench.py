"""Loopback-only metadata trend explorer with no in-browser network acquisition."""
import argparse
import csv
from html import escape
from http.server import BaseHTTPRequestHandler,HTTPServer
import json
import re
from pathlib import Path
from urllib.parse import parse_qs

import archive_report
import trend_coverage as coverage
import fetch_metadata
import osti_metadata
import official_comparison
import seasonal_alerts

SEASONAL_DEMO=Path(__file__).resolve().parent/"fixtures"/"fictional-seasonal.csv"

POLICY="default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
FIELDS=set(coverage.DEFAULT)|{"mode","data","sources","terms","output"}
SCRIPT=b"""'use strict';
const pick=document.querySelector('#pick'), input=document.querySelector('#data'), mode=document.querySelector('#mode');
const status=document.querySelector('#file-status');
pick.hidden=false;
pick.addEventListener('change', async () => {
  const file=pick.files[0]; if(!file)return;
  input.value=''; mode.value='upload';
  if(file.size>262144){status.textContent='CSV exceeds 256 KiB.';return;}
  try {
    const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
    if(pick.files[0]===file){input.value=text;status.textContent='Source metadata loaded locally.';}
  } catch(_){status.textContent='Choose a UTF-8 CSV.';}
});"""
CSS = """
[hidden]{display:none!important}
*{box-sizing:border-box}body{max-width:74rem;margin:auto;padding:clamp(.85rem,3vw,2rem);background:#f5f3ed;color:#302824;font:1rem/1.53 system-ui}
header,section,form{background:white;border:1px solid #baa995;border-radius:1rem;padding:clamp(.85rem,3vw,1.75rem);margin-bottom:1rem}
header{background:#4b301f;color:#fff}header a{color:#ffe4bc}a{color:#653c21}h1,h2,p{margin:.35rem 0 .75rem;overflow-wrap:anywhere}
h1{font-size:clamp(1.6rem,4vw,2.8rem);line-height:1.16}.eyebrow{text-transform:uppercase;letter-spacing:.13em;font-size:.82rem}
label{display:block;margin:.5rem 0 .15rem;font-weight:700}input,textarea,select,button{font:inherit;max-width:100%;padding:.45rem;border:1px solid #7e6655;border-radius:.35rem}
textarea,input[type=file]{width:100%;min-width:0;display:block}.controls{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,14rem),1fr));gap:.5rem 1rem}
.buttons,.cards{display:flex;gap:.65rem;flex-wrap:wrap;margin:1rem 0}.card{flex:1 1 12rem;background:#f8ede2;border-radius:.55rem;padding:.8rem}.card strong{display:block;font-size:1.55rem}
button{background:#78472c;color:#fff;font-weight:700;min-height:2.65rem}
:focus-visible{outline:3px solid #8c482c;outline-offset:3px}.error{color:#941c35;border-left:4px solid;padding:.45rem}
.scroll{overflow:auto;max-width:100%}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
td,th{border-bottom:1px solid #baa995;text-align:left;padding:.5rem;overflow-wrap:anywhere}caption{text-align:left;font-weight:700}
.bar{display:grid;grid-template-columns:minmax(0,9rem) 1fr auto;gap:.5rem;align-items:center;margin:.4rem 0}
progress{width:100%;height:1rem;accent-color:#78472c}code{overflow-wrap:anywhere}
"""


RESULT_SCRIPT=b"""'use strict';
const trigger=document.querySelector('#save-comparison');
const receipt=document.querySelector('#comparison-evidence');
const status=document.querySelector('#download-status');
trigger.hidden=false;
trigger.addEventListener('click',()=>{
  const exact=receipt.value;
  const url=URL.createObjectURL(new Blob([exact],{type:'application/json'}));
  const a=document.createElement('a');
  a.href=url;a.download=trigger.dataset.filename || 'M01-comparison.json';
  document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
  status.textContent='Download requested for this displayed result.';
});
"""


def exact_result(result, rendered, filename="M01-comparison.json", title="Official sources"):
    # The same serialized JSON survives HTML parsing byte-for-byte (including
    # newlines); textarea escaping prevents captured titles from becoming HTML.
    payload=escape(json.dumps(result,indent=2,allow_nan=False)+"\n",quote=True)
    comparison=filename=="M01-comparison.json"
    kind="comparison" if comparison else "alert report"
    context="windows, local filter, data provenance, and generated time" if comparison else "dates, cutoff, source provenance and both alert baselines"
    controls=(f'<section><h2>Keep this {kind}</h2><p>Save the displayed {context}. This does not run a new query or re-analyze the sources.</p>'
              f'<textarea hidden id="comparison-evidence" aria-label="Exact displayed evidence">{payload}</textarea>'
              f'<button id="save-comparison" type="button" data-filename="{escape(filename,quote=True)}" hidden>Download this exact {kind}</button>'
              '<p id="download-status" role="status"></p><noscript><p>Enable local scripts for the one-click download, or submit the same form settings for a new JSON result.</p></noscript></section>')
    return page(title,rendered.replace("</header>","</header>"+controls,1),script_path="/result-download.js")

def official_result(result):
    return exact_result(result,official_comparison.render(result))


def page(title,b,*,form_script=False,script_path=None):
    local_script=script_path or ("/workbench.js" if form_script else None)
    js=f'<script src="{local_script}" defer></script>' if local_script else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} · M01</title><style>{CSS}</style>{js}</head><body><main>{b}</main></body></html>"""


def notices(messages):
    return "".join(f'<p class="error" role="status">{escape(m)}</p>' for m in messages)


def form(snapshot=None,error="",dual=False,retained=None,startup=()):
    modes=([("official","Compare verified Federal Register and DOE OSTI captures separately")] if dual else [])
    if snapshot:modes.append(("snapshot","Verified Federal Register metadata snapshot"))
    modes.extend([("demo","Fictional two-source coverage demo"),("upload","My authorized metadata CSV")])
    retained=retained or {}
    selected=retained.get("mode")
    if selected not in dict(modes):selected=modes[0][0]
    opt="".join(f'<option value="{k}"'+(' selected' if k==selected else '')+f'>{label}</option>' for k,label in modes)
    note=f'<p class="error" role="alert" tabindex="-1" autofocus>{escape(error)}</p>' if error else ""
    defaults=dict(coverage.DEFAULT)
    if snapshot:
        lo,hi=(fetch_metadata.period(snapshot[k]) for k in ("publication_start","publication_end"))
        span=(hi-lo).days+1
        if span>=2:
            first=(lo+(hi-lo)//2)
            second=first+coverage.timedelta(days=1)
            defaults=dict(base_start=lo.isoformat(),base_end=first.isoformat(),comp_start=second.isoformat(),comp_end=hi.isoformat())
    for k,v in retained.items():
        if k in defaults and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",v):
            defaults[k]=v
    dates="".join(f'<div><label for="{key}">{label}</label><input id="{key}" name="{key}" value="{defaults[key]}" type="date" required></div>'
        for key,label in (("base_start","Baseline starts"),("base_end","Baseline through"),
                          ("comp_start","Comparison starts"),("comp_end","Comparison through")))
    return page("Source Trend Workbench",f"""
<header><p class="eyebrow">M01 / Public-source coverage</p><h1>Source Trend Workbench</h1>
<p>Compare uniquely indexed items across two calendar windows. Keep changes in source coverage separate from changes in the material observed.</p>
<a href="/seasonal">Review seasonal alerts</a> · <a href="/archive">Open the preserved Federal Register aggregate archive</a></header>
{notices(startup)}
<form method="post" action="/compare">
<h2>1 · Load a bounded source corpus</h2>{note}
<label for="mode">Dataset</label><select id="mode" name="mode">{opt}</select>
<label for="pick">Choose local CSV</label><input id="pick" type="file" accept=".csv,text/csv" hidden><p id="file-status" role="status"></p>
<label for="data">Or paste metadata CSV for My authorized metadata CSV</label><textarea id="data" name="data" rows="3"></textarea>
<p>Header: <code>{','.join(fetch_metadata.FIELDS)}</code>. UTF-8 and 256 KiB maximum.
Use article rows only for metadata you can share. Optional coverage rows have day/source and blank article fields;
they are operator declarations of complete acquisition for that source on that day, not extracted coverage.
Keep CSV blank for archived snapshots or the built-in demo; they never merge with supplied CSV. Invalid submissions do not echo your source file.</p>
<h2>2 · Select the source, topic and windows</h2><div class="controls">
<div><label for="sources">Comma-separated source labels (blank: all)</label><input id="sources" name="sources" maxlength="500"></div>
<div><label for="terms">Local filter on already captured titles and topic/type metadata (blank: all)</label><input id="terms" name="terms" maxlength="80"></div>
{dates}</div>
<p>Windows cannot overlap; a rate change requires complete cover and matching weekday composition. Matching is case-insensitive on each local search term. The optional official sources use different upstream criteria and are never pooled. Use a blank source filter in the two-source view. A local keyword narrows captured metadata; it does not run a new provider query or update a source receipt.</p>
<div class="buttons"><button name="output" value="view">Compare coverage</button>
<button name="output" value="json">Download comparison JSON</button></div>
<p>Works locally. The browser never searches other sites. Output includes source links and article metadata, so share it only when authorized.</p></form>""",form_script=True)



def season_form(snapshot=None,error="",dual=False,retained=None,startup=()):
    modes=[("demo","Independent fictional seasonal replay"),("upload","My authorized metadata CSV")]
    if snapshot:
        modes.append(("snapshot","Verified Federal Register snapshot"))
    if dual:
        modes.append(("official","Verified Federal Register and DOE OSTI separately"))
    retained=retained or {}
    selected=retained.get("mode","demo")
    opt="".join(f'<option value="{value}"'+(' selected' if value==selected else '')+f'>{label}</option>' for value,label in modes)
    note=f'<p class="error" role="alert" tabindex="-1" autofocus>{escape(error)}</p>' if error else ""
    def field(key,label,kind):
        v=retained.get(key,seasonal_alerts.DEFAULT.get(key,"tidal" if key=="terms" else ""))
        v=v if len(v)<=500 else ""
        required='' if key in ("training_through","terms","sources") else ' required'
        return (f'<div><label for="{key}">{label}</label><input id="{key}" name="{key}" value="{escape(v,quote=True)}" '
                f'type="{kind}"{required}></div>')
    dates="".join(field(k,label,"date") for k,label in (("start","First displayed date"),("end","Last displayed date"),
            ("as_of","Publication-day cutoff"),("training_through","Frozen reference through (optional)")))
    numbers="".join(field(k,label,"number") for k,label in (("lookback","Lookback weeks (2–8)"),
            ("minimum_prior","Minimum prior weekdays (2–8)"),("excess","Minimum count above median (1–30)")))
    snapshot_text=(f'<p>Verified official publication dates: {escape(snapshot["publication_start"])} to '
                   f'{escape(snapshot["publication_end"])}. Edit dates and clear the fictional local keyword to use this capture.</p>'
                   if snapshot else "")
    return page("Seasonal alert workbench",f"""
<header><p class="eyebrow">M01 / Weekday seasonality</p><h1>Seasonal alert workbench</h1>
<p>Compare a prior-weekday baseline with an unadjusted prior median. Missing coverage and limited history never turn into measured zero.</p>
<a href="/">Return to coverage comparison</a></header>{notices(startup)}
<form action="/seasonal" method="post"><h2>1 · Choose a coverage corpus</h2>{note}
<label for="mode">Dataset</label><select id="mode" name="mode">{opt}</select>{snapshot_text}
<label for="pick">Choose local CSV</label><input id="pick" type="file" accept=".csv,text/csv" hidden>
<p id="file-status" role="status"></p>
<label for="data">Or paste authorized metadata CSV</label><textarea name="data" id="data" rows="3"></textarea>
<p>Use the same CSV columns and coverage declarations as the primary comparison. Keep CSV empty for the fixture and snapshots. Official indexes use different denominators; never add their counts.</p>
<h2>2 · Choose when to evaluate</h2><div class="controls">{dates}{numbers}
{field("sources","Exact comma-separated source labels (optional; leave blank for both official indexes)","text")}
{field("terms","Local title/topic keywords (optional)","text")}</div>
<p>A fixed reference must end before the displayed dates; leave blank to use a rolling prior reference. The cutoff applies to the supplied publication days, not first-publication vintage. Use a verified capture for real evidence.</p>
<div class="buttons"><button name="output" value="view">Review alerts</button><button name="output" value="json">Download alert JSON</button></div>
</form>""",form_script=True)


def render(r):
    a,b=(r[k] for k in ("baseline","comparison"))
    max_hits=max(1,a["hits"],b["hits"])
    delta=r["change_in_unique_matches_per_day"]
    note=(f'<strong>{delta["decimal"]:+.3f}</strong> distinct matches/day ({delta["exact"]} exact; {delta["raw_count_change"]:+} items).'
          if delta else '<strong>Unavailable</strong> · '+coverage.blockers(r))
    rec=r["source_receipt"]
    prov=(f'<p>FederalRegister.gov upstream search: <strong>{escape(rec["topic"])}</strong>; projected metadata '
          f'{rec["metadata_rows"]} of {rec["index_total"]} index hits from its stated publication range; retrieved '
          f'{escape(rec["retrieved_utc"])}. <a href="{escape(rec["query_url"])}" rel="noreferrer">Official search receipt URL</a>. '
          f'An upstream match is not evidence that the phrase appears in a document title or supports a conclusion.</p>'
          if rec else '<p>Dates and completeness are declared by the local CSV operator. The app cannot verify external coverage.</p>')
    sections=[]
    for role,item in (("Baseline",a),("Comparison",b)):
        dayrows="".join(f'<tr><th scope="row">{q["day"]}</th><td>{q["listed_hits"]}</td><td>'
                        f'{q["known_total"] if q["known_total"] is not None else "Unknown"}</td></tr>' for q in item["by_day"])
        source="".join(f'<tr><th scope="row">{escape(k)}</th><td>{x["hits"]}</td>'
                       f'<td>{x["days_with_declared_coverage"]}</td></tr>' for k,x in item["sources"].items())
        evidence=[]
        for e in item["evidence"]:
            title=escape(e["title"])
            title=f'<a href="{escape(e["url"])}" rel="noopener noreferrer">{title}</a>' if e["url"] else title
            evidence.append(f'<li>{e["day"]} · {escape(e["source"])} · {escape(e["topics"])} · {title}</li>')
        sections.append(f'''<section><h2>{role} · {item["start"]} to {item["end"]}</h2>
<div class="scroll" role="region" tabindex="0" aria-label="{role} source coverage"><table><caption>Source completeness</caption>
<thead><tr><th scope="col">Source</th><th scope="col">Source-local distinct matches</th><th scope="col">Complete source days</th></tr></thead>
<tbody>{source}</tbody></table></div>
<details><summary>Daily counts with missingness</summary><div class="scroll" role="region" tabindex="0" aria-label="{role} daily count table"><table>
<caption>Unique representatives attributed to their first observed day within this window</caption><thead><tr>
<th scope="col">Day</th><th scope="col">Listed matches</th><th scope="col">Known count</th></tr></thead><tbody>{dayrows}</tbody></table></div></details>
<details><summary>Source evidence ({item["evidence_list_count"]} of {item["hits"]})</summary>
<ul>{"".join(evidence) or "<li>No matching metadata was listed.</li>"}</ul></details></section>''')
    bars="".join(f'<div class="bar"><span>{name}</span><progress aria-label="{name} listed distinct matches" max="{max_hits}" value="{item["hits"]}"></progress><strong>{item["hits"]}</strong></div>'
                 for name,item in (("Baseline",a),("Comparison",b)))
    filt=escape(r["local_filter"]) or "all listed metadata"
    return page("Coverage Comparison",f"""
<header><p class="eyebrow">M01 / {escape(r["source_mode"])}</p><h1>Coverage comparison</h1>
<p>Local filter: {filt} · sources: {escape(", ".join(r["sources"]))}</p>
<a href="/">Choose another topic, source or range</a></header>
<section><h2>Matched source evidence</h2>{bars}
<div class="cards"><div class="card">Baseline known days<strong>{a["complete_days"]}/{a["duration_days"]}</strong></div>
<div class="card">Comparison known days<strong>{b["complete_days"]}/{b["duration_days"]}</strong></div></div>
<p>Comparable change: {note}</p><p>The bars show listed distinct matches, which are lower bounds on days with incomplete coverage.
Within each window, an explicit canonical ID or exact normalized link merges syndication. Source-local totals are not additive across sources.
A document can appear once per window. If a matching identity is listed in both windows, the rate change is withheld; the app cannot resolve the publication date from these rows. Unlinked reprints are not inferred.</p></section>
{"".join(sections)}
<section><h2>Provenance and limits</h2>{prov}
<p>{escape(r["interpretation"])} Two windows do not establish seasonality or a persistent trend. The local CSV digest is
<code>{r["coverage_declared"]["input_sha256"]}</code>. Removed exact within-source duplicates: {r["coverage_declared"]["duplicate_rows"]}.</p></section>""")


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.request.settimeout(7)

    def log_message(self,*_):
        pass

    def reply(self,s,body,mime="text/html; charset=utf-8",filename=None):
        b=body if isinstance(body,bytes) else body.encode()
        self.send_response(s)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(b)))
        self.send_header("Content-Security-Policy",POLICY)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        if filename:
            self.send_header("Content-Disposition",f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(b)

    def allowed(self):
        host=f"127.0.0.1:{self.server.server_port}"
        if (self.headers.get_all("Host")!=[host] or
            (self.headers.get_all("Origin") or []) not in ([],[f"http://{host}"]) or
            self.headers.get("Sec-Fetch-Site")=="cross-site"):
            self.reply(403,"Use the exact localhost address; cross-origin requests are denied.")
            return False
        return True

    def do_GET(self):
        if not self.allowed(): return
        if self.path=="/":
            self.reply(200,form(self.server.source[1] if self.server.source else None,dual=bool(self.server.osti),startup=self.server.startup))
        elif self.path=="/seasonal":
            self.reply(200,season_form(self.server.source[1] if self.server.source else None,dual=bool(self.server.osti),startup=self.server.startup))
        elif self.path=="/archive":
            r=archive_report.report("jan-2024","jan-2025",("all","rule","proposed-rule"))
            self.reply(200,archive_report.emit_html(r))
        elif self.path=="/result-download.js":
            self.reply(200,RESULT_SCRIPT,"text/javascript; charset=utf-8")
        elif self.path=="/workbench.js":
            self.reply(200,SCRIPT,"text/javascript; charset=utf-8")
        else:
            self.reply(404,"Not found.")

    def do_POST(self):
        if not self.allowed():return
        if self.path not in ("/compare","/seasonal"):
            self.reply(404,"Not found.")
            return
        n=self.headers.get_all("Content-Length") or []
        if (self.headers.get_content_type()!="application/x-www-form-urlencoded" or len(n)!=1
            or not n[0].isascii() or not n[0].isdigit() or len(n[0])>7 or self.headers.get("Transfer-Encoding")
            or self.headers.get("Content-Encoding")):
            self.reply(415,"Expected the local form.")
            return
        size=int(n[0])
        if size>800_000:
            self.reply(413,"Form exceeds the request cap.")
            return
        prior=self.server.source[1] if self.server.source else None
        f={}
        season=self.path=="/seasonal"
        names=seasonal_alerts.FIELDS if season else FIELDS
        renderer=season_form if season else form
        try:
            raw=self.rfile.read(size)
            if len(raw)!=size:
                raise ValueError("Incomplete form.")
            q=parse_qs(raw.decode("ascii"),keep_blank_values=True,strict_parsing=True,max_num_fields=len(names),
                       encoding="utf-8",errors="strict")
            if set(q)!=names or any(len(v)!=1 for v in q.values()):
                raise ValueError("Use the supplied form fields.")
            f={k:v[0] for k,v in q.items()}
            if f["output"] not in ("view","json") or f["mode"] not in ("demo","snapshot","upload","official"):
                raise ValueError("Choose a supported dataset or output.")
            if f["mode"]!="upload" and f["data"].strip():
                raise ValueError("Clear the CSV field to use the selected saved source, or choose My authorized metadata CSV and reattach it.")
            rec=None
            if season:
                if f["mode"]=="official":
                    official_comparison.validate_pair(self.server.source,self.server.osti)
                    if f["sources"]:
                        raise ValueError("Leave sources blank when reviewing both official indexes independently.")
                    items=[(*data,label) for data,label in zip((self.server.source,self.server.osti),official_comparison.LABELS)]
                elif f["mode"]=="snapshot":
                    if not prior:
                        raise ValueError("No verified Federal Register snapshot was loaded.")
                    items=[(*self.server.source,official_comparison.LABELS[0])]
                elif f["mode"]=="demo":
                    items=[(SEASONAL_DEMO.read_bytes(),None,"Fictional seasonal replay")]
                else:
                    items=[(f["data"].encode(),None,"Authorized local CSV")]
                r=seasonal_alerts.analyze(items,f)
            elif f["mode"]=="official":
                r=official_comparison.compare(self.server.source,self.server.osti,f)
            elif f["mode"]=="snapshot":
                if not prior:
                    raise ValueError("No verified refresh snapshot was loaded.")
                blob,rec=self.server.source
                mode="Verified Federal Register index metadata"
            elif f["mode"]=="demo":
                blob,mode=coverage.DEMO.read_bytes(),"Fictional source coverage"
            else:
                blob,mode=f["data"].encode(),"Operator-authorized metadata CSV"
            if not season and f["mode"]!="official":
                r=coverage.analyze(blob,f,mode,rec)
        except (UnicodeError,csv.Error):
            self.reply(422,renderer(prior,"Check UTF-8 or metadata CSV syntax.",dual=bool(self.server.osti),retained=f,startup=self.server.startup))
            return
        except ValueError as e:
            self.reply(422,renderer(prior,str(e),dual=bool(self.server.osti),retained=f,startup=self.server.startup))
            return
        except (OSError,TimeoutError):
            return
        if f["output"]=="json":
            self.reply(200,json.dumps(r,indent=2,allow_nan=False)+"\n","application/json; charset=utf-8", "M01-seasonal.json" if season else "M01-comparison.json")
        elif season:
            self.reply(200,exact_result(r,seasonal_alerts.format_result(r),"M01-seasonal.json","Seasonal alerts"))
        else:
            self.reply(200,official_result(r) if f["mode"]=="official" else render(r))


def server(port,source=None,osti=None,startup=()):
    if osti:
        official_comparison.validate_pair(source,osti)
    s=HTTPServer(("127.0.0.1",port),Handler)
    s.source=source
    s.osti=osti
    s.startup=startup
    return s


def restore_capture(loader, primary, fallback, label):
    """Try only the two explicitly supplied local directories, without network."""
    if not (primary or fallback):
        return None, ()
    notes=[]
    for path,kind in ((primary,"primary"),(fallback,"last-known-good")):
        if path is None:
            continue
        try:
            result=loader(path)
        except (OSError,ValueError,KeyError,TypeError):
            notes.append(f"{label} {kind} capture failed local verification. It was not loaded.")
            continue
        if kind=="last-known-good":
            notes.append(f"{label} is using the explicitly selected last-known-good archive, not the failed primary or live data.")
        return result,tuple(notes)
    return None,tuple(notes+[f"{label} is unavailable; only explicitly chosen remaining sources can be reviewed."])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",type=int,default=0)
    p.add_argument("--snapshot",type=Path,help="Retained verified Federal Register capture directory")
    p.add_argument("--osti-snapshot",type=Path,help="Verified DOE OSTI capture with matching topic and span")
    p.add_argument("--fallback-snapshot",type=Path,help="Explicit verified last-known-good Federal Register capture")
    p.add_argument("--fallback-osti-snapshot",type=Path,help="Explicit verified last-known-good DOE OSTI capture")
    a=p.parse_args()
    try:
        if not 0<=a.port<=65535:
            raise ValueError("Invalid port.")
        src,fr_note=restore_capture(coverage.snapshot,a.snapshot,a.fallback_snapshot,"Federal Register")
        osti,osti_note=restore_capture(osti_metadata.snapshot,a.osti_snapshot,a.fallback_osti_snapshot,"DOE OSTI")
        notes=fr_note+osti_note
        if osti:
            try:
                official_comparison.validate_pair(src,osti)
            except ValueError:
                notes+=("Two-index review is unavailable: verified topics or publication spans did not match; snapshots were not combined.",)
                osti=None
        with server(a.port,src,osti,notes) as s:
            print(f"Open http://127.0.0.1:{s.server_port}/ (Ctrl+C stops)",flush=True)
            try:s.serve_forever()
            except KeyboardInterrupt:pass
    except (OSError,ValueError,KeyError,TypeError):
        p.exit(2,"Cannot start the local listener with the selected options. Check the port.\n")


if __name__=="__main__":
    main()
