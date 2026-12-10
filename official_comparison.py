"""Side-by-side independent coverage. Never pools unlike official indexes."""
from datetime import datetime, timezone
from html import escape

import trend_coverage as coverage


LABELS=("Federal Register index (agency publications)","DOE OSTI title index (research outputs)")
BASIS=("Upstream Federal Register term search","Upstream DOE title search")
SCOPE=("topic","publication_start","publication_end")


def validate_pair(fr, osti):
    if not fr or not osti or any(fr[1][k]!=osti[1][k] for k in SCOPE):
        raise ValueError("Use two verified captures with exactly the same topic and publication span.")


def compare(fr, osti, form, *, at=None):
    validate_pair(fr,osti)
    if form["sources"]:
        raise ValueError("Leave sources blank for the two-source view; each index is analyzed separately.")
    at=at or datetime.now(timezone.utc)
    result=[]
    for (blob,receipt),label,basis in zip((fr,osti),LABELS,BASIS):
        retrieved=datetime.fromisoformat(receipt["retrieved_utc"])
        if retrieved.tzinfo is None or retrieved>at:
            raise ValueError("Provider retrieval timestamp cannot be in the future or timezone-free.")
        r=coverage.analyze(blob,form,label,receipt)
        result.append({"label":label,"basis":basis,"capture_age_seconds":int((at-retrieved).total_seconds()),
                       "comparison":r})
    return {"schema":"m01.official-comparison.v1","generated_utc":at.isoformat(),
            "public_topic":fr[1]["topic"],"local_filter":result[0]["comparison"]["local_filter"],"indexes":result,"pooled_result":None,
            "interpretation":"Counts describe separate indexes with different search/collection coverage. "
                             "They are not demand, sentiment, causality or prevalence."}


def render(r):
    sections=[]
    for x in r["indexes"]:
        c=x["comparison"]
        rec=c["source_receipt"]
        parts=[]
        max_hits=max(1,c["baseline"]["hits"],c["comparison"]["hits"])
        for name in ("baseline","comparison"):
            w=c[name]
            evidence="".join(f'<li>{escape(e["day"])} · <a href="{escape(e["url"])}" rel="noreferrer">{escape(e["title"])}</a></li>'
                             for e in w["evidence"])
            parts.append(f'''<div class="card"><h3>{name.title()} · {w["start"]} to {w["end"]}</h3>
<p><strong>{w["hits"]}</strong> unique listed matches · {w["complete_days"]}/{w["duration_days"]} covered days</p>
<progress aria-label="{name.title()} listed matches for {escape(x["label"])}" value="{w["hits"]}" max="{max_hits}"></progress>
<details><summary>Official evidence ({w["evidence_list_count"]})</summary><ul>{evidence}</ul></details></div>''')
        delta=c["change_in_unique_matches_per_day"]
        rate=(f'Within-source change: {delta["decimal"]:+.3f} distinct matches per covered day ({delta["exact"]} exact).'
              if delta else "Within-source rate withheld: "+coverage.blockers(c))
        age=x["capture_age_seconds"]
        sections.append(f'''<section><h2>{escape(x["label"])}</h2>
<p>{escape(x["basis"])}. Originally captured {rec["metadata_rows"]} of {rec["index_total"]} reported query hits before any local filter.
Capture retrieved <time>{escape(rec["retrieved_utc"])}</time> ({age//3600} whole hours old); it is not a live query.
The acquired publication range was {rec["publication_start"]} to {rec["publication_end"]}.</p>
<p><a href="{escape(rec["query_url"])}" rel="noreferrer">Official query receipt link</a></p>
<div class="cards">{"".join(parts)}</div><p>{rate}</p></section>''')
    local=r.get("local_filter") or "none"
    return f'''<header><p class="eyebrow">M01 / Separate official indexes</p><h1>Official source comparison</h1>
<p>Recorded upstream topic: <strong>{escape(r["public_topic"])}</strong>. Local filter within the retained titles and topic/type metadata: <strong>{escape(local)}</strong>. This is not a new query.</p>
<p>Comparison generated <time>{escape(r["generated_utc"])}</time>.</p><a href="/">Choose another source or date range</a></header>
<section><h2>Do not combine these counts</h2><p>{escape(r["interpretation"])} Bars scale within each index only.
Completeness refers to the retrieved query, not every publication in the date range.</p></section>{"".join(sections)}'''
