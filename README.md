# Source Trend Lab

Finding a topic is easy. Showing that it is growing is harder. Replay a fictional three-source season and inspect which alerts survive when coverage is comparable—and which are withheld when it is not.

## Seasonality, source scope and the alerts I withheld

**Data path.** Saved source receipt or bounded CSV → source-by-day coverage map → identity reconciliation → keyword counts → one seasonal alert series per source. The implementation checks record identity before filtering titles, so a republished item cannot masquerade as a new hit just because its description changed. A covered day with no matches can be zero; a day without known coverage, a reused matching identity, or a day after the cutoff cannot become an alert.

**Comparator and evidence.** The seasonal score subtracts the median of covered prior observations on the same weekday from the current count. The raw comparator uses all covered days in the same calendar lookback; both use the declared excess threshold. In the scripted three-source season, the weekday comparison identified both inserted events with no other alerts, the raw comparator produced three false alarms, and four days were held for missing coverage. The separate Federal Register and DOE OSTI window comparison measures publication activity only. The seven-day publishing cycle is the reason for this statistic; the chosen threshold is not a calibrated forecast. I would next freeze the settings and score new complete source windows rather than tune the thresholds back onto these examples.

**Reproduce.** With Python 3.12 and a browser, run `python3.12 -B trend_workbench.py --port 0` from the repository root. Open the printed loopback address at `/seasonal`, load the bundled fictional sample, compare both columns and export the report. The source-backed archive is a separate bounded comparison; no credentials or package install are needed for the fictional replay. Stop with Ctrl+C. For provenance, see the repository's `DATA_SOURCES.md` and [Federal Register API](https://www.federalregister.gov/developers/documentation/api/v1/).

## Case study

[Portfolio case index](https://opposite-pudding-f4d.notion.site/Will-Patel-Projects-Life-Selected-Cases-43d98b9d1809817ba545c5c5d28013b0)

## Sources and redistribution

Portfolio demonstration. Copyright remains with the author; no public reuse license has been granted. See source notices for third-party data.

Included references: [DATA_SOURCES.md](DATA_SOURCES.md).
