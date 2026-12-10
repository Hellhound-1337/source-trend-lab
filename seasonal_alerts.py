"""Prior-only weekday seasonal alerts for bounded, separate metadata series."""
from collections import defaultdict
from datetime import timedelta
from fractions import Fraction
from html import escape
from statistics import median
import re

import fetch_metadata as fr
import trend_coverage as coverage


DEFAULT={"start":"2031-03-03","end":"2031-03-16","as_of":"2031-03-16","training_through":"2031-03-02",
         "lookback":"4","minimum_prior":"4","excess":"5"}
FIELDS=set(DEFAULT)|{"sources","terms","mode","data","output"}


def bounded(v, lo, hi, label):
    if not re.fullmatch(r"[0-9]{1,2}",v) or not lo<=int(v)<=hi:
        raise ValueError(f"{label} must be from {lo} to {hi}.")
    return int(v)


def sources_for(blob, source_names, phrase, at, receipt):
    rows,known,audit=coverage.parse(blob)
    if receipt:
        src=receipt.get("source_id",fr.SOURCE)
        if receipt["scope_complete"]:
            known={(d,src) for d in coverage.window(receipt["publication_start"],receipt["publication_end"])}
        if any(r["source"]!=src for r in rows) or any(s!=src for _,s in known):
            raise ValueError("Pinned snapshot source labels do not match its receipt.")
    available=sorted({r["source"] for r in rows}|{s for _,s in known})
    labels=tuple(x.strip() for x in source_names.split(",")) if source_names else tuple(available)
    if not labels or len(set(labels))!=len(labels) or len(labels)>12 or any(s not in available for s in labels):
        raise ValueError("Select up to 12 distinct source labels present in the dataset.")
    words=phrase.split()
    answer={}
    for label in labels:
        by_day=defaultdict(list)
        known_days={d for d,s in known if s==label and d<=at}
        for row in rows:
            if row["source"]==label and row["day"]<=at:
                by_day[row["day"]].append(row)
        previous_keys=set()
        counts={}
        for day in sorted(set(by_day)|known_days):
            # Inspect raw identity before term filtering; a republished
            # title cannot silently masquerade as a newly observed item.
            keys=set()
            found=0
            repeated=False
            for group in coverage.groups(by_day[day]):
                group_keys={k for row in group for k in coverage.key_forms(row)}
                if any(all(w in (r["title"]+" "+r["topics"]).casefold() for w in words) for r in group):
                    found+=1
                    repeated=repeated or bool(previous_keys & group_keys)
                keys.update(group_keys)
            previous_keys.update(keys)
            reason=("reused-identity" if repeated else "missing-coverage" if day not in known_days else None)
            counts[day]=(found,reason)
        answer[label]=counts
    return answer,audit


def model(values, value, excess, minimum):
    if len(values)<minimum:
        return {"history_count":len(values),"expected":None,"decision":"insufficient-history","excess":None}
    expected=Fraction(median(values))
    delta=Fraction(value)-expected
    return {"history_count":len(values),"expected":str(expected),
            "decision":"alert" if delta>=excess else "normal","excess":str(delta)}


def score(counts, day, cutoff, frozen, weeks, minimum, excess):
    current=fr.period(day)
    cell=counts.get(day,(0,"missing-coverage")) if current<=cutoff else (None,"after-cutoff")
    value,reason=cell
    if reason:
        model_unknown=lambda:{"history_count":0,"expected":None,"decision":reason,"excess":None}
        return {"day":day,"known":None,"listed":value,"weekday":model_unknown(),"raw":model_unknown()}
    same=[]
    previous=[]
    for n in range(weeks*7):
        try:
            previous_date=(frozen or (current-timedelta(days=1)))-timedelta(days=n)
            key=previous_date.isoformat()
        except OverflowError:
            break
        val,problem=counts.get(key,(0,"missing-coverage"))
        if problem is None:
            previous.append(val)
            if previous_date.weekday()==current.weekday():
                same.append(val)
    # Both methods use the same rolling calendar span. For the raw
    # comparator, use at least seven observations rather than comparing
    # one to a missing or nearly empty baseline.
    return {"day":day,"known":value,"listed":value,"weekday":model(same,value,excess,minimum),
            "raw":model(previous,value,excess,max(7,minimum)) if len(same)>=minimum else
            {"history_count":len(previous),"expected":None,"decision":"insufficient-history","excess":None}}


def analyze(items, f):
    shown=coverage.window(f["start"],f["end"])
    cutoff=fr.period(f["as_of"])
    frozen=fr.period(f["training_through"]) if f["training_through"] else None
    if frozen and frozen>=fr.period(shown[0]):
        raise ValueError("A fixed reference must end before the first displayed date. Leave it blank to roll the reference.")
    terms=f["terms"].strip().casefold()
    if terms and not re.fullmatch(r"[\w -]{1,80}",terms):
        raise ValueError("Use up to 80 letters, digits, spaces, hyphens or underscores for local keywords.")
    weeks=bounded(f["lookback"],2,8,"Lookback weeks")
    minimum=bounded(f["minimum_prior"],2,weeks,"Minimum prior weekdays")
    excess=bounded(f["excess"],1,30,"Minimum excess")
    series=[]
    for blob,receipt,label in items:
        counts,audit=sources_for(blob,f["sources"],terms,cutoff.isoformat(),receipt)
        for src,c in counts.items():
            days=[score(c,d,cutoff,frozen,weeks,minimum,excess) for d in shown]
            series.append({"display_label":label,"source":src,"receipt":receipt,"input_audit":audit,
                           "days":days,"weekday_alerts":sum(d["weekday"]["decision"]=="alert" for d in days),
                           "raw_alerts":sum(d["raw"]["decision"]=="alert" for d in days),
                           "weekday_abstentions":sum(d["weekday"]["decision"] not in ("alert","normal") for d in days)})
    return {"schema":"m01.seasonal.v1","start":shown[0],"end":shown[-1],"policy_as_of_publication_day":cutoff.isoformat(),
            "terms":terms,"training_through":frozen.isoformat() if frozen else None,"lookback_weeks":weeks,"minimum_prior_weekdays":minimum,"alert_minimum_excess":excess,
            "series":series,"pooled_alert":None,
            "method":"Prior same-weekday median; compare all observed prior days in the same calendar span. "
                     "Only complete, unambiguous dates train either method. This is retrospective screening, not first-publication vintage, "
                     "statistical significance, evidence of demand, or a forecast."}


def format_result(r):
    text={"normal":"No alert", "alert":"Alert", "reused-identity":"Withheld · identity spans dates",
          "after-cutoff":"Withheld · after cutoff", "missing-coverage":"Withheld · unknown coverage",
          "insufficient-history":"Withheld · limited history"}
    def cell(model):
        if model["expected"] is None:
            return text[model["decision"]]
        return f'{text[model["decision"]]} · median {model["expected"]} (n={model["history_count"]})'
    sections=[]
    for src in r["series"]:
        rec=src["receipt"]
        provenance=(f'<p>Provider capture: {escape(rec["topic"])} · retrieved {escape(rec["retrieved_utc"])} · '
                    f'{rec["metadata_rows"]}/{rec["index_total"]} reported source rows · '
                    f'<a href="{escape(rec["query_url"],quote=True)}" rel="noopener noreferrer">official query receipt</a>.</p>'
                    if rec else '<p>Coverage is declared in the fixture or supplied CSV, not validated outside the app.</p>')
        rows="".join(f'<tr><th scope="row">{d["day"]}</th><td>{d["known"] if d["known"] is not None else "Unknown"}</td>'
                     f'<td>{cell(d["weekday"])}</td><td>{cell(d["raw"])}</td></tr>' for d in src["days"])
        sections.append(f'<section><h2>{escape(src["display_label"])} · {escape(src["source"])}</h2>{provenance}'
                        f'<p>{src["weekday_alerts"]} weekday alerts · {src["raw_alerts"]} raw-baseline alerts · '
                        f'{src["weekday_abstentions"]} weekday abstentions. Unknown is not zero.</p>'
                        '<div class="scroll" role="region" tabindex="0" aria-label="Seasonal daily table"><table>'
                        '<caption>Per-day alerts · prior observations only</caption><thead><tr><th scope="col">Date</th>'
                        '<th scope="col">Known count</th><th scope="col">Weekday-adjusted</th><th scope="col">Raw baseline</th>'
                        f'</tr></thead><tbody>{rows}</tbody></table></div></section>')
    return (f'<header><p class="eyebrow">M01 / Seasonal alerts</p><h1>Seasonal alert review</h1>'
            f'<p>{r["start"]} to {r["end"]} · publication-day cutoff {r["policy_as_of_publication_day"]}. '
            'An alert marks an increase over its reference, not a forecast.</p><a href="/seasonal">New seasonal review</a> · '
            '<a href="/">Coverage comparison</a></header>'
            f'<section><h2>Read this screen</h2><p>{escape(r["method"])} Results are never pooled across indexes.</p>'
            f'<p>Reference: {r["training_through"] or "rolling prior completed dates"} · Local filter: {escape(r["terms"]) or "all listed metadata"} · {r["lookback_weeks"]} lookback weeks · '
            f'minimum {r["minimum_prior_weekdays"]} prior weekdays · alert at {r["alert_minimum_excess"]} or more above the median.</p></section>'
            +"".join(sections))
