"""Single bounded published-date metadata refresh from DOE OSTI.GOV."""
import argparse
import csv
from datetime import datetime, timezone
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener

from fetch_metadata import FIELDS, NoRedirect, period

ENDPOINT = "https://www.osti.gov/api/v1/records"
SOURCE = "doe-osti"
PAGE = 70
CAP = 900_000


def query(topic, lo, hi):
    if not isinstance(topic, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9 .-]{2,79}", topic):
        raise ValueError("Use a concise public topic only.")
    a, b = period(lo), period(hi)
    if not a <= b <= datetime.now(timezone.utc).date() or (b-a).days >= 56:
        raise ValueError("Use a historical publication range of up to 56 inclusive days.")
    return ENDPOINT+"?"+urlencode({"title":topic, "publication_date_start":a.strftime("%m/%d/%Y"),
         "publication_date_end":b.strftime("%m/%d/%Y"),"rows":PAGE,"page":1})


def capture(url):
    if urlsplit(url)._replace(query="", fragment="").geturl()!=ENDPOINT:
        raise ValueError("Unapproved DOE endpoint.")
    req=Request(url,headers={"Accept":"application/json","User-Agent":"M01-Public-Metadata-Workbench/0.3"})
    with build_opener(NoRedirect).open(req,timeout=8) as res:
        if res.status!=200 or res.headers.get_content_type()!="application/json":
            raise ValueError("Unexpected DOE metadata response.")
        raw=res.read(CAP+1)
        count=res.headers.get("X-Total-Count")
        next_page=any(re.search(r';\s*rel\s*=\s*"?next(?:"|\s|,|$)',v,re.I) for v in res.headers.get_all("Link",[]))
    if len(raw)>CAP:
        raise ValueError("DOE response exceeded local byte cap.")
    return raw, count, next_page


def normalize(raw, count, next_page, lo, hi):
    payload=json.loads(raw)
    if (len(raw)>CAP or type(count) is not str or not re.fullmatch(r"[0-9]{1,9}",count)
        or type(next_page) is not bool or not isinstance(payload,list) or len(payload)>PAGE):
        raise ValueError("Unexpected DOE count headers or page shape.")
    total=int(count)
    if total<len(payload) or (total>len(payload) and not next_page):
        raise ValueError("DOE pagination indicators disagree; no snapshot recorded.")
    out=io.StringIO(newline="")
    w=csv.writer(out,lineterminator="\n")
    w.writerow(FIELDS)
    seen=set()
    for row in payload:
        if not isinstance(row,dict):
            raise ValueError("Unexpected DOE record.")
        pid=row.get("osti_id")
        if type(pid) is int:
            pid=str(pid)
        published,title,kind=row.get("publication_date"),row.get("title"),row.get("product_type","Unknown type")
        if (not isinstance(pid,str) or not re.fullmatch(r"[0-9]{1,22}",pid) or pid in seen
            or not isinstance(published,str) or len(published)>40
            or not (lo<=period(published[:10]).isoformat()<=hi)
            or not isinstance(title,str) or not isinstance(kind,str)):
            raise ValueError("Malformed DOE ID, type, title or publication date.")
        title,kind=" ".join(title.split())," ".join(kind.split())
        if not 1<=len(title)<=600 or not 1<=len(kind)<=160:
            raise ValueError("DOE metadata field exceeded projection limits.")
        seen.add(pid)
        w.writerow(("article",published[:10],SOURCE,"osti-"+pid,title,
                    "https://www.osti.gov/biblio/"+pid,kind))
    scope_complete=(total==len(payload) and not next_page)
    return out.getvalue().encode(), total, len(payload), scope_complete


def snapshot(location):
    def bounded(name,limit):
        p=location/name
        with p.open("rb") as f:
            blob=f.read(limit+1)
        if len(blob)>limit:
            raise ValueError("DOE snapshot file over the cap.")
        return blob
    rec=json.loads(bounded("receipt.json",8192))
    raw, parsed=bounded("source.json",CAP),bounded("metadata.csv",256*1024)
    lo,hi=rec["publication_start"],rec["publication_end"]
    normalized,total,n,complete=normalize(raw,rec["response_count_header"],rec["next_page"],lo,hi)
    if (rec["source"]!="DOE OSTI.GOV" or rec["source_id"]!=SOURCE or rec["query_url"]!=query(rec["topic"],lo,hi)
        or parsed!=normalized or total!=rec["index_total"] or n!=rec["metadata_rows"]
        or complete!=rec["scope_complete"] or rec["source_sha256"]!=sha256(raw).hexdigest()
        or rec["metadata_sha256"]!=sha256(parsed).hexdigest()):
        raise ValueError("DOE snapshot no longer reproduces from its response and receipt.")
    return parsed,rec


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("topic","start","end"):
        p.add_argument("--"+key,required=True)
    p.add_argument("--directory",type=Path,required=True)
    a=p.parse_args()
    try:
        url=query(a.topic,a.start,a.end)
        if not a.directory.is_dir():
            raise ValueError("Select an existing approved destination.")
        raw, header, more=capture(url)
        csv_blob,total,n,complete=normalize(raw,header,more,a.start,a.end)
        now=datetime.now(timezone.utc)
        d=a.directory/f"osti-metadata-{now:%Y%m%dT%H%M%S%fZ}"
        d.mkdir(mode=0o700)
        (d/"source.json").write_bytes(raw)
        (d/"metadata.csv").write_bytes(csv_blob)
        (d/"receipt.json").write_text(json.dumps({"source":"DOE OSTI.GOV","source_id":SOURCE,
          "topic":a.topic,"query_url":url,"publication_start":a.start,"publication_end":a.end,
          "retrieved_utc":now.isoformat(),"index_total":total,"metadata_rows":n,"scope_complete":complete,
          "response_count_header":header,"next_page":more,"source_sha256":sha256(raw).hexdigest(),
          "metadata_sha256":sha256(csv_blob).hexdigest(),"query_basis":"published date and DOE title query"},indent=2)+"\n")
        print(d)
    except (OSError,ValueError) as exc:
        p.exit(2,f"No DOE snapshot recorded: {exc}\n")


if __name__=="__main__":
    main()
