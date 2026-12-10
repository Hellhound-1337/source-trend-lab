"""M01 opt-in archive metadata count replay. Offline, no news or sentiment inference."""
import argparse,csv
from datetime import date
from decimal import Decimal
from fractions import Fraction
import hashlib,io,json,re
from pathlib import Path

from capture_counts import RANGES,SERIES
ROOT=Path(__file__).resolve().parent
FIXTURE=ROOT/"fixtures/federal-register-counts.json"
PIN="50296376608c47c172654e756caaffb90fe65650a0aeb27a9fa0755a9b4a1d35"
EXPECTED={
    *((w,s) for w in ("jan-2024","jan-2025") for s in SERIES),
    *((w,"all") for w in ("weekend-2025","early-2025","late-2025")),
}


def unique(pairs):
    ret={}
    for k,v in pairs:
        if k in ret:raise ValueError("duplicate JSON field")
        ret[k]=v
    return ret


def load(raw):
    if len(raw)>16000 or hashlib.sha256(raw).hexdigest()!=PIN:
        raise ValueError("snapshot digest or size mismatch; use verified local evidence")
    rows=json.loads(raw.decode("utf-8"),object_pairs_hook=unique)
    indexed={}
    for o in rows:
        key=o["window"],o["series"]
        if key in indexed or key not in EXPECTED or type(o["count"]) is not int or o["count"]<0:
            raise ValueError("duplicate or invalid count cell")
        if (o["start"],o["end"])!=RANGES[key[0]] or not re.fullmatch("[0-9a-f]{64}",o["raw_response_sha256"]):
            raise ValueError("provenance or time range mismatch")
        indexed[key]=o
    if indexed.keys()!=EXPECTED:raise ValueError("incomplete pinned manifest")
    return indexed


def cell(rows,window,series):
    lo,hi=RANGES[window]
    part=rows.get((window,series))
    count=part["count"] if part else None
    total=rows.get((window,"all"),{}).get("count")
    if count is not None and total is not None and count>total:raise ValueError("subset exceeds total")
    share=Fraction(count,total) if count is not None and total else None
    state="unobserved" if count is None else "measured_zero" if count==0 else "sparse" if count<20 else "measured"
    return dict(window=window,start=lo,end=hi,series=series,indexed_documents=count,
                denominator_all_types=total,share=round(100*float(share),4) if share is not None else None,
                share_fraction=str(share) if share is not None else None,state=state,
                provenance=part if part else None)


def build(rows,window,series):
    day=lambda s:date.fromisoformat(s)
    a,b=RANGES["jan-2024"],RANGES["jan-2025"]
    if [day(x).weekday() for x in a]!=[day(x).weekday() for x in b] or (day(a[1])-day(a[0]))!=(day(b[1])-day(b[0])):
        raise ValueError("comparison windows differ in weekday alignment")
    cur,prev=(cell(rows,w,series) for w in ("jan-2025","jan-2024"))
    all25=rows["jan-2025","all"]["count"]
    split=rows["early-2025","all"]["count"]+rows["late-2025","all"]["count"]
    if split!=all25: raise ValueError("separate window counting identity disagrees")
    for x in (cur,prev):
        if x["share"] is not None:
            independent=Decimal(x["indexed_documents"])*Decimal(100)/Decimal(x["denominator_all_types"])
            if abs(Decimal(str(x["share"]))-independent)>Decimal(".00005"):
                raise ValueError("independent share arithmetic disagrees")
    delta=cur["indexed_documents"]-prev["indexed_documents"]
    return dict(scope="Indexed publication metadata only; not attention, popularity, sentiment or policy effects.",
                source="FederalRegister.gov informational index",
                source_rights="Aggregate factual count subset; no document text, names, IDs or images distributed.",
                manifest_sha256=PIN,selected=cell(rows,window,series),
                matched_calendar_comparison=dict(same_month=True,weekday_aligned=True,
                    note="Two seven-day January windows 52 weeks apart; one match is not a seasonal model.",
                    current=cur,prior=prev,absolute_change_documents=delta,
                    percentage_point_change=round(cur["share"]-prev["share"],4) if cur["share"] is not None and prev["share"] is not None else None),
                verification=dict(independent_nonoverlapping_partition_total=split,observed_whole_window=all25),
                legend={"measured":"captured count","sparse":"captured positive count below 20; descriptive only",
                        "measured_zero":"request returned zero indexed records for this scope",
                        "unobserved":"no query captured for this cell; unknown, not zero"})


def export_csv(report):
    output=io.StringIO()
    writer=csv.writer(output,lineterminator="\n")
    keys=("window","start","end","series","indexed_documents","denominator_all_types","share","state")
    writer.writerow(("source","role",*keys,"manifest_sha256"))
    pairs=report["matched_calendar_comparison"]
    for role,row in (("selected",report["selected"]),("current",pairs["current"]),("prior",pairs["prior"])):
        writer.writerow((report["source"],role,*(row[k] for k in keys),PIN))
    return output.getvalue()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",choices=("federal-register",),default="federal-register")
    p.add_argument("--snapshot",type=Path,default=FIXTURE)
    p.add_argument("--window",choices=tuple(RANGES),default="jan-2025")
    p.add_argument("--series",choices=tuple(SERIES),default="rule")
    p.add_argument("--format",choices=("json","csv"),default="json")
    a=p.parse_args()
    try:
        with a.snapshot.open("rb") as f: raw=f.read(16001)
        r=build(load(raw),a.window,a.series)
        print(export_csv(r) if a.format=="csv" else json.dumps(r,indent=2,allow_nan=False)+"\n",end="")
    except (ValueError,OSError,TypeError,KeyError) as e: p.exit(2,f"M01 archive replay refused: {e}\n")


if __name__=="__main__":
    main()
