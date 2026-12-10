"""Single-request Federal Register metadata snapshot; no full text, redirects or pagination."""
import argparse
import csv
from datetime import date, datetime, timezone
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ENDPOINT="https://www.federalregister.gov/api/v1/documents.json"
FIELDS=("kind","day","source","canonical_id","title","url","topics")
PROJECTION=("document_number","publication_date","title","html_url","type")
PAGE=70
MAX_BYTES=262144
SOURCE="federal-register"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def period(v):
    if not isinstance(v,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",v):
        raise ValueError("Expected YYYY-MM-DD.")
    return date.fromisoformat(v)


def query(term,lo,hi):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9 .-]{2,79}",term):
        raise ValueError("Use a concise public topic phrase of 3–80 letters or numbers.")
    a,b=period(lo),period(hi)
    if not a<=b<=datetime.now(timezone.utc).date() or (b-a).days>=56:
        raise ValueError("Use an inclusive published-date span of at most 56 days, not in the future.")
    args=[("conditions[term]",term),("conditions[publication_date][gte]",lo),
        ("conditions[publication_date][lte]",hi),("per_page",str(PAGE)),("order","oldest")]
    args.extend(("fields[]",field) for field in PROJECTION)
    return ENDPOINT+"?"+urlencode(args)


def normalize(raw,lo,hi):
    if len(raw)>MAX_BYTES:
        raise ValueError("Response over byte limit.")
    data=json.loads(raw)
    count=data.get("count")
    rows=data.get("results",[] if count==0 else None)
    if type(count) is not int or not 0<=count<=100000 or not isinstance(rows,list) or len(rows)!=min(count,PAGE):
        raise ValueError("Unexpected count, pagination or projection.")
    out=io.StringIO(newline="")
    writer=csv.writer(out,lineterminator="\n")
    writer.writerow(FIELDS)
    ids=set()
    for r in rows:
        if not isinstance(r,dict) or set(r)!=set(PROJECTION):
            raise ValueError("Unexpected metadata fields.")
        key,day,title,url,kind=(r[k] for k in PROJECTION)
        if not all(isinstance(x,str) for x in (key,day,title,url,kind)):
            raise ValueError("Invalid Federal Register field.")
        if not re.fullmatch(r"[0-9A-Z][A-Z0-9-]{1,39}",key) or key in ids or not lo<=period(day).isoformat()<=hi:
            raise ValueError("Duplicate document number or invalid published day.")
        ids.add(key)
        parts=urlsplit(url)
        if (parts.scheme,parts.netloc)!=("https","www.federalregister.gov") or not parts.path.startswith("/documents/"):
            raise ValueError("Reference URL is not an allowed Federal Register source URL.")
        if not 1<=len(title)<=600 or not 1<=len(kind)<=80 or any(ord(c)<32 for c in title+kind):
            raise ValueError("Unexpected title or document type.")
        writer.writerow(("article",day,SOURCE,"fr-"+key,title,url,kind))
    return out.getvalue(),count,len(rows)


def fetch(url):
    if urlsplit(url)._replace(query="",fragment="").geturl()!=ENDPOINT:
        raise ValueError("Unapproved endpoint.")
    req=Request(url,headers={"Accept":"application/json","User-Agent":"M01-Public-Metadata-Workbench/0.2"})
    with build_opener(NoRedirect).open(req,timeout=8) as res:
        if res.status!=200 or res.headers.get_content_type()!="application/json":
            raise ValueError("Unexpected status or media type.")
        raw=res.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:
        raise ValueError("Federal Register response exceeded cap.")
    return raw


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("topic","start","end"):
        p.add_argument("--"+k,required=True)
    p.add_argument("--directory",type=Path,required=True)
    a=p.parse_args()
    try:
        url=query(a.topic,a.start,a.end)
        if not a.directory.is_dir():
            raise ValueError("Choose an existing output destination.")
        raw=fetch(url)
        content,n,taken=normalize(raw,a.start,a.end)
        utc=datetime.now(timezone.utc)
        d=a.directory/f"fedreg-metadata-{utc:%Y%m%dT%H%M%S%fZ}"
        d.mkdir(mode=0o700,exist_ok=False)
        (d/"source.json").write_bytes(raw)
        (d/"metadata.csv").write_text(content,encoding="utf-8")
        (d/"receipt.json").write_text(json.dumps({"source":"FederalRegister.gov","topic":a.topic,
          "query_url":url,"publication_start":a.start,"publication_end":a.end,"retrieved_utc":utc.isoformat(),
          "index_total":n,"metadata_rows":taken,"scope_complete":n==taken,"source_sha256":sha256(raw).hexdigest(),
          "metadata_sha256":sha256(content.encode()).hexdigest(),"method":"one bounded informational metadata query"},indent=2)+"\n",encoding="utf-8")
        print(d)
    except HTTPError as e:
        p.exit(2,f"Federal Register API HTTP {e.code}; no retry or output snapshot.\n")
    except (ValueError,KeyError,TypeError,AttributeError,OSError) as e:
        p.exit(2,f"No Federal Register snapshot completed ({type(e).__name__}); archive unchanged.\n")


if __name__=="__main__":
    main()
