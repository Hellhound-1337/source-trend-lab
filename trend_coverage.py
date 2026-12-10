"""Metadata-only deduplication and coverage-gated calendar comparisons for M01."""
from collections import Counter
import csv
from datetime import timedelta
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

import fetch_metadata as fr

MAX_BYTES=256*1024
MAX_ROWS=3000
SOURCE=re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
ID=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}")
DEFAULT={"base_start":"2026-10-19","base_end":"2026-11-01",
         "comp_start":"2026-11-02","comp_end":"2026-11-15"}
DEMO=Path(__file__).resolve().parent/"fixtures"/"forge-metadata-demo.csv"


def window(start,end):
    a,b=map(fr.period,(start,end))
    days=(b-a).days+1
    if not 1<=days<=56:
        raise ValueError("Each inclusive period must be 1–56 days.")
    return tuple((a+timedelta(days=i)).isoformat() for i in range(days))


def validate_link(url):
    if not url:
        return ""
    try:
        p=urlsplit(url)
        port=p.port
    except ValueError:
        raise ValueError("Malformed article reference.") from None
    if (p.scheme!="https" or not p.hostname or p.username is not None or p.password is not None
        or not re.fullmatch(r"[a-zA-Z0-9.-]+\.[a-zA-Z]{2,63}",p.hostname)
        or port not in (None,443) or not p.path.startswith("/") or any(c.isspace() for c in url)):
        raise ValueError("Article references must be HTTPS URLs with a public DNS name, or blank.")
    return url


def parse(blob):
    if not blob or len(blob)>MAX_BYTES:
        raise ValueError("Choose a UTF-8 source metadata CSV no larger than 256 KiB.")
    r=csv.reader(io.StringIO(blob.decode("utf-8-sig"),newline=""),strict=True)
    if tuple(next(r,[]))!=fr.FIELDS:
        raise ValueError("Use the exact metadata/coverage CSV header.")
    coverage, seen, articles, dup = set(), {}, [], 0
    for i,raw in enumerate(r,1):
        if i>MAX_ROWS or len(raw)!=len(fr.FIELDS):
            raise ValueError("Use at most 3,000 rows with the expected columns.")
        kind,day,source,key,title,url,topics=(x.strip() for x in raw)
        if not SOURCE.fullmatch(source) or not fr.period(day):
            raise ValueError("Invalid source label or published day.")
        if kind=="coverage":
            if any((key,title,url,topics)):
                raise ValueError("Coverage rows must leave all article fields blank.")
            coverage.add((day,source))
        elif kind=="article":
            if not ID.fullmatch(key) or not 1<=len(title)<=600 or len(url)>1000 or len(topics)>160:
                raise ValueError("Check bounded article identifier/title/link/topic fields.")
            if any(ord(c)<32 for c in title+url+topics):
                raise ValueError("Article text may not contain control characters.")
            validate_link(url)
            row={"day":day,"source":source,"key":key,"title":title,"url":url,"topics":topics}
            identity=(day,source,key)
            if identity in seen:
                if seen[identity]!=row:
                    raise ValueError("A publisher/day/document ID has conflicting metadata.")
                dup+=1
            else:
                articles.append(row)
                seen[identity]=row
        else:
            raise ValueError("Row kind must be article or coverage.")
    return articles,coverage,{"rows":len(articles),"duplicate_rows":dup,"input_sha256":sha256(blob).hexdigest(),
                               "declared_coverage_days":len(coverage)}


def snapshot(location):
    def bounded(name,cap):
        with (location/name).open("rb") as f:
            b=f.read(cap+1)
        if len(b)>cap:
            raise ValueError("Snapshot file exceeds cap.")
        return b
    receipt=json.loads(bounded("receipt.json",8192))
    raw,meta=bounded("source.json",MAX_BYTES),bounded("metadata.csv",MAX_BYTES)
    lo,hi=receipt["publication_start"],receipt["publication_end"]
    if (receipt["query_url"]!=fr.query(receipt["topic"],lo,hi) or sha256(raw).hexdigest()!=receipt["source_sha256"]
        or sha256(meta).hexdigest()!=receipt["metadata_sha256"]):
        raise ValueError("Snapshot provenance validation failed.")
    normalized,total,taken=fr.normalize(raw,lo,hi)
    if (normalized.encode()!=meta or receipt["index_total"]!=total or receipt["metadata_rows"]!=taken
        or receipt["scope_complete"]!=(total==taken)):
        raise ValueError("CSV or receipt does not reproduce from API metadata.")
    return meta,receipt


def key_forms(row):
    """Only explicit identity or canonical resource URL; no title-similarity guesses."""
    url = urlsplit(row["url"])
    return ("id:"+row["key"], *(("url:"+url.hostname.casefold()+url.path.rstrip("/")+
                                ("?"+url.query if url.query else ""),) if row["url"] else ()))


def groups(rows):
    # Connected components over supplied IDs and exact canonical HTTPS
    # host/path/query. A bridge between two IDs merges both deterministically.
    leaders={}
    def root(x):
        while x in leaders and leaders[x]!=x:
            x=leaders[x]
        return x
    for row in rows:
        keys=key_forms(row)
        roots=sorted({root(k) for k in keys})
        for k in keys + tuple(roots):
            leaders[k]=roots[0]
    components={}
    for r in sorted(rows,key=lambda q:(q["day"],q["source"],q["key"])):
        components.setdefault(root(key_forms(r)[0]),[]).append(r)
    return list(components.values())


def distinct(rows):
    return [component[0] for component in groups(rows)]


def summarize(scope,days,available,by_source):
    visited=[r for r in scope if r["day"] in days]
    reps=distinct(visited)
    observed=Counter(r["day"] for r in reps)
    full_days={d for d in days if all((d,s) in available for s in by_source)}
    sources={}
    for s in by_source:
        found=distinct([r for r in visited if r["source"]==s])
        sources[s]={"hits":len(found),"days_with_declared_coverage":sum((d,s) in available for d in days),
                    "rows_matching":sum(r["source"]==s for r in visited)}
    return {"start":days[0],"end":days[-1],"duration_days":len(days),"complete_days":len(full_days),
            "hits":len(reps),"matching_rows":len(visited),"covers_entire_window":len(full_days)==len(days),
            "by_day":[{"day":d,"listed_hits":observed[d],"known_total":observed[d] if d in full_days else None,
                       "complete":d in full_days} for d in days],"sources":sources,
            "evidence":[{k:v for k,v in r.items() if k!="key"} for r in reps[:40]],"evidence_list_count":min(40,len(reps))}


def analyze(blob,f,mode,receipt=None):
    rows,known,audit=parse(blob)
    receipt_source=receipt.get("source_id",fr.SOURCE) if receipt else None
    if receipt and receipt["scope_complete"]:
        known={(d,receipt_source) for d in window(receipt["publication_start"],receipt["publication_end"])}
    available=sorted({r["source"] for r in rows}|{s for _,s in known}|({receipt_source} if receipt_source else set()))
    by_source=tuple(x.strip() for x in f["sources"].split(",")) if f["sources"] else tuple(available)
    if not by_source or len(set(by_source))!=len(by_source) or len(by_source)>12 or any(s not in available for s in by_source):
        raise ValueError("Select up to 12 distinct source labels from the data.")
    b,c=(window(f[role+"_start"],f[role+"_end"]) for role in ("base","comp"))
    if b[-1]>=c[0]:
        raise ValueError("Baseline must end before comparison starts; periods cannot overlap.")
    phrase=f["terms"].strip().casefold()
    if phrase and not re.fullmatch(r"[\w -]{1,80}",phrase):
        raise ValueError("Use at most 80 letters, digits, spaces, hyphens or underscores for local keywords.")
    words=[w for w in phrase.split() if w]
    scoped=[r for r in rows if r["source"] in by_source]
    def matches(r):
        return all(w in (r["title"]+" "+r["topics"]).casefold() for w in words)
    left,right=(summarize([r for r in scoped if matches(r)],days,known,by_source) for days in (b,c))
    bdays,cdays=set(b),set(c)
    # Check identity before local filtering: a changed headline can hide a reused
    # identity on one side. Keep the observed, window-local inventory visible.
    cross_window_identities=0
    for component in groups(scoped):
        in_b=[r for r in component if r["day"] in bdays]
        in_c=[r for r in component if r["day"] in cdays]
        if in_b and in_c and any(matches(r) for r in in_b+in_c):
            cross_window_identities+=1
    weekdays=lambda days:Counter(fr.period(d).weekday() for d in days)
    gates={"complete_coverage":left["covers_entire_window"] and right["covers_entire_window"],
           "aligned_weekdays":weekdays(b)==weekdays(c),"cross_window_match_identities":cross_window_identities}
    comparable=gates["complete_coverage"] and gates["aligned_weekdays"] and not cross_window_identities
    delta=None
    if comparable:
        d=Fraction(right["hits"],len(c))-Fraction(left["hits"],len(b))
        delta={"exact":str(d),"decimal":float(d),"raw_count_change":right["hits"]-left["hits"]}
    return {"schema":"m01.metadata-coverage.v1","source_mode":mode,"source_receipt":receipt,
            "local_filter":phrase,"baseline":left,"comparison":right,"comparable":comparable,"comparison_gates":gates,
            "change_in_unique_matches_per_day":delta,"sources":by_source,"coverage_declared":audit,
            "interpretation":"Descriptive covered-source metadata only; not market demand, sentiment, legal advice or causality."}


def blockers(report):
    gates=report["comparison_gates"]
    reasons=[]
    if not gates["complete_coverage"]:
        reasons.append("one or both windows lack complete coverage")
    if not gates["aligned_weekdays"]:
        reasons.append("the weekday mix differs")
    n=gates["cross_window_match_identities"]
    if n:
        reasons.append(f"{n} matching document {'identity appears' if n==1 else 'identities appear'} in both windows; verify the publication dates")
    return ". ".join(reasons)+"."
