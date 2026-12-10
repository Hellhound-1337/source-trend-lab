"""Operator-selected offline comparisons of the verified Federal Register windows."""
import argparse
import csv
from html import escape
import io
import json
from pathlib import Path
import sys

import archive_replay as archive
from normalized_trends import analyze,SCOPE

RIGHTS = "https://www.archives.gov/federal-register/the-federal-register/about.html"
DOCS = "https://www.federalregister.gov/developers/documentation/api/v1"
SOURCE = "FederalRegister.gov informational index (Office of the Federal Register and GPO)"


def resolve(strings):
    for key, limits in archive.RANGES.items():
        if tuple(strings)==tuple(limits):
            return key
    raise ValueError("Dates are not an exact captured interval. Use --list-windows; no interpolation or refetch.")


def report(baseline,comparison,series):
    with archive.FIXTURE.open("rb") as f:
        raw=f.read(16001)
    cells=archive.load(raw)
    return {"schema":"m01-archive-operator-report-v1","source":SOURCE,"scope":SCOPE,
            "source_rights":{"url":RIGHTS,"note":"Federal Register reproduction guidance; only archived aggregate factual metadata included."},
            "documentation":DOCS,"snapshot_sha256":archive.PIN,
            "baseline_dates_inclusive":list(archive.RANGES[baseline]),
            "comparison_dates_inclusive":list(archive.RANGES[comparison]),
            "comparisons":[analyze(cells,archive.RANGES,baseline,comparison,k) for k in series],
            "limits":"Exact pinned publication ranges, not separate daily observations. Capture time is archival retrieval, not publication time. One source index only. Missing query is unknown; measured zero is not a coverage gap. The compared windows do not establish a trend.",
            "external_actions":0}


def matrix(doc):
    for row in doc["comparisons"]:
        delta=row["changes_comparison_minus_baseline"]
        gate=row["comparison_gate"]
        for key in ("baseline","comparison"):
            v=row[key]
            p=v["series_provenance"]
            exact=lambda k:v[k]["exact"] if v[k] else None
            yield {"role":key,"series":row["series"],"start":v["start_inclusive"],"end":v["end_inclusive"],
                   "state":v["state"],"count":v["items"],"overall_count":v["all_series_items"],
                   "count_per_day_exact":exact("items_per_known_calendar_day"),
                   "share_exact":exact("share_of_indexed_items"),
                   "count_per_day_change_exact":delta["items_per_known_calendar_day_exact"],
                   "share_pp_change_exact":delta["share_percentage_points_exact"],
                   "blocking_reasons":";".join(gate["blocking_reasons"]),
                   "captured_utc":p["captured_utc"] if p else None,
                   "query_url":p["url"] if p else None,
                   "response_sha256":p["raw_response_sha256"] if p else None,
                   "snapshot_sha256":doc["snapshot_sha256"]}


def emit_csv(doc):
    rows=list(matrix(doc))
    f=io.StringIO(newline="")
    w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
    w.writeheader();w.writerows(rows)
    return f.getvalue()


def emit_html(doc):
    e=lambda s:escape("Unavailable" if s is None else str(s),quote=True)
    out=['''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>M01 archive comparison</title><style>body{font:1rem/1.55 system-ui;color:#172033;max-width:62rem;margin:1rem auto;padding:0 1rem}td,th{text-align:left;padding:.4rem}code{overflow-wrap:anywhere}.scroll{overflow:auto}:focus-visible{outline:3px solid #1d4ed8}</style></head><body><main>
<h1>M01 · Federal Register archive comparison</h1>''',
         f'<p>{e(doc["scope"])}</p><p>{e(doc["limits"])}</p>',
         f'<p><a href="{e(doc["source_rights"]["url"])}">NARA reproduction guidance</a> and <a href="{e(doc["documentation"])}">index documentation</a>. Snapshot <code>{e(doc["snapshot_sha256"])}</code>.</p>',
         '<nav aria-label="Categories">'+" · ".join(f'<a href="#{e(row["series"])}">{e(row["series"])}</a>' for row in doc["comparisons"])+"</nav>"]
    for row in doc["comparisons"]:
        name=e(row["series"])
        delta=row["changes_comparison_minus_baseline"]
        reasons=row["comparison_gate"]["blocking_reasons"]
        out.append(f'<section id="{name}"><h2>{name}</h2><p>Change per calendar day: {e(delta["items_per_known_calendar_day_exact"])}; share change in percentage points: {e(delta["share_percentage_points_exact"])}.</p>')
        if reasons:
            out.append("<p>Comparison blocked: "+e(", ".join(r.replace("_"," ") for r in reasons))+".</p>")
        if not row["comparison_gate"]["shares_comparable"]:
            out.append("<p>Share change requires comparable counts and positive observed denominator in both windows.</p>")
        out.append(f'<div class="scroll" role="region" tabindex="0" aria-label="{name} observations"><table><caption>Selected {name} observations</caption><thead><tr>'
                   + "".join(f'<th scope="col">{h}</th>' for h in ("Window","Inclusive dates","Observation","Items","Items per calendar day","Share of all indexed items")) + "</tr></thead><tbody>")
        for v in matrix({"comparisons":[row],"snapshot_sha256":doc["snapshot_sha256"]}):
            out.append(f'<tr><th scope="row">{v["role"]}</th>'+"".join(f'<td>{e(x)}</td>' for x in
                       (v["start"]+" to "+v["end"],v["state"].replace("_"," "),v["count"],v["count_per_day_exact"],v["share_exact"]))+"</tr>")
        out.append("</tbody></table></div><details><summary>Supporting query evidence</summary><ul>")
        for role in ("baseline","comparison"):
            for kind,k in (("Category","series_provenance"),("All-category denominator","all_series_provenance")):
                prov=row[role][k]
                if prov:
                    out.append(f'<li>{role} {kind}: <a href="{e(prov["url"])}">snapshot query</a>; retrieved {e(prov["captured_utc"])}; response <code>{e(prov["raw_response_sha256"])}</code>.</li>')
                else:
                    out.append(f'<li>{role} {kind}: no captured query.</li>')
        out.append("</ul></details></section>")
    return "\n".join(out)+"\n</main></body></html>\n"


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",choices=("federal-register",),default="federal-register")
    p.add_argument("--list-windows",action="store_true")
    p.add_argument("--baseline",metavar=("START","END"),nargs=2)
    p.add_argument("--comparison",metavar=("START","END"),nargs=2)
    p.add_argument("--category",choices=tuple(archive.SERIES),action="append")
    p.add_argument("--format",choices=("html","json","csv"),default="html")
    a=p.parse_args()
    if a.list_windows:
        for name,(first,last) in archive.RANGES.items():
            measured=", ".join(s for s in archive.SERIES if (name,s) in archive.EXPECTED)
            print(f"{first} {last}  {name}  captured categories: {measured}")
        return
    try:
        categories=a.category or list(archive.SERIES)
        if not a.baseline or not a.comparison or len(set(categories))!=len(categories):
            raise ValueError("Choose two inclusive date intervals and distinct categories.")
        r=report(resolve(a.baseline),resolve(a.comparison),categories)
    except (ValueError,OSError,KeyError,TypeError) as e:
        p.exit(2,f"M01 operator report refused: {e}\n")
    text=emit_html(r) if a.format=="html" else emit_csv(r) if a.format=="csv" else json.dumps(r,indent=2,sort_keys=True,allow_nan=False)+"\n"
    sys.stdout.write(text)


if __name__=="__main__":
    main()
