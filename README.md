# Source Trend Tracker

Would you investigate a jump in mentions if it happened every Monday? Compare the same fictional publishing calendar two ways. The raw count raises three false alarms. Matching weekdays catches both planted spikes without those extra alerts. Four days lack enough coverage to score.

## Run locally

From the repository root with Python 3.12, run the focused test, then start the browser demo.

```sh
python3.12 -B -m unittest discover -s . -p 'test_seasonal_alerts.py' -v
python3.12 -B trend_workbench.py --port 0
```

Open the printed loopback address at `/seasonal`, load the bundled fictional sample, compare both columns and export the report. The source-backed archive is a separate bounded comparison; no credentials or package install are needed for the fictional replay. Stop with Ctrl+C. For provenance, see the repository's `DATA_SOURCES.md` and [Federal Register API](https://www.federalregister.gov/developers/documentation/api/v1/).

## How the calendar changes an alert

**Data path.** Saved source receipt or bounded CSV → source-by-day coverage map → identity reconciliation → keyword counts → one seasonal alert series per source. The implementation checks record identity before filtering titles, so a republished item cannot masquerade as a new hit just because its description changed. A covered day with no matches can be zero; a day without known coverage, a reused matching identity, or a day after the cutoff cannot become an alert.

**Comparator and evidence.** The seasonal score subtracts the median of covered prior observations on the same weekday from the current count. The raw comparator uses all covered days in the same calendar lookback; both use the declared excess threshold. In the scripted three-source season, the weekday comparison identified both inserted events with no other alerts, the raw comparator produced three false alarms, and four days were held for missing coverage. The separate Federal Register and DOE OSTI window comparison measures publication activity only. The seven-day publishing cycle is the reason for this statistic; the chosen threshold is not a calibrated forecast. I would next freeze the settings and score new complete source windows rather than tune the thresholds back onto these examples.

[Case study and screenshots · private access](https://app.notion.com/p/43298b9d180981c684cfc1b3cba8ae80)

## Sources and redistribution

Private review snapshot; no public distribution license is granted here.

Included references: [DATA_SOURCES.md](DATA_SOURCES.md).
