"""One-off bounded acquisition of aggregate Fed. Register index counts, no pagination."""
from datetime import datetime,timezone
import hashlib,json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
BASE="https://www.federalregister.gov/api/v1/documents.json"
RANGES={
 "jan-2024":("2024-01-08","2024-01-14"),
 "jan-2025":("2025-01-06","2025-01-12"),
 "weekend-2025":("2025-01-11","2025-01-12"),
 "early-2025":("2025-01-06","2025-01-08"),
 "late-2025":("2025-01-09","2025-01-12"),
}
SERIES={"all":None,"rule":"RULE","proposed-rule":"PRORULE"}
TYPE={"RULE":"Rule","PRORULE":"Proposed Rule"}

def get(window,series):
    lo,hi=RANGES[window]
    args={"conditions[publication_date][gte]":lo,"conditions[publication_date][lte]":hi,"fields[]":"type","per_page":"1"}
    tag=SERIES[series]
    if tag: args["conditions[type][]"]=tag
    url=BASE+"?"+urlencode(args)
    with urlopen(url,timeout=10) as f:
        if f.geturl()!=url: raise ValueError("unexpected redirect")
        raw=f.read(8001)
    if len(raw)>8000:raise ValueError("response cap")
    d=json.loads(raw)
    n=d.get("count")
    # At page size 1, total_pages equals hits where nonempty. We never fetch a next page.
    if type(n) is not int or not 0<=n<=3000 or (n and n!=d.get("total_pages")):
        raise ValueError("unexpected count or pagination metadata")
    rows=d.get("results", [] if n==0 else None)
    if type(rows) is not list or len(rows)!=bool(n) or any(set(x)!={"type"} for x in rows):
        raise ValueError("unexpected result projection")
    if tag and rows and rows[0]["type"]!=TYPE[tag]: raise ValueError("type selector did not match")
    return dict(window=window,series=series,start=lo,end=hi,count=n,url=url,raw_bytes=len(raw),
                raw_response_sha256=hashlib.sha256(raw).hexdigest(),
                captured_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))

if __name__=="__main__":
    out=Path("fixtures/federal-register-counts.json")
    if out.exists(): raise SystemExit("choose a fresh scratch directory; no overwrite")
    rows=[get(window,s) for window in ("jan-2024","jan-2025") for s in SERIES]
    rows.extend(get(window,"all") for window in ("weekend-2025","early-2025","late-2025"))
    with out.open("x") as stream: json.dump(rows,stream,indent=2);stream.write("\n")
