"""Compare normalized publication counts from the existing pinned historical archive."""
import argparse
from datetime import date
from fractions import Fraction
import hashlib
import json

import archive_replay as replay

SCOPE = ("Descriptive indexed publishing output only, not attention, demand, opinion, "
         "causality, a forecast, statistical inference or a fitted seasonality model.")
SPARSE_BELOW = 20


def interval(ranges, window):
    return tuple(date.fromisoformat(d) for d in ranges[window])


def ratio(n, d):
    if n is None or not d:
        return None
    return {"numerator": n, "denominator": d, "exact": str(Fraction(n, d))}


def observation(rows, ranges, window, series):
    start, end = interval(ranges, window)
    days = (end - start).days + 1
    if days <= 0:
        raise ValueError("invalid calendar interval")
    part, total = rows.get((window, series)), rows.get((window, "all"))
    count = part["count"] if part is not None else None
    all_count = total["count"] if total is not None else None
    for value in (count, all_count):
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError("invalid observation count")
    if count is not None and all_count is not None and count > all_count:
        raise ValueError("series count exceeds all-series count")
    state = ("unobserved" if part is None else "measured_zero" if count == 0 else
             "sparse" if count < SPARSE_BELOW else "measured")
    return {
        "window": window, "start_inclusive": start.isoformat(), "end_inclusive": end.isoformat(),
        "calendar_days_in_window": days, "calendar_days_with_query_scope": days if part is not None else 0,
        "coverage": "full_window_query_observed" if part is not None else "query_not_captured",
        "state": state, "items": count, "all_series_items": all_count,
        "items_per_known_calendar_day": ratio(count, days), "share_of_indexed_items": ratio(count, all_count),
        "series_provenance": part, "all_series_provenance": total,
    }


def change(left, right, key):
    a, b = left[key], right[key]
    if a is None or b is None:
        return None
    d = Fraction(b["numerator"], b["denominator"]) - Fraction(a["numerator"], a["denominator"])
    return str(d)


def analyze(rows, ranges, baseline, comparison, series):
    lhs = observation(rows, ranges, baseline, series)
    rhs = observation(rows, ranges, comparison, series)
    a0, a1 = interval(ranges, baseline)
    b0, b1 = interval(ranges, comparison)
    checks = {
        "same_calendar_day_count": lhs["calendar_days_in_window"] == rhs["calendar_days_in_window"],
        "same_start_weekday": a0.weekday() == b0.weekday(),
        "same_start_end_month_pattern": (a0.month, a1.month) == (b0.month, b1.month),
        "baseline_strictly_before_comparison": a1 < b0,
        "complete_series_query_coverage": all(x["state"] != "unobserved" for x in (lhs, rhs)),
        "neither_positive_observation_is_sparse": all(x["state"] != "sparse" for x in (lhs, rhs)),
    }
    reasons = [k for k, v in checks.items() if not v]
    share = change(lhs, rhs, "share_of_indexed_items") if not reasons else None
    rate = change(lhs, rhs, "items_per_known_calendar_day") if not reasons else None
    return {
        "scope": SCOPE, "series": series, "baseline": lhs, "comparison": rhs,
        "comparison_gate": {"checks": checks, "blocking_reasons": reasons,
                            "rates_comparable": rate is not None, "shares_comparable": share is not None,
                            "share_denominator_note": "Requires a measured positive all-series count in each window."},
        "changes_comparison_minus_baseline": {
            "items_per_known_calendar_day_exact": rate, "share_fraction_exact": share,
            "share_percentage_points_exact": str(Fraction(share) * 100) if share is not None else None},
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline-window", required=True, choices=tuple(replay.RANGES))
    p.add_argument("--comparison-window", required=True, choices=tuple(replay.RANGES))
    p.add_argument("--series", required=True, choices=tuple(replay.SERIES))
    a = p.parse_args(argv)
    try:
        with replay.FIXTURE.open("rb") as f:
            raw = f.read(16001)
        rows = replay.load(raw)
        r = analyze(rows, replay.RANGES, a.baseline_window, a.comparison_window, a.series)
        timestamps = sorted(x["captured_utc"] for x in rows.values())
        r["provenance"] = {"source": "FederalRegister.gov historical informational index", "snapshot_sha256":
            hashlib.sha256(raw).hexdigest(), "capture_first_utc": timestamps[0], "capture_last_utc": timestamps[-1],
            "coverage_note": ("Observed means a query covered an inclusive calendar interval; aggregate responses "
                              "do not prove separate daily records or independent publisher completeness."),
            "sparse_note": f"Positive counts below {SPARSE_BELOW} are labeled sparse; comparisons are suppressed. This is not a statistical threshold."}
        print(json.dumps(r, indent=2, sort_keys=True, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError) as e:
        p.exit(2, f"M01 normalized comparison refused: {e}\n")


if __name__ == "__main__":
    main()
